"""Per-terminal readback of the isolated FETs on a saved carrier, and its branch-open control.

`readback` traces each of the bank's 64 nets on the saved GDS from the bank's pin to
the selector pin that addresses its code, beside the count of every signal the carrier
probe reports. `open` cuts one branch on a copy of the stream as `route_faults.py`
opens a route: one rectangle, in nanometres, removed from the top cell. `record` reads
the carrier and its faulted copy back and refuses a copy that loses any path but the
cut's own."""

import argparse
import json
from pathlib import Path
import tempfile

import klayout.db as db

from assemble import digest, stream
from fixture_routes import check_parent
from layout.gds import write_gds
from probe_carrier import trace

HERE = Path(__file__).resolve().parent
DEVICE = HERE / "device-carrier"
PARENT = DEVICE / "decoder-antenna.json"
READBACK_RECORD = DEVICE / "isofet-readback.json"
SCHEMA = "gf180-cryo-char.flow/carrier-isofet-readback/1"
BANK = "dut_isofet_bank"
CODES = range(401, 417)
VIAS = (35, 38, 40, 41)
# The branch `open` cuts: F1_401, the drain of specimen 401. Its Metal2 trunk runs
# alone at x = 446.32 µm from y = 3,346.0 to 4,480.6 µm, west of every specimen; the
# cut takes 0.8 µm out of it at the middle of that run.
FAULT = "open-isofet-401-drain"
FAULT_NET = "F1_401"
FAULT_LAYER = (36, 0)
FAULT_BOX = (446040, 3912880, 446600, 3913680)


def paths(signals, groups, interface):
    """One row per isolated FET terminal: its net, the bank's pin, the selector pin that
    addresses its code, and how many conductors the two touch."""
    shift = interface["addressing"]["bank_shift"]
    rows = []
    for code in CODES:
        entry = interface["codes"][str(code)]
        roles = {t["bus"]: t["role"] for t in interface["classes"][entry["class"]]["terminals"]}
        bank = f"sw_bank_{code >> shift:02d}"
        for net in sorted(entry["pins"][str(code)]):
            bus, address = net.split("_")
            if address != str(code) or bus not in roles or set(signals[net]) != {(bank, net), (BANK, net)}:
                raise ValueError(f"{net} does not run from {BANK} to {bank} as the interface addresses it")
            rows.append({"code": code, "terminal": roles[bus], "net": net,
                         "specimen_pin": f"{BANK}.{net}", "selector_pin": f"{bank}.{net}",
                         "conductors": len(groups[net])})
    on_bank = {name for name, pins in signals.items() if any(cell == BANK for cell, _ in pins)}
    if on_bank != {row["net"] for row in rows}:
        raise ValueError("The DEF declares other nets on the isolated-FET bank than the interface does")
    return rows


def summary(rows):
    """The counts of one readback: the paths connected, the four-terminal DUTs complete
    and each gap named by its code, terminal and net."""
    complete = [code for code in CODES if all(r["conductors"] == 1 for r in rows if r["code"] == code)]
    return {
        "paths": len(rows),
        "paths_connected": sum(r["conductors"] == 1 for r in rows),
        "complete_duts": len(complete),
        "incomplete_duts": [code for code in CODES if code not in complete],
        "open": [f"{r['code']} {r['terminal']} {r['net']}" for r in rows if r["conductors"] != 1],
    }


def readback(path, routed, lef_dir, interface=None):
    """Trace the saved carrier and read every isolated FET path back on it."""
    traced = trace(path, routed, lef_dir, interface)
    rows = paths(traced.signals, traced.signal_groups, traced.interface)
    return {
        "gds_sha256": digest(path),
        "signal_nets": len(traced.signals),
        "signal_nets_physically_connected": traced.connected,
        "isolated_fets": {**summary(rows), "terminals": rows},
    }


def require_separate_output(output, *inputs):
    output = Path(output)
    if output.exists():
        for source in inputs:
            if output.samefile(source):
                raise ValueError(f"Output {output} identifies input {source}")


