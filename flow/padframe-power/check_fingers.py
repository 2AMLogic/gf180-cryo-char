"""Verify the individual Metal2 pad fingers and all cuts in their landing via arrays."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

import klayout.db as db

import cut_plan

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from layout.carrier import carrier_lef_files, lef_files_in, read_def_layout  # noqa: E402

p = argparse.ArgumentParser(description=__doc__)
for key in ("routed", "template", "technology", "out"):
    p.add_argument(key, type=Path)
p.add_argument("--populated-lefs", type=Path, help="Use the populated carrier LEFs and named DEF placements")
args = p.parse_args()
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
if args.populated_lefs:
    sys.path.insert(0, str(HERE.parent / "shuttle-stream"))
    from probe_carrier import placements
    by_pad = placements(template, template.top_cell(), args.routed, args.populated_lefs)
else:
    by_pad = {f"pad{i}": inst for i, inst in enumerate(io)}
metal2 = defaultdict(db.Region)
for shape in cell.shapes(layers["Metal2"]).each():
    net = shape.property(1)
    if net in ("VDD", "VSS") and shape.polygon:
        metal2[net].insert(shape.polygon)
targets = {tuple(f["ring"]) for v in pads.values() for f in v["fingers"]}
vias = defaultdict(Counter)
for inst in cell.each_inst():
    pt = (inst.trans.disp.x, inst.trans.disp.y)
    if pt not in targets or not inst.cell.name.startswith("VIA_"):
        continue
    for level in (2, 3, 4):
        cuts = db.Region(inst.cell.begin_shapes_rec(layers[f"Via{level}"]))
        if not cuts.is_empty():
            cuts.merge()
            vias[pt][level] += cuts.size()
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
        if x == a:
            stripe = db.Box(x - 3999, min(y, b), x + 3999, max(y, b))
        else:
            assert y == b
            stripe = db.Box(min(x, a), y - 3999, max(x, a), y + 3999)
        intact = (db.Region(stripe) - metal2[info["net"]]).is_empty()
        via = sorted(vias[a, b].items())
        expected = sorted(map(tuple, finger["cuts"]))
        row = {"pad_port": on_pad, "complete_stripe": intact, "via_cuts": via}
        key = f"{pad}/{n}"
        results[key] = row
        if not on_pad or not intact or via != expected:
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
