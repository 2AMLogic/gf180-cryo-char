"""Compute the metal antenna ratios of the native GF180D deck for nets it does not report.

The deck writes the ratio of a net only when the net fails. This script repeats
the deck's ten metal perimeter rules, ANT.16_i and ANT.16_ii for Metal1 to
Metal5, with the same derived layers, the same partial connectivity at each
metal and the same expression, and prints the largest ratios of each rule. With
`--gates` it also prints the ratio of the net whose gates lie in one box. It
does not replace the deck: `verification/test_carrier_antenna.py` requires its
numbers on the failing parent net to equal the deck's own."""

import argparse
import json
from pathlib import Path

import klayout.db as db

from assemble import digest, stream

LIMIT = 400
# Sidewall heights the deck uses for variant D: 0.54 µm, and 1.19 µm for the top metal.
HEIGHT = {1: 0.54, 2: 0.54, 3: 0.54, 4: 0.54, 5: 1.19}
METAL = {1: (34, 0), 2: (36, 0), 3: (42, 0), 4: (46, 0), 5: (81, 0)}
VIA = {1: (35, 0), 2: (38, 0), 3: (40, 0), 4: (41, 0)}
# Diffusion counts twice on thin oxide and fifteen times on thick oxide.
OXIDE = {"i": ("thin", 2), "ii": ("thick", 15)}
EXPRESSION = ("var g = area; var d = area(n_diode) + area(p_diode) + area(nwell);"
              "var p = perimeter(metal); put('g', g); put('d', d); put('p', p);"
              "copy(p > 0, limit=1)")


def ratios(gds, gates=None, worst=3):
    layout = stream(gds)
    top = layout.top_cell()
    store = db.DeepShapeStore()

    def drawn(layer):
        return db.Region(top.begin_shapes_rec(layout.layer(*layer)), store)

    comp, nwell, poly = drawn((22, 0)), drawn((21, 0)), drawn((30, 0))
    contact, dualgate = drawn((33, 0)), drawn((55, 0))
    gate = (poly & comp) - drawn((110, 5))
    ncomp, pcomp = comp & drawn((32, 0)), comp & drawn((31, 0))
    n_diode, p_diode = (ncomp - poly) - nwell, (pcomp - poly) & nwell
    ntap = (ncomp & ((drawn((12, 0)) - drawn((204, 0))) + nwell)) - drawn((110, 5))
    kinds = {"i": gate - dualgate, "ii": gate & dualgate}
    metals = {level: drawn(layer) for level, layer in METAL.items()}
    vias = {level: drawn(layer) for level, layer in VIA.items()}
    # Only gates wholly inside the box count, so the box must hold every gate of the net.
    inside = db.Region(db.DBox(*gates).to_itype(layout.dbu)) if gates else None
    chosen = {kind: region.inside(inside) for kind, region in kinds.items()} if gates else {}
    result = {}
    for level in METAL:
        nets = db.LayoutToNetlist(store)
        pairs = [(poly, gate), (poly, kinds["i"]), (poly, kinds["ii"]), (poly, contact),
                 (contact, n_diode), (contact, p_diode), (contact, ntap), (ntap, nwell),
                 (contact, metals[1])]
        pairs += [(poly, region) for region in chosen.values()]
        for lower in range(1, level):
            pairs += [(metals[lower], vias[lower]), (vias[lower], metals[lower + 1])]
        for layer in {id(r): r for pair in pairs for r in pair}.values():
            nets.connect(layer)
        for a, b in pairs:
            nets.connect(a, b)
        nets.extract_netlist()
        layers = {"metal": metals[level], "n_diode": n_diode, "p_diode": p_diode, "nwell": nwell}

        def measure(primary, factor):
            rows = []
            for polygon in nets.evaluate_nets(primary, layers, EXPRESSION, {}).each():
                found = polygon.properties()
                box = polygon.bbox()
                rows.append({
                    "ratio": round(found["p"] * HEIGHT[level] / (found["g"] + factor * found["d"]), 3),
                    "gate_area_um2": round(found["g"], 6), "diode_area_um2": round(found["d"], 6),
                    "metal_perimeter_um": round(found["p"], 6),
                    "a_net_shape_at_um": [round(box.left * layout.dbu, 3), round(box.bottom * layout.dbu, 3)]})
            return sorted(rows, key=lambda row: -row["ratio"])

        for kind, (oxide, factor) in OXIDE.items():
            rows = measure(kinds[kind], factor)
            entry = {"oxide": oxide, "nets_with_this_metal": len(rows), "largest": rows[:worst]}
            if chosen:
                entry["gates_in_box"] = measure(chosen[kind], factor)
            result[f"ANT.16_{kind}_ANT.{level + 1}"] = entry
    return {"gds_sha256": digest(gds), "limit": LIMIT, "rules": result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gds", type=Path)
    parser.add_argument("--gates", nargs=4, type=float, metavar=("X1", "Y1", "X2", "Y2"),
                        help="box in µm holding every gate of one net")
    parser.add_argument("--worst", type=int, default=3)
    print(json.dumps(ratios(**vars(parser.parse_args())), indent=2))
