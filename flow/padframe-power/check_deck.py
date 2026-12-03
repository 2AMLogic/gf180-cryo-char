"""Replay the wafer.space precheck deck's rules behind the #93 findings on a DEF or a GDS.

Each rule is the deck's own (gf180mcu_fd_pv ``rule_decks/via.rb`` and ``metal.rb``) written
with the klayout Python module, because the pip module carries no DRC-DSL interpreter:

    V{2,3,4}.1   via edge length other than 0.26 um
    V{2,3,4}.2a  via spacing under 0.26 um
    V{2,3,4}.2b  via spacing under 0.36 um inside a 4x4 or larger array
    V{2,3,4}.3b  lower-metal overlap of a via under 0.01 um (or none)
    V{2,3,4}.4a  upper-metal overlap of a via under 0.01 um (or none)
    M{2,3,4}.1   metal width under 0.28 um
    M{2,3,4}.2a  metal spacing under 0.28 um
    M{2,3,4}.3   metal area under 0.1444 um2

The counts are edge pairs for the checks and polygons for the area rule, as the deck outputs
them. This is evidence for the DEF-level geometry, not the precheck verdict: the verdict is the
deck run on the fleet (``layout/precheck/run.sh``).

    python check_deck.py FILE.def|FILE.gds OUT.json [--lef-dir DIR --technology FILE.lyt]
"""

import argparse
import json
from pathlib import Path

import klayout.db as db

METALS = (2, 3, 4)
VIA_LOWER_UPPER = {2: (2, 3), 3: (3, 4), 4: (4, 5)}
VIA_RULES = ("1", "2a", "2b", "3b", "4a")
METAL_RULES = ("1", "2a", "3")


def um(layout, value):
    return round(value / layout.dbu)


def via_2b(layout, via):
    """V*.2b: 0.36 um spacing between cuts of a 4x4 or larger array (via.rb via_rule_2b).

    The deck's "array" is geometric, not a cut count alone. Cuts closer than 0.4 um are fused
    (grow by 0.2 um, merge, shrink by 0.2 um); a fused block is an array when the smaller side of
    its bounding box is at least 0.26 * 3 + 3 * 0.36 = 1.86 um and it touches 16 or more cuts. A
    block with a part narrower than 1.86 um that runs 1.86 um or longer is dropped whole. The cuts
    of the remaining blocks are checked for 0.36 um spacing where they face over 0.26 um or more.
    A bare 4x4 array spaced under 0.2733 um therefore spans under 1.86 um and is no array to this
    rule: that is the deck's behaviour and it is kept.
    """
    edge_len = um(layout, 0.26 * 3 + 3 * 0.36)
    grown = um(layout, 0.2)
    possible = via.sized(grown, grown, 2).merged().sized(-grown, -grown, 2)
    # Three positional arguments: with_bbox_min(dim, None) binds the (dim, inverse) overload,
    # which keeps only blocks whose smaller side EQUALS dim and so dropped every array.
    arrays = possible.with_bbox_min(edge_len, None, False).interacting(via, 16)
    # width(edge_len, projection_limits(edge_len..1000 * edge_len)): Euclidian metrics, default angle.
    excluded = arrays.width_check(edge_len, False, db.Region.Euclidian, None, edge_len, 1000 * edge_len).polygons()
    selected = via.interacting(arrays.not_interacting(excluded))
    # space(0.36.um, projecting >= 0.26.um): Euclidian metrics, projected length 0.26 um or more.
    return selected.space_check(um(layout, 0.36), False, db.Region.Euclidian, None, um(layout, 0.26), None)


def rules(layout, region):
    """Return ``{rule: count}`` for every rule above on ``region[name]`` merged layers."""
    found = {}
    for n in METALS:
        metal = region[f"Metal{n}"].merged()
        found[f"M{n}.1"] = metal.width_check(um(layout, 0.28), False, db.Region.Euclidian).count()
        found[f"M{n}.2a"] = metal.space_check(um(layout, 0.28), False, db.Region.Euclidian).count()
        found[f"M{n}.3"] = metal.with_area(0, round(0.1444 / layout.dbu ** 2), False).count()
    for n, (lower, upper) in VIA_LOWER_UPPER.items():
        via = region[f"Via{n}"].merged()
        low, up = region[f"Metal{lower}"].merged(), region[f"Metal{upper}"].merged()
        ten = um(layout, 0.01)
        edges = via.edges()
        found[f"V{n}.1"] = edges.with_length(um(layout, 0.26), um(layout, 0.26) + 1, True).count()
        found[f"V{n}.2a"] = via.space_check(um(layout, 0.26), False, db.Region.Euclidian).count()
        found[f"V{n}.2b"] = via_2b(layout, via).count()
        # via.not(lower) polygons or via.enclosed(lower, 0.01) edge pairs, as the deck ORs them.
        found[f"V{n}.3b"] = (via - low).count() + via.enclosed_check(low, ten, False, db.Region.Euclidian).count()
        found[f"V{n}.4a"] = (via - up).count() + via.enclosed_check(up, ten, False, db.Region.Euclidian).count()
    return found


def collect(layout, cell):
    names = {}
    for index in layout.layer_indices():
        info = layout.get_info(index)
        names.setdefault(info.name, []).append(index)
    region = {}
    for n in (*METALS, 5):
        region[f"Metal{n}"] = db.Region()
    for n in (2, 3, 4):
        region[f"Via{n}"] = db.Region()
    for name, target in region.items():
        for index in names.get(name, []):
            target.insert(db.Region(cell.begin_shapes_rec(index)))
    return region


def read_def(path, lef_dir, technology):
    tech = db.Technology()
    tech.load(str(technology))
    options = tech.load_layout_options
    config = options.lefdef_config
    config.dbu = 0.0005
    config.lef_files = [str(f) for f in sorted(lef_dir.glob("*.lef"))]
    options.lefdef_config = config
    layout = db.Layout()
    layout.read(str(path), options)
    return layout


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("layout", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--lef-dir", type=Path)
    p.add_argument("--technology", type=Path)
    args = p.parse_args()
    if args.layout.suffix == ".def":
        layout = read_def(args.layout, args.lef_dir, args.technology)
    else:
        layout = db.Layout()
        layout.read(str(args.layout))
    counts = rules(layout, collect(layout, layout.top_cell()))
    args.out.write_text(json.dumps({"layout": args.layout.name, "dbu": layout.dbu, "counts": counts}, indent=2) + "\n")
    print(json.dumps({k: v for k, v in counts.items() if v}, indent=1) or "{}")


if __name__ == "__main__":
    main()
