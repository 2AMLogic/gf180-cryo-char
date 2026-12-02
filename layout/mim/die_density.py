#!/usr/bin/env python3
"""Bound the die-level density rules for the MIM macros at each window pitch.

The gating die-precheck native deck (``wafer_space.pdk.open_pdks_commit`` =
open_pdks 792ef67 / ``gf180mcu_fd_pv@a561909c``, ``rule_decks/density.rb``;
its eight global-ratio rules are byte-identical to the macro flow's open_pdks
f6eeac7 / ``gf180mcu_fd_pv@e766ad19``, while 792ef67 also executes local COMP
void check ``DCF.1a``) evaluates DCF.1b, PL.8, M1.4, M2.4, M3.4, M4.4, M5.4
and MT.3 as one ratio, ``layer area / extent.sized(0).area``, over the extent
of the layout it is run on. On the submitted die that extent is the full 3,932 x 5,122 um slot (decision
0001 T1), not any one macro. This script combines two committed records:

* the template die's measured ratios, read from the precheck record named by
  ``layout/die.json`` (the same density deck run on the prechecked stream), and
* the placed Kelvin macro outlines in ``power-grid.json``.

Worst case: every macro contributes no density of its own and each displaced
template region was fully covered, so the die ratio falls by exactly the macro
footprint's share of the die. Because the delivered codes 454 and 455 contain
0% COMP, Poly2, Metal1 and Metal2 and zero datatype-4 fill (DM.8 excludes dummy
metal inside the plate arrays on M1.4/M2.4, while the pinned fill_partitions.py
conservatively extends the 6 um FuseTop halo to FEOL fill on DCF.1b/PL.8 and
declines to fill the outer annulus), the zero-contribution half is exact for
the delivered streams on those four rules; macro metal only adds margin on
M3.4, M4.4, M5.4 and MT.3. For comparison, the script also reports the proportional model
(displacing template area at the die's own average ratio, ``r_0 * (1 - share)``)
and the resulting aggregate die-level density budget on the binding rule (M2.4)
for the remaining 489 selection codes. The integrated die's own precheck remains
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


def gating_pdk_commit():
    pdk = json.loads((ROOT / "layout/toolchain.json").read_text())["wafer_space"]["pdk"]
    return pdk["open_pdks_commit"]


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
        template = ratios[label]
        worst = template - share
        proportional = template * (1.0 - footprint / die_um2)
        rows.append(
            {
                "rule": rule,
                "template_percent": template,
                "minimum_percent": minimum,
                "worst_case_percent": round(worst, 4),
                "margin_points": round(worst - minimum, 4),
                "proportional_percent": round(proportional, 4),
                "proportional_margin_points": round(proportional - minimum, 4),
                "pass": worst >= minimum,
            }
        )
    return share, rows


def density_budget(ratios, die_um2, built_footprint):
    """Aggregate zero-coverage footprint budget on the binding rule across the die."""
    binding_rule, binding_label, binding_min = min(
        RULES, key=lambda item: ratios[item[1]] - item[2]
    )
    template = ratios[binding_label]
    worst_allowable = die_um2 * (template - binding_min) / 100.0
    prop_allowable = die_um2 * (template - binding_min) / template
    return {
        "binding_rule": binding_rule,
        "layer": binding_label,
        "template_percent": template,
        "minimum_percent": binding_min,
        "mim_footprint_um2": round(built_footprint, 1),
        "worst_case_allowable_um2": round(worst_allowable, 1),
        "worst_case_mim_share_percent": round(100.0 * built_footprint / worst_allowable, 2),
        "worst_case_remaining_um2": round(worst_allowable - built_footprint, 1),
        "proportional_allowable_um2": round(prop_allowable, 1),
        "proportional_mim_share_percent": round(100.0 * built_footprint / prop_allowable, 2),
        "proportional_remaining_um2": round(prop_allowable - built_footprint, 1),
    }


def build():
    record, ratios = template_ratios()
    grid = json.loads((HERE / "power-grid.json").read_text())
    built = outlines_um(grid)
    core = grid["core_dbu"]
    core_um2 = (core[2] - core[0]) * (core[3] - core[1]) / grid["dbu_per_um"] ** 2
    die_um2 = die_area_um2()
    built_footprint = footprint_um2(built, BUILT_PITCH_UM)
    pdk_short = gating_pdk_commit()[:7]
    report = {
        "schema": "gf180-cryo-char.mim.die-density/1",
        "deck": f"gf180mcuD open_pdks {pdk_short} rule_decks/density.rb: layer area / extent area",
        "template_precheck_record": record,
        "die_area_um2": die_um2,
        "core_area_um2": core_um2,
        "built_pitch_um": BUILT_PITCH_UM,
        "assumption": "macros add no density and displace fully covered template area",
        "die_density_budget": density_budget(ratios, die_um2, built_footprint),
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
