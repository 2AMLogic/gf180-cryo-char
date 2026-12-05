"""Verify each Metal2 pad finger, its via cuts and its contact to the assigned supply ring.

On the populated carrier a north or south via stack may sit off the centre line
of its strap, so there the strap must also cover the whole Metal2 pad of its
Via2 array."""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import cut_plan
from klayout import db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parent / "shuttle-stream"))
from prepare_carrier import section  # noqa: E402

from layout.carrier import carrier_lef_files, lef_files_in, read_def_layout  # noqa: E402


def supply_rings(special_nets):
    """Read the drawn RING wires separately from the via cells and mesh stripes."""
    rings = defaultdict(db.Region)
    point = r"\(\s*(-?\d+|\*)\s+(-?\d+|\*)\s*\)"
    wire = re.compile(rf"(Metal[45])\s+([1-9]\d*)\s+\+\s+SHAPE\s+RING\s+((?:{point}\s*)+)")
    for net in ("VDD", "VSS"):
        for match in wire.finditer(special_nets[net]):
            layer, width, path = match.group(1, 2, 3)
            points = []
            for x, y in re.findall(point, path):
                points.append(db.Point(points[-1].x if x == "*" else int(x),
                                       points[-1].y if y == "*" else int(y)))
            if len(points) >= 2:
                rings[net, layer].insert(db.Path(points, int(width)).polygon())
    return rings


p = argparse.ArgumentParser(description=__doc__)
for key in ("routed", "template", "technology", "out"):
    p.add_argument(key, type=Path)
p.add_argument("--populated-lefs", type=Path, help="Use the populated carrier LEFs and named DEF placements")
args = p.parse_args()
if args.populated_lefs and not args.populated_lefs.is_dir():
    p.error(f"Missing populated LEF directory: {args.populated_lefs}")
base = args.routed.parent
pads = json.loads((base / "pads.json").read_text())
cut_plan.check(pads)
libraries = lef_files_in(args.populated_lefs.resolve()) if args.populated_lefs else carrier_lef_files(base)
layout = read_def_layout(args.routed, args.technology, libraries)
cell = layout.top_cell()
layers = {layout.get_info(i).name: i for i in layout.layer_indices()}
template = db.Layout()
template.read(str(args.template))
assert template.dbu == 0.001
io = [
    i
    for i in template.top_cell().each_inst()
    if i.cell.name.startswith("gf180mcu_fd_io__")
]
assert len(io) == 1140

rings = supply_rings(section(args.routed.read_text(), "SPECIALNETS"))
if args.populated_lefs:
    from probe_carrier import placements
    by_pad = placements(template, template.top_cell(), args.routed, args.populated_lefs)
else:
    by_pad = {f"pad{i}": inst for i, inst in enumerate(io)}
metal2 = defaultdict(db.Region)
for shape in cell.shapes(layers["Metal2"]).each():
    net = shape.property(1)
    if net in ("VDD", "VSS") and shape.polygon:
        metal2[net].insert(shape.polygon)
targets = {
    tuple(f["ring"]): (pad["net"], f["ring_layer"])
    for pad in pads.values() for f in pad["fingers"]
}
ring_contacts = set()
via2_pads = defaultdict(db.Region)
vias = defaultdict(Counter)
for inst in cell.each_inst():
    pt = (inst.trans.disp.x, inst.trans.disp.y)
    if pt not in targets or not inst.cell.name.startswith("VIA_"):
        continue
    net, ring_layer = targets[pt]
    for level in (2, 3, 4):
        cuts = db.Region(inst.cell.begin_shapes_rec(layers[f"Via{level}"]))
        if not cuts.is_empty():
            cuts.merge()
            vias[pt][level] += cuts.size()
            if level == 2:
                via2_pads[pt] += db.Region(inst.cell.begin_shapes_rec(layers["Metal2"])).transformed(inst.trans)
            if ring_layer == f"Metal{level + 1}":
                enclosure = db.Region(inst.cell.begin_shapes_rec(layers[ring_layer])).transformed(inst.trans)
                if not (enclosure & rings[net, ring_layer]).is_empty():
                    ring_contacts.add(pt)
results = {}
errors = []
for pad, info in pads.items():
    inst = by_pad[pad]
    assert inst.cell.name == info["master"]
    placed = db.Region(inst.cell.begin_shapes_rec(template.layer(36, 0))).transformed(
        inst.trans
    )
    for n, finger in enumerate(info["fingers"]):
        x, y = finger["pad_m2"]
        a, b = finger["ring"]
        # The 1µm² contact square straddles the inside end of the pad pin.
        contact = db.Region(
            db.Box(x // 2 - 500, y // 2 - 500, x // 2 + 500, y // 2 + 500)
        )
        on_pad = (contact - placed).is_empty()
        # Leave one DBU inside the nominal 4µm width to avoid boundary-only intersections.
        if y != b:
            assert x == a or args.populated_lefs
            stripe = db.Box(x - 3999, min(y, b), x + 3999, max(y, b))
        else:
            stripe = db.Box(min(x, a), y - 3999, max(x, a), y + 3999)
        intact = (db.Region(stripe) - metal2[info["net"]]).is_empty()
        via = sorted(vias[a, b].items())
        expected = sorted(map(tuple, finger["cuts"]))
        row = {"pad_port": on_pad, "complete_stripe": intact, "via_cuts": via}
        on_ring = (a, b) in ring_contacts
        on_strap = True
        if args.populated_lefs:  # The five-macro replay pins its original JSON digest.
            row["ring_contact"] = on_ring
            landing = via2_pads[a, b]
            on_strap = not landing.is_empty() and (landing - metal2[info["net"]]).is_empty()
            row["strap_covers_via2"] = on_strap
        key = f"{pad}/{n}"
        results[key] = row
        if not on_pad or not intact or via != expected or not on_ring or not on_strap:
            errors.append(key)
report = {
    "finger_count": len(results),
    "failed": errors,
    "cut_count": sum(sum(v for _, v in row["via_cuts"]) for row in results.values()),
    "fingers": results,
}
args.out.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
print("fingers", len(results), "cut contacts", report["cut_count"], "failed", errors)
assert len(results) == 108 and not errors
