#!/usr/bin/env python3
"""Bound the die-level density rules for the MIM macros at each window pitch.

The pinned native deck (open_pdks f6eeac7, ``rule_decks/density.rb``) evaluates
DCF.1b, PL.8, M1.4, M2.4, M3.4, M4.4, M5.4 and MT.3 as one ratio,
``layer area / extent.sized(0).area``, over the extent of the layout it is run
on. On the submitted die that extent is the full 3,932 x 5,122 um slot (decision
0001 T1), not any one macro. This script combines two committed records:

* the template die's measured ratios, read from the precheck record named by
  ``layout/die.json`` (the same density deck run on the prechecked stream), and
* the placed Kelvin macro outlines in ``power-grid.json``.

Worst case: every macro contributes no density of its own and each displaced
template region was fully covered, so the die ratio falls by exactly the macro
footprint's share of the die. A rule that still passes under that bound passes
whatever the macros' own coverage is; the integrated die's own precheck remains
the final gate. Pitches other than the built one are scaled from the built
outlines, because the 20 windows are five across and four down.

    python3 -I layout/mim/die_density.py          # print the record
    python3 -I layout/mim/die_density.py --record # write die-density.json
"""

import argparse
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WINDOW_UM = 175
ACROSS, DOWN = 5, 4
PERIMETER_CODES = ("454", "455")
BUILT_PITCH_UM = 175
PITCHES_UM = (175, 260)

# (rule, label in klayout-density.log, minimum percent). The deck fails a rule
# when its ratio is below the minimum; MT.3 shares the Metal5 layer on the
# five-level stack, so its ratio is the Metal5 ratio.
RULES = (
    ("DCF.1b", "COMP", 25),
    ("PL.8", "Poly2", 14),
    ("M1.4", "Metal1", 30),
    ("M2.4", "Metal2", 30),
    ("M3.4", "Metal3", 30),
    ("M4.4", "Metal4", 30),
    ("M5.4", "Metal5", 30),
    ("MT.3", "MetalTop", 30),
)


def template_ratios():
    """Per-layer percent over the die, from the committed precheck density log."""
    die = json.loads((ROOT / "layout/die.json").read_text())
    record = ROOT / "layout/precheck/records" / die["precheck_record"]
    log = (record / "flow/06-klayout-density/klayout-density.log").read_text()
    ratios = {
        label: float(value)
        for label, value in re.findall(r": (\w+) ratio: ([\d.]+) %", log)
    }
    if {label for _, label, _ in RULES} - set(ratios):
        raise ValueError("Precheck density log lacks a ratio the deck prints")
    return die["precheck_record"], ratios


def die_area_um2():
    die = json.loads((ROOT / "layout/toolchain.json").read_text())["die"]
    return die["width_um"] * die["height_um"]


def outlines_um(grid):
    scale = grid["dbu_per_um"]
    result = {}
    for name, (left, bottom, right, top) in grid["macro_bboxes_dbu"].items():
        result[name.split("_")[1]] = ((right - left) / scale, (top - bottom) / scale)
    return result


def footprint_um2(built, pitch):
    """Total macro outline area when the windows sit on `pitch` instead of the built one."""
    total = 0.0
    for code, (width, height) in built.items():
        if code in PERIMETER_CODES:
            width += (ACROSS - 1) * (pitch - BUILT_PITCH_UM)
            height += (DOWN - 1) * (pitch - BUILT_PITCH_UM)
        total += width * height
    return total


def evaluate(ratios, die_um2, footprint):
    share = 100 * footprint / die_um2
    rows = []
    for rule, label, minimum in RULES:
        worst = ratios[label] - share
        rows.append(
            {
                "rule": rule,
                "template_percent": ratios[label],
                "minimum_percent": minimum,
                "worst_case_percent": round(worst, 4),
                "margin_points": round(worst - minimum, 4),
                "pass": worst >= minimum,
            }
        )
    return share, rows


def build():
    record, ratios = template_ratios()
    grid = json.loads((HERE / "power-grid.json").read_text())
    built = outlines_um(grid)
    core = grid["core_dbu"]
    core_um2 = (core[2] - core[0]) * (core[3] - core[1]) / grid["dbu_per_um"] ** 2
    die_um2 = die_area_um2()
    report = {
        "schema": "gf180-cryo-char.mim.die-density/1",
        "deck": "gf180mcuD open_pdks f6eeac7 rule_decks/density.rb: layer area / extent area",
        "template_precheck_record": record,
        "die_area_um2": die_um2,
        "core_area_um2": core_um2,
        "built_pitch_um": BUILT_PITCH_UM,
        "assumption": "macros add no density and displace fully covered template area",
        "pitches": {},
    }
    for pitch in PITCHES_UM:
        footprint = footprint_um2(built, pitch)
        perimeter = footprint_um2({c: built[c] for c in PERIMETER_CODES}, pitch)
        share, rows = evaluate(ratios, die_um2, footprint)
        report["pitches"][str(pitch)] = {
            "macro_footprint_um2": round(footprint, 1),
            "perimeter_macros_footprint_um2": round(perimeter, 1),
            "perimeter_macros_percent_of_core": round(100 * perimeter / core_um2, 4),
            "footprint_percent_of_die": round(share, 4),
            "rules": rows,
            "all_pass": all(row["pass"] for row in rows),
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    text = json.dumps(build(), indent=2) + "\n"
    target = HERE / "die-density.json"
    if args.record:
        target.write_text(text)
    elif target.read_text() != text:
        raise ValueError("die-density.json differs from the committed records")
    print(text, end="")


if __name__ == "__main__":
    main()
