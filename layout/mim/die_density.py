#!/usr/bin/env python3
"""Bound the die-level density rules for the MIM macros at each window pitch.

The gating die-precheck native deck (``wafer_space.pdk.open_pdks_commit`` =
open_pdks 792ef67 / ``gf180mcu_fd_pv@a561909c``, ``rule_decks/density.rb``;
its eight global-ratio rules are byte-identical to the macro flow's open_pdks
f6eeac7 / ``gf180mcu_fd_pv@e766ad19``, while 792ef67 also executes local COMP
void check ``DCF.1a``) evaluates DCF.1b, PL.8, M1.4, M2.4, M3.4, M4.4, M5.4
and MT.3 as one ratio, ``layer area / extent.sized(0).area``, over the extent
of the layout it is run on. On the submitted die that extent is the full 3,932 x 5,122 um slot (decision
0001 T1), not any one macro. Inputs include the following records:

* the template die's measured ratios, read from the template die's own
  committed precheck record (``TEMPLATE_PRECHECK_RECORD``; the same density
  deck run on the prechecked stream), whichever die ``layout/die.json``
  names, and
* the placed Kelvin macro outlines in ``power-grid.json``, and
* the union area of Metal2 drawing and dummy shapes, keyed by GDS SHA-256
  in ``metal2-areas.json`` for the two AC manifests.

The zero-contribution budget charges the full macro footprint to every layer.
For M2.4 the stream-based bound credits actual Metal2 at both pitches and
assumes fully covered template area is displaced. Both estimates assume
coverage outside the outlines stays fixed. The populated die's precheck is
the final gate.

    python3 -I layout/mim/die_density.py          # print the record
    python3 -I layout/mim/die_density.py --record # write die-density.json
"""

import argparse
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WINDOW_UM = 175
ACROSS, DOWN = 5, 4
PERIMETER_CODES = ("454", "455")
BUILT_PITCH_UM = 175
AC_RECORDS = {175: "20261201-210847-9a732e2-ac", 260: "20261127-043435-f6bf3eb-ac"}
METAL2_AREAS = HERE / "metal2-areas.json"
# The empty wafer.space template die and its passing precheck record: the
# stream the bound is measured against, not whichever die is promoted.
TEMPLATE_GDS_SHA256 = "6a97d4cbd25f4feccf44ed9ac0887d6254208b83050c3e8934672e35d3e8a8a8"
TEMPLATE_PRECHECK_RECORD = "20261126-151012-c937349-die"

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
    """Per-layer percent over the die, from the template die's committed
    precheck density log."""
    record = ROOT / "layout/precheck/records" / TEMPLATE_PRECHECK_RECORD
    summary = json.loads((record / "record.json").read_text())
    if summary["status"] != "pass" or summary["input"]["sha256"] != TEMPLATE_GDS_SHA256:
        raise ValueError(
            f"Precheck record {TEMPLATE_PRECHECK_RECORD} is not a pass on the "
            "template die"
        )
    log = (record / "flow/06-klayout-density/klayout-density.log").read_text()
    ratios = {
        label: float(value)
        for label, value in re.findall(r": (\w+) ratio: ([\d.]+) %", log)
    }
    if {label for _, label, _ in RULES} - set(ratios):
        raise ValueError("Precheck density log lacks a ratio the deck prints")
    return TEMPLATE_PRECHECK_RECORD, ratios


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


def stream_digests(pitch):
    manifest = HERE / "records" / AC_RECORDS[pitch] / "manifest.json"
    return {str(row["select_code"]): row["gds_sha256"]
            for row in json.loads(manifest.read_text())["structures"].values()}


def measure_metal2(directory, pitch):
    """Union Metal2 drawing and dummy polygons across each verified hierarchy."""
    import klayout.db as db

    areas = {}
    for code, digest in stream_digests(pitch).items():
        stream = directory / f"mim_{code}.gds"
        if hashlib.sha256(stream.read_bytes()).hexdigest() != digest:
            raise ValueError(f"{stream} differs from the {pitch} µm manifest")
        layout = db.Layout()
        layout.read(str(stream))
        metal = db.Region()
        for datatype in (0, 4):
            layer = layout.find_layer(36, datatype)
            if layer is not None:
                metal += db.Region(layout.top_cell().begin_shapes_rec(layer))
        areas[digest] = round(metal.merged().area() * layout.dbu**2, 6)
    return areas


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
        "assumption": "rules and budget assume zero macro coverage. measured_metal2 credits GDS metal "
                      "with fully covered template area displaced and the rest of the die held fixed",
        "die_density_budget": density_budget(ratios, die_um2, built_footprint),
        "pitches": {},
    }
    metal2_areas = json.loads(METAL2_AREAS.read_text())
    for pitch in AC_RECORDS:
        footprint = footprint_um2(built, pitch)
        perimeter = footprint_um2({c: built[c] for c in PERIMETER_CODES}, pitch)
        share, rows = evaluate(ratios, die_um2, footprint)
        areas = {code: metal2_areas[digest] for code, digest in stream_digests(pitch).items()}
        lower_bound = ratios["Metal2"] - 100 * (footprint - sum(areas.values())) / die_um2
        report["pitches"][str(pitch)] = {
            "measured_metal2": {
                "manifest": AC_RECORDS[pitch],
                "area_um2_by_code": areas,
                "die_lower_bound_percent": round(lower_bound, 4),
            },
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
    parser.add_argument("--archive-260", type=Path, metavar="DIR",
                        help="remeasure Metal2 in both builds using the archived 260 µm GDS directory")
    args = parser.parse_args()
    if args.archive_260:
        areas = measure_metal2(HERE, 175) | measure_metal2(args.archive_260, 260)
        if args.record:
            METAL2_AREAS.write_text(json.dumps(areas, indent=2, sort_keys=True) + "\n")
        elif areas != json.loads(METAL2_AREAS.read_text()):
            raise ValueError("Metal2 areas differ from the two sets of GDS streams")
    text = json.dumps(build(), indent=2) + "\n"
    target = HERE / "die-density.json"
    if args.record:
        target.write_text(text)
    elif target.read_text() != text:
        raise ValueError("die-density.json differs from the committed records")
    print(text, end="")


if __name__ == "__main__":
    main()
