"""Extend the six inward-facing Metal2 supply fingers of each bonded power pad to its core ring."""

from collections import Counter
from pathlib import Path
import json
import re
import shutil
import sys

import klayout.db as db

src, template, out = map(Path, sys.argv[1:])
out.mkdir(exist_ok=True)
metadata = (
    "route.tcl",
    "banks.json",
    "control-pins.json",
    "endpoints.json",
    "contacts.json",
)
for file in [*src.glob("*.lef"), *(src / name for name in metadata)]:
    shutil.copyfile(file, out / file.name)
design = (src / "trial.def").read_text()
layout = db.Layout()
layout.read(str(template))
assert layout.dbu == 0.001
ring_geometry = {}
for net, section in re.findall(
    r"^    - (VDD|VSS) \( \* \1 \) \+ USE (?:POWER|GROUND)\n(.*?) ;$",
    design,
    flags=re.M | re.S,
):
    stripes = [
        (layer, *map(int, (x1, y1, x2, y2)))
        for layer, x1, y1, x2, y2 in re.findall(
            r"(Metal[45]) 50000 \+ SHAPE RING \( (\d+) (\d+) \) \( (\d+) (\d+) \)",
            section,
        )
    ]
    assert len(stripes) == 4
    ring_geometry[net] = stripes

wires = {"VDD": [], "VSS": []}
trace = {}
for index, inst in enumerate(
    x
    for x in layout.top_cell().each_inst()
    if x.cell.name.startswith("gf180mcu_fd_io__")
):
    master = inst.cell.name
    if not master.endswith(("__dvdd", "__dvss")):
        continue
    pin = master.split("__")[1].upper()
    # The shuttle connects the foundry DVDD/VDD pair and the DVSS/VSS pair.
    net = {"DVDD": "VDD", "DVSS": "VSS"}[pin]
    name = f"pad{index}"
    assert f"- {name} {master} + FIXED " in design, name
    lef = (src / (master + ".lef")).read_text()
    block = lef.split("  PIN " + pin + "\n", 1)[1].split("  END " + pin + "\n", 1)[0]
    rectangles = [
        tuple(map(float, rect.split()))
        for rect in re.findall(r"LAYER Metal2 ;\n        RECT ([.\d ]+) ;", block)
    ]
    fingers = [
        (x1, y1, x2, y2)
        for x1, y1, x2, y2 in rectangles
        if y2 == 350 and x2 - x1 >= 9.5
    ]
    assert len(fingers) == 6, (name, fingers)
    # The source template uses nanometres. The parent DEF uses 2,000 units per micron.
    normal = inst.trans.trans(db.Point(0, 1000)) - inst.trans.trans(db.Point(0, 0))
    ring_layer = "Metal4" if normal.x else "Metal5"
    endpoints = []
    for x1, _, x2, y2 in fingers:
        at = inst.trans.trans(
            db.Point(round(1000 * (x1 + x2) / 2), round(1000 * (y2 - 0.5)))
        )
        px, py = 2 * at.x, 2 * at.y
        candidates = []
        for layer, ax, ay, bx, by in ring_geometry[net]:
            if layer != ring_layer:
                continue
            if (
                normal.x
                and min(ay, by) <= py <= max(ay, by)
                and (ax - px) * normal.x > 0
            ):
                candidates.append((abs(ax - px), ax, py))
            if (
                normal.y
                and min(ax, bx) <= px <= max(ax, bx)
                and (ay - py) * normal.y > 0
            ):
                candidates.append((abs(ay - py), px, ay))
        if not candidates:
            raise ValueError(
                f"No inward-facing {net} core ring for {name} on {ring_layer}"
            )
        length, x, y = min(candidates)
        assert 0 < length < 250000, (name, length)
        wires[net].append(
            f"      NEW Metal2 8000 + SHAPE STRIPE ( {px} {py} ) ( {x} {y} )"
        )
        for n in range(2, int(ring_layer[-1])):
            shape = "10_60_10_60" if n == 4 else "0_60_10_60"
            wires[net].append(
                f"      NEW Metal{n} 0 + SHAPE STRIPE ( {x} {y} ) Via{n}_2X2_{shape}_H_H"
            )
        endpoints.append({"pad_m2": [px, py], "ring": [x, y], "ring_layer": ring_layer})
    trace[name] = {"net": net, "master": master, "pin": pin, "fingers": endpoints}
for net, lines in wires.items():
    pattern = rf"(^    - {net} \( \* {net} \) \+ USE (?:POWER|GROUND)\n.*?)( ;)$"
    design, count = re.subn(
        pattern,
        lambda m: m[1] + "\n" + "\n".join(lines) + " ;",
        design,
        flags=re.S | re.M,
    )
    assert count == 1
assert len(trace) == 18 and sum(len(row["fingers"]) for row in trace.values()) == 108
assert Counter(row["net"] for row in trace.values()) == {"VDD": 8, "VSS": 10}
(out / "trial.def").write_text(design)
(out / "pads.json").write_text(json.dumps(trace, indent=2) + "\n")
