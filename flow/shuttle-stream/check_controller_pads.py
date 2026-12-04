"""Trace the sixteen controller-to-pad ports and cut the frequency output in a second view."""

import argparse
import json
from pathlib import Path
import re

import klayout.db as db

from assemble import digest, stream
from fixture_routes import PIN, ROUTING
from prepare_carrier import section
from probe_carrier import placements
from selection_power import LAYERS

NAMES = {*(f"addr[{n}]" for n in range(10)), "clk", "meas_en", "ready", "ro_en", "ro_out", "rst_n"}
METALS = (34, 36, 42, 46, 81)
def output_cut(entry):
    """Open 20 nm at the midpoint of the longest horizontal Metal3 output segment."""
    spans = re.findall(r"Metal3 \( (\d+) (\d+)(?: -?\d+)? \) \( (\d+) \*(?: -?\d+)? \)", entry)
    candidates = [(abs(int(x) - int(u)), (int(x) + int(u)) // 4, int(y) // 2) for x, y, u in spans]
    if not candidates or max(candidates)[0] < 20000:
        raise ValueError("Expected a straight Metal3 output segment at least 10 µm long")
    _, x, y = max(candidates)
    return db.Box(x - 10, y - 141, x + 10, y + 141)


def read(gds, definition, lefs):
    layout = stream(gds)
    top = layout.top_cell()
    placed = placements(layout, top, definition, lefs)
    if top.name != "chip_top" or layout.dbu != 0.001:
        raise ValueError("Expected the full GF180 carrier on its 1 nm GDS grid")
    terminals = {}
    points = {}
    selected = set()
    nets = section(definition.read_text(), "NETS")
    cut_box = output_cut(nets["ro_out"])
    for name, entry in nets.items():
        if name not in NAMES:
            continue
        pins = sorted(PIN.findall(ROUTING.split(entry, maxsplit=1)[0]))
        output = name in ("ready", "ro_out")
        if (len(pins) != 2 or pins[0] != ("ctrl", name) or not pins[1][0].startswith("pad")
                or pins[1][1] != ("A" if output else "Y")):
            raise ValueError(f"Unexpected fixture endpoint on {name}")
        terminals[name] = [f"{cell}.{pin}" for cell, pin in pins]
        for cell, pin in pins:
            inst = placed[cell]
            selected.add(cell)
            positions = [(metal, inst.trans * db.Point(shape.text.x, shape.text.y)) for metal in METALS
                         for shape in inst.cell.shapes(layout.layer(metal, 10)).each()
                         if shape.is_text() and shape.text.string == pin]
            if not positions:
                raise ValueError(f"Missing saved mask label at {cell}.{pin}")
            points[cell, pin] = positions
    if terminals.keys() != NAMES:
        raise ValueError("Incomplete fixture signal list")
    # Include the complete routed copper and the real endpoint macros. The standard
    # full-chip probe separately checks shorts to other banks and to the analog nets.
    layers = {}
    for metal in LAYERS:
        index = layout.layer(metal, 0)
        mask = db.Region(top.shapes(index))
        if metal == 42:
            cut = mask & db.Region(cut_box)
            if cut.area() != 20 * 280:
                raise ValueError(f"The output cut intersects {cut.area()} nm² of top-level Metal3")
        masters = {}
        for cell in sorted(selected):
            inst = placed[cell]
            master = inst.cell.name
            if master not in masters:
                masters[master] = db.Region(inst.cell.begin_shapes_rec(index)).merged()
            mask += masters[master].transformed(inst.trans)
        layers[metal] = mask.merged()

    def trace(open_output):
        masks = dict(layers)
        if open_output:
            masks[42] = masks[42] - db.Region(cut_box)
        graph = db.LayoutToNetlist("controller_and_pads", layout.dbu)
        for metal, mask in masks.items():
            graph.register(mask, str(metal))
            graph.connect(mask)
        for low, high in zip(LAYERS, LAYERS[1:]):
            graph.connect(masks[low], masks[high])
        graph.extract_netlist()
        ownership = {}
        opened = []
        for name, pair in terminals.items():
            nets = set()
            for terminal in pair:
                for layer, point in points[tuple(terminal.split("."))]:
                    net = graph.probe_net(masks[layer], point)
                    if net is None:
                        raise ValueError(f"No extracted metal at {terminal}")
                    nets.add(net.cluster_id)
            for net in nets:
                if ownership.setdefault(net, name) != name:
                    raise ValueError(f"{name} touches {ownership[net]}")
            if len(nets) != 1:
                opened.append(name)
        return sorted(opened)

    intact, opened = trace(False), trace(True)
    if intact or opened != ["ro_out"]:
        raise ValueError(f"Unexpected open signals before and after the cut: {intact}, {opened}")
    return {"gds_sha256": digest(gds), "def_sha256": digest(definition),
            "endpoints": terminals, "intact_connected": len(terminals),
            "fault": {"gds_layer": 42, "removed_area_nm2": 5600,
                      "cut_box_nm": [cut_box.left, cut_box.bottom, cut_box.right, cut_box.top],
                      "open_signals": opened, "others_connected": len(terminals) - len(opened)}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gds", type=Path)
    parser.add_argument("definition", type=Path)
    parser.add_argument("lefs", type=Path)
    args = parser.parse_args()
    print(json.dumps(read(args.gds, args.definition, args.lefs), indent=2))
