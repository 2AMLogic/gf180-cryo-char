"""Trace body pickups through well, substrate and metal on the saved 12T master."""

import argparse
import json
from pathlib import Path
import sys

import klayout.db as db

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from layout.selection.route import options


def probe(path, expect, fault_output):
    layout = db.Layout()
    layout.read(str(path))
    top = layout.top_cell()
    if fault_output:
        # Removing deep-well isolation physically restores the return bypass.
        for number in (12, 204):
            layout.clear_layer(layout.layer(number, 0))
        layout.write(str(fault_output), options())
        layout = db.Layout()
        layout.read(str(fault_output))
        top = layout.top_cell()

    def region(number, datatype=0):
        return db.Region(top.begin_shapes_rec(layout.layer(number, datatype))).merged()

    levels = (34, 35, 36, 38, 42, 40, 46, 41, 81)
    metal = {n: region(n) for n in levels}
    nwell, deep, pwell = (region(n) for n in (21, 12, 204))
    active, pplus, nplus, cuts = (region(n) for n in (22, 31, 32, 33))
    resistor = region(110, 5)
    pdiff, ndiff = active & pplus, active & nplus
    substrate_cuts = cuts.interacting(pdiff - nwell - deep - resistor)
    local_cuts = cuts.interacting((pdiff & pwell & deep) - resistor)
    nwell_cuts = cuts.interacting((ndiff & nwell) - pwell - resistor)
    deep_cuts = cuts.interacting((ndiff & deep) - pwell - resistor)
    substrate = db.Region(top.bbox().enlarged(1000))
    graph = db.LayoutToNetlist("bodies", layout.dbu)
    for name, mask in [*metal.items(), ("nwell", nwell), ("deep", deep), ("pwell", pwell),
                       ("substrate_cuts", substrate_cuts), ("local_cuts", local_cuts),
                       ("nwell_cuts", nwell_cuts), ("deep_cuts", deep_cuts), ("substrate", substrate)]:
        graph.register(mask, str(name))
        graph.connect(mask)
    for lo, hi in zip(levels, levels[1:]):
        graph.connect(metal[lo], metal[hi])
    for a, b in ((substrate_cuts, substrate), (local_cuts, pwell),
                 (nwell_cuts, nwell), (deep_cuts, deep), (deep, nwell)):
        graph.connect(a, b)
    for mask in (substrate_cuts, local_cuts, nwell_cuts, deep_cuts):
        graph.connect(mask, metal[34])
    graph.extract_netlist()
    ids = {}
    for number in levels[::2]:
        for shape in top.shapes(layout.layer(number, 10)).each():
            if shape.is_text():
                text = shape.text
                hit = graph.probe_net(metal[number], db.Point(text.x, text.y))
                if hit:
                    ids[text.string] = hit.cluster_id
    common = graph.probe_net(substrate, substrate.bbox().center()).cluster_id
    if "vsub" in ids and ids["vsub"] != common:
        raise ValueError("Guard pin has lost its substrate connection")
    rails = ("vro",) if "vro" in ids else ("vdd33", "vprog")
    supplies = {ids[name] for name in rails}
    if len(supplies) != len(rails) or supplies & {ids["vss"], common}:
        raise ValueError("Positive supplies are joined or shorted to return or substrate")
    separate = ids["vss"] != common
    if separate != (expect == "isolated"):
        raise ValueError(f"Local return isolation was {separate}, expected {expect}")
    for mask, expected in ((local_cuts, ids["vss"]), (substrate_cuts, common)):
        for polygon in mask.each():
            net = graph.probe_net(metal[34], polygon.bbox().center())
            if net is None or net.cluster_id != expected:
                raise ValueError(f"Body pickup at {polygon.bbox()} reaches the wrong rail")
    return {"return_isolated": separate, "local_pickups": local_cuts.count(),
            "substrate_pickups": substrate_cuts.count(), "has_guard_pin": "vsub" in ids}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--expect", choices=("isolated", "bypassed"), required=True)
    parser.add_argument("--write-fault", type=Path)
    args = parser.parse_args()
    print(json.dumps(probe(args.source, args.expect, args.write_fault), indent=2))
