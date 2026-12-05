"""Trace body pickups through well, substrate and metal on a saved oscillator master or bank."""

import argparse
import itertools
import json
import sys
from pathlib import Path

from klayout import db

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from layout.selection.route import options


def well_domains(graph, deep, nwell, pwell, gates, dualgate, rails, local_return):
    """Group physically connected deep wells by their contacted bias and gate oxide."""
    if any(not (layer - deep).is_empty() for layer in (gates, nwell, pwell)):
        raise ValueError("Gate or body well outside deep Nwell")
    for polygon in pwell.each():
        if graph.probe_net(pwell, polygon.point_hull(0)).cluster_id != local_return:
            raise ValueError(f"Incorrect local P-well bias at {polygon.bbox()}")

    thin, thick = gates - dualgate, gates & dualgate
    groups = {}
    for well in deep.each():
        island = db.Region(well)
        gate_counts = {
            "3.3V": (thin & island).count(),
            "5/6V": (thick & island).count(),
        }
        classes = [name for name, count in gate_counts.items() if count]
        if len(classes) != 1:
            raise ValueError(
                f"Expected one gate voltage class in deep Nwell at {well.bbox()}"
            )
        bias = graph.probe_net(deep, well.point_hull(0)).cluster_id
        if bias not in rails:
            raise ValueError(
                f"Deep Nwell at {well.bbox()} lacks a positive supply connection"
            )
        enclosed = nwell.interacting(island)
        for polygon in enclosed.each():
            if graph.probe_net(nwell, polygon.point_hull(0)).cluster_id != bias:
                raise ValueError(
                    f"Nwell at {polygon.bbox()} has an incompatible potential"
                )
        (voltage,) = classes
        counts = groups.setdefault(rails[bias], {}).setdefault(
            voltage, {"deep_wells": 0, "nwells": 0, "gates": 0}
        )
        counts["deep_wells"] += 1
        counts["nwells"] += enclosed.count()
        counts["gates"] += gate_counts[voltage]
    return groups


def probe(path, expect, fault_output, *, check_domains=False):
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
    for lo, hi in itertools.pairwise(levels):
        graph.connect(metal[lo], metal[hi])
    for a, b in ((substrate_cuts, substrate), (local_cuts, pwell),
                 (nwell_cuts, nwell), (deep_cuts, deep), (deep, nwell)):
        graph.connect(a, b)
    for mask in (substrate_cuts, local_cuts, nwell_cuts, deep_cuts):
        graph.connect(mask, metal[34])
    graph.extract_netlist()
    # Keep every stamped rail. An open label or two copies of the same label
    # on disconnected conductors must not silently select the last cluster.
    labels = {}
    for number in levels[::2]:
        for shape in top.shapes(layout.layer(number, 10)).each():
            if shape.is_text():
                text = shape.text
                hit = graph.probe_net(metal[number], db.Point(text.x, text.y))
                labels.setdefault(text.string, set()).add(
                    hit.cluster_id if hit else None
                )
    if any(name.startswith("en_") for name in labels):
        rails = ("vro", "vprog")  # Bank, including its placed carrier window
    elif "vdd33" in labels:
        rails = ("vdd33", "vprog")  # Standalone level shifter
    else:
        rails = ("vro",)  # Standalone ring
    required = {"vss", *rails}
    if expect == "isolated" or "vsub" in labels:
        required.add("vsub")
    ids = {}
    for name in sorted(required):
        hits = labels.get(name, set())
        if len(hits) != 1 or None in hits:
            raise ValueError(f"Missing or disconnected rail label {name}")
        (ids[name],) = hits
    common = graph.probe_net(substrate, substrate.bbox().center()).cluster_id
    if "vsub" in ids and ids["vsub"] != common:
        raise ValueError("Guard pin has lost its substrate connection")
    supplies = {ids[name]: name for name in rails}
    if len(supplies) != len(rails) or supplies.keys() & {ids["vss"], common}:
        raise ValueError(
            "Positive supplies are joined or shorted to return or substrate"
        )
    separate = ids["vss"] != common
    if separate != (expect == "isolated"):
        raise ValueError(f"Local return isolation was {separate}, expected {expect}")
    for mask, expected in ((local_cuts, ids["vss"]), (substrate_cuts, common)):
        for polygon in mask.each():
            net = graph.probe_net(metal[34], polygon.bbox().center())
            if net is None or net.cluster_id != expected:
                raise ValueError(f"Body pickup at {polygon.bbox()} reaches the wrong rail")
    result = {
        "return_isolated": separate,
        "local_pickups": local_cuts.count(),
        "substrate_pickups": substrate_cuts.count(),
        "has_guard_pin": "vsub" in ids,
    }
    if check_domains:
        gates = (active & region(30)) - resistor
        result["well_domains"] = well_domains(
            graph, deep, nwell, pwell, gates, region(55), supplies, ids["vss"]
        )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--expect", choices=("isolated", "bypassed"), required=True)
    parser.add_argument("--write-fault", type=Path)
    args = parser.parse_args()
    print(json.dumps(probe(args.source, args.expect, args.write_fault), indent=2))
