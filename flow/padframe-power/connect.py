"""Extend the six inward-facing Metal2 supply fingers of each bonded power pad to its core ring.

The straps land on the ring with the tech LEF's 2x2 via arrays and the static tie-bank
stacks keep their single-cut vias. Both land legally for the wafer.space precheck deck
(issue #93): KLayout's DEF reader gives special-net wires no end extension, so each strap
is carried to its via's far pad edge, a landing via never sits within 0.28 um of a Metal4
stripe, and every isolated via landing pad is completed to the 0.1444 um2 metal minimum.
"""

from collections import Counter
from pathlib import Path
import json
import re
import shutil
import sys

import klayout.db as db

import cut_plan

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from layout.carrier import SUPPLY_PAIRS  # noqa: E402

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
# DEF units are half a nanometre: the 2x2 landing via's pad half-width is 0.45 um and the
# deck's metal spacing and via-array spacing are 0.28 and 0.36 um.
PAD_REACH = 900
STRIPE_CLEARANCE = PAD_REACH + 2 * 280
# A 0.28 um wire of this length completes a stacked single-cut landing pad, whose two
# 0.28 x 0.38 um rectangles overlap in a 0.1344 um2 cross, under the 0.1444 um2 minimum:
# the union with the 0.6 um stub is 0.196 um2.
STUB_HALF_LENGTH = 600
ring_geometry = {}
mesh_stripes = {}
tie_stacks = {}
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
    mesh_stripes[net] = [
        (int(x) - 5000, int(x) + 5000)
        for x in re.findall(r"Metal4 10000 \+ SHAPE STRIPE \( (\d+) \d+ \) \( \d+ \d+ \)", section)
    ]
    tie_stacks[net] = [
        (int(x), int(y))
        for x, y in re.findall(
            r"NEW Metal3 0 \+ SHAPE STRIPE \( (\d+) (\d+) \) Via3_HV(?: ;)?(?:\n|$)", section
        )
    ]
    assert len(tie_stacks[net]) == 47, (net, len(tie_stacks[net]))
    assert len(mesh_stripes[net]) == {"VDD": 85, "VSS": 86}[net], (net, len(mesh_stripes[net]))


def clears(attempt, reach, stripes):
    """Whether a landing pad of half-width ``reach`` at ``attempt`` misses every stripe by 0.28 um."""
    return not any(attempt + reach + 560 > left and attempt - reach - 560 < right
                   for left, right in stripes)


def clear_of_stripes(x, stripes, finger_half_width):
    """Nearest abscissa to x, within the finger, whose 2x2 landing pad clears every stripe, or None."""
    best = None
    for attempt in [x] + [
        edge + sign * STRIPE_CLEARANCE
        for left, right in stripes
        for edge in (left, right)
        for sign in (-1, 1)
    ]:
        if abs(attempt - x) > finger_half_width - 4000 or not clears(attempt, PAD_REACH, stripes):
            continue
        if best is None or abs(attempt - x) < abs(best - x):
            best = attempt
    return best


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
    net = SUPPLY_PAIRS[pin]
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
        # The Metal5 landing leaves isolated Via3 and Via4 pads on Metal4, beside the vertical
        # mesh stripes of both polarities: M4.2a and V4.2b (issue #93). Slide the strap while its
        # 2x2 pad fits beside a stripe; inside a stripe pair, one micron apart, land the 0.28 um
        # wide two-cut vias in the gap instead.
        cuts = [(n, 4) for n in range(2, int(ring_layer[-1]))]
        if normal.y:
            stripes = mesh_stripes["VDD"] + mesh_stripes["VSS"]
            slid = clear_of_stripes(px, stripes, (x2 - x1) * 1000)
            if slid is None:
                assert clears(px, 280, stripes), (name, px)
                cuts = [(2, 4), (3, 2), (4, 2)]
            else:
                px = x = slid
        wires[net].append(
            f"      NEW Metal2 8000 + SHAPE STRIPE ( {px} {py} ) ( {x} {y} )"
        )
        # The reader stops a special-net wire at its last point, so the strap alone leaves
        # the far cuts of the 2x2 via to the via's own pad, which encloses them by zero on
        # its short axis: V2.3b (issue #93). Carry the strap to the pad's far edge.
        dx, dy = ((0, PAD_REACH) if y > py else (0, -PAD_REACH)) if normal.y else (
            (PAD_REACH, 0) if x > px else (-PAD_REACH, 0)
        )
        wires[net].append(
            f"      NEW Metal2 8000 + SHAPE STRIPE ( {x} {y} ) ( {x + dx} {y + dy} )"
        )
        for n, count in cuts:
            shape = "10_60_10_60" if n == 4 else "0_60_10_60"
            via = f"Via{n}_2X2_{shape}_H_H" if count == 4 else f"Via{n}_2CUT_V"
            wires[net].append(
                f"      NEW Metal{n} 0 + SHAPE STRIPE ( {x} {y} ) {via}"
            )
        endpoints.append(
            {"pad_m2": [px, py], "ring": [x, y], "ring_layer": ring_layer, "cuts": cuts}
        )
    trace[name] = {"net": net, "master": master, "pin": pin, "fingers": endpoints}
# Each tie bank's single-cut stack lands a cross of two 0.28 x 0.38 um pads on Metal2 and
# on Metal3, 0.1344 um2 against the deck's 0.1444 um2 minimum: M2.3 and M3.3 (issue #93).
for net, stacks in tie_stacks.items():
    for x, y in stacks:
        wires[net].append(
            f"      NEW Metal2 560 + SHAPE STRIPE ( {x} {y - STUB_HALF_LENGTH} ) ( {x} {y + STUB_HALF_LENGTH} )"
        )
        wires[net].append(
            f"      NEW Metal3 560 + SHAPE STRIPE ( {x - STUB_HALF_LENGTH} {y} ) ( {x + STUB_HALF_LENGTH} {y} )"
        )
for net, lines in wires.items():
    pattern = rf"(^    - {net} \( \* {net} \) \+ USE (?:POWER|GROUND)\n.*?)( ;)$"
    design, count = re.subn(
        pattern,
        lambda m: m[1] + "\n" + "\n".join(lines) + " ;",
        design,
        flags=re.S | re.M,
    )
    assert count == 1
assert len(trace) == 18 and sum(len(row["fingers"]) for row in trace.values()) == 108, (len(trace), sum(len(row["fingers"]) for row in trace.values()))
assert Counter(row["net"] for row in trace.values()) == {"VDD": 8, "VSS": 10}
cut_plan.check(trace)
(out / "trial.def").write_text(design)
(out / "pads.json").write_text(json.dumps(trace, indent=2) + "\n")
