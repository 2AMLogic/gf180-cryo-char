"""Read the nine named bond pads and their Metal2 contact fingers from the carrier."""
import argparse
import json
from pathlib import Path

import klayout.db as db

from layout.netlist import package_terminals
from layout.records import sha256_file

RECORD = Path(__file__).with_name("pad-access.json")


def read(die, interface):
    layout = db.Layout()
    layout.read(str(die))
    top = layout.top_cell()
    if top.name != "chip_top" or layout.dbu != 0.001:
        raise ValueError("expected chip_top on a 1 nm grid")
    pad = interface["pad"]
    cell = layout.cell(pad["cell"])
    if cell is None:
        raise ValueError(f"missing analog pad master {pad['cell']}")
    layer, purpose = pad["core_access"]["gds"]
    fingers = db.Region(cell.begin_shapes_rec(layout.layer(layer, purpose))).merged()
    labels = [s.text.trans.disp for s in cell.shapes(layout.layer(layer, 10)).each()
              if s.is_text() and s.text.string == pad["pin"]]
    # North pads are mirrored about x. Their core-facing access is at the
    # master's maximum y. Sample the first 0.5 µm of each labelled finger.
    edge = cell.bbox().top
    strip = db.Region(db.Box(cell.bbox().left, edge - 500, cell.bbox().right, edge))
    edges = (fingers & strip).merged()
    spans = []
    for label in labels:
        probe = db.Region(db.Box(label.x - 1, label.y - 1, label.x + 1, label.y + 1))
        access = edges.overlapping(probe)
        if access.count() != 1 or not next(access.each()).is_box() or access.bbox().height() != 500:
            raise ValueError(f"invalid core-side metal at {pad['pin']} label {label}")
        spans.append((access.bbox().left, access.bbox().right))
    if len(spans) != pad["core_access"]["fingers"] or len(set(spans)) != len(spans):
        raise ValueError("expected one distinct Metal2 access rectangle per analog finger")

    expected = {f"analog_PAD[{b['analog_pad']}]" for b in interface["buses"]}
    io_masters = {i.cell.name for i in top.each_inst() if i.cell.name.startswith("gf180mcu_fd_io__")}
    positions = {}
    for term in package_terminals(layout, top, io_masters):
        name = term["name"]
        if name not in expected and term["master"] != pad["cell"]:
            continue
        if (name not in expected or name in positions or term["master"] != pad["cell"]
                or term["pin"] != pad["pin"] or term["rot"] != "m0"):
            raise ValueError(f"unexpected analog package terminal {term}")
        x, y = term["origin"]
        positions[name] = [x, y - edge]
    if positions.keys() != expected or len(set(map(tuple, positions.values()))) != len(expected):
        raise ValueError("incomplete or coincident analog package terminals")
    if len({y for _, y in positions.values()}) != 1:
        raise ValueError("the configured north analog pads must share a core-facing edge")
    return {"die_sha256": sha256_file(die), "master": pad["cell"], "pin": pad["pin"],
            "metal2_finger_spans_nm": sorted(map(list, spans)), "finger_depth_nm": 500,
            "north_edge_origins_nm": dict(sorted(positions.items()))}


def check_landings(layout, top, interface, access):
    """Check each bus's labelled Metal2 against the actual carrier finger rectangles."""
    metal = db.Region(top.shapes(layout.layer(36, 0))).merged()
    labels = list(top.shapes(layout.layer(36, 10)).each())
    terminals = {}
    for name, (x, y) in access["north_edge_origins_nm"].items():
        terminals[name] = [db.Region(db.Box(x + left, y, x + right, y + access["finger_depth_nm"]))
                           for left, right in access["metal2_finger_spans_nm"]]
    for bus in interface["buses"]:
        expected = f"analog_PAD[{bus['analog_pad']}]"
        name = bus["name"]
        locations = [s.text.trans.disp for s in labels if s.is_text() and s.text.string == name]
        if len(locations) != 1:
            raise ValueError(f"expected one Metal2 pad landing label for {name}")
        point = locations[0]
        conductor = metal.overlapping(db.Region(db.Box(point.x - 1, point.y - 1, point.x + 1, point.y + 1)))
        for terminal, fingers in terminals.items():
            for finger in fingers:
                if terminal == expected and not (finger - conductor).is_empty():
                    raise ValueError(f"{name} fails to cover a Metal2 finger of {expected}")
                if terminal != expected and not (finger & conductor).is_empty():
                    raise ValueError(f"{name} touches a Metal2 finger of {terminal}, expected {expected}")


if __name__ == "__main__":
    from layout.selection import bus_interface

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("die", type=Path)
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    observed = read(args.die, bus_interface.load())
    if args.record:
        RECORD.write_text(json.dumps(observed, indent=2) + "\n")
    elif observed != json.loads(RECORD.read_text()):
        raise SystemExit("analog package pin identities or access geometry differ from the recorded die")