def open_branch(source, output, box=FAULT_BOX, layer=FAULT_LAYER, name=FAULT):
    """Cut `box` out of the top cell's `layer` on a copy of the stream; returns the area removed.

    As `route_faults.apply_fault`, the box must cross one route and touch no other
    conductor on its layer through any cell; the metal inside it must be one straight
    wire of one width, with no via under it. Only that wire's own shapes are rewritten,
    so the copy differs from its source by the cut alone."""
    require_separate_output(output, source)
    layout = stream(source)
    top = layout.top_cell()
    shapes = top.shapes(layout.layer(*layer))
    area = db.Region(db.Box(*box))
    everything = db.Region(top.begin_shapes_rec_touching(layout.layer(*layer), area.bbox())).merged()
    if everything.interacting(area).count() != 1:
        raise ValueError(f"{name} touches {everything.interacting(area).count()} conductors instead of 1")
    wire = everything & area
    across, along = sorted((wire.bbox().width(), wire.bbox().height()))
    if wire.count() != 1 or wire.area() != across * along:
        raise ValueError(f"{name} does not cross exactly one straight wire")
    for via in VIAS:
        if not db.Region(top.begin_shapes_rec_touching(layout.layer(via, 0), area.bbox())).is_empty():
            raise ValueError(f"{name} lies over a via")
    hits = [s for s in shapes.each() if not db.Region(s.polygon).interacting(area).is_empty()]
    if not hits or not ((db.Region([s.polygon for s in hits]) & area) ^ wire).is_empty():
        raise ValueError(f"{name} is not on a wire of the top cell")
    pieces = [(db.Region(s.polygon) - area, s.prop_id) for s in hits]
    for shape in hits:
        shapes.erase(shape)
    for piece, prop_id in pieces:
        for polygon in piece.each():
            shapes.insert_polygon_with_properties(polygon, prop_id)
    write_gds(layout, output, cell=top)
    return wire.area()


def control(source, routed, lef_dir, scratch, interface=None):
    """Write the copy with the branch open and read it back."""
    copy = Path(scratch) / f"{FAULT}.gds"
    removed = open_branch(source, copy)
    faulted = readback(copy, routed, lef_dir, interface)
    return {"gds_sha256": faulted.pop("gds_sha256"), "removed_nm2": removed, **faulted}


def lost(intact, faulted):
    """The nets the copy lost, by code then pair: one conductor on the carrier, more on the copy."""
    before = {row["net"]: row["conductors"] for row in intact}
    after = {row["net"]: row["conductors"] for row in faulted}
    if after.keys() != before.keys():
        raise ValueError("The copy does not declare the isolated FETs the carrier does")
    return sorted(
        (net for net in after if after[net] != before[net]),
        key=lambda net: (int(net.split("_")[1]), net),
    )


def record(source, routed, lef_dir, scratch, interface=None):
    """Read the committed carrier and its faulted copy back; write what each showed."""
    parent = check_parent(routed, source, record=PARENT)["physical_interfaces"]
    intact = readback(source, routed, lef_dir, interface)
    counted = (intact["signal_nets"], intact["signal_nets_physically_connected"])
    if counted != (parent["signal_nets"], parent["signal_nets_physically_connected"]):
        raise ValueError(f"The readback counts {counted} signals, not the carrier probe's")
    faulted = control(source, routed, lef_dir, scratch, interface)
    gone = lost(intact["isolated_fets"]["terminals"], faulted["isolated_fets"]["terminals"])
    if gone != [FAULT_NET] or faulted["signal_nets_physically_connected"] != intact["signal_nets_physically_connected"] - 1:
        raise ValueError(f"The open branch lost {gone}, not {FAULT_NET} alone")
    cut = next(r for r in intact["isolated_fets"]["terminals"] if r["net"] == FAULT_NET)
    return {
        "schema": SCHEMA,
        "parent_gds_sha256": intact["gds_sha256"],
        "parent_def_sha256": digest(routed),
        "intact": intact,
        "fault_control": {
            "name": FAULT,
            "net": FAULT_NET,
            "code": cut["code"],
            "terminal": cut["terminal"],
            "layer": list(FAULT_LAYER),
            "box_nm": list(FAULT_BOX),
            "removed_nm2": faulted.pop("removed_nm2"),
            "gds_sha256": faulted.pop("gds_sha256"),
            "signal_nets": faulted["signal_nets"],
            "signal_nets_physically_connected": faulted["signal_nets_physically_connected"],
            "lost": gone,
            "isolated_fets": summary(faulted["isolated_fets"]["terminals"]),
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for command in ("readback", "record"):
        sub = subs.add_parser(command)
        for name in ("gds", "routed", "lef_dir", "output"):
            sub.add_argument(name, type=Path)
    cut = subs.add_parser("open")
    cut.add_argument("source", type=Path)
    cut.add_argument("output", type=Path)
    args = parser.parse_args(argv)
    if args.command == "open":
        # The record verifies the electrical open on this carrier, including paths
        # outside the cut box and through child cells.
        verified = json.loads(READBACK_RECORD.read_text())["parent_gds_sha256"]
        if digest(args.source) != verified:
            raise ValueError(f"open requires the verified carrier GDS with SHA-256 {verified}")
        open_branch(args.source, args.output)
    else:
        require_separate_output(args.output, args.gds, args.routed)
        if args.command == "readback":
            result = readback(args.gds, args.routed, args.lef_dir)
        else:
            with tempfile.TemporaryDirectory() as scratch:
                result = record(args.gds, args.routed, args.lef_dir, scratch)
        args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
