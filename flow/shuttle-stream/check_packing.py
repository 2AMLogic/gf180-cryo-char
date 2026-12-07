"""Measure a rectangular packing against the actual core masters in chip_top."""

import argparse
import csv
from fractions import Fraction
from itertools import combinations
from pathlib import Path

import klayout.db as db


def minimum_enclosure_area(boxes, gap):
    """Lower bound in square grid units for fixed orientations and L-infinity clearance.

    Growing every rectangle by half the clearance on each side gives disjoint
    interiors inside (W + gap) by (H + gap). On the boundary of the resulting
    area constraint, WH = W * (expanded / (W + gap) - gap) is concave in W.
    Its minimum is at the widest block's width or the tallest block's height.
    """
    width = max(box.width() for box in boxes)
    height = max(box.height() for box in boxes)
    expanded = sum((box.width() + gap) * (box.height() + gap) for box in boxes)
    if (width + gap) * (height + gap) >= expanded:
        return width * height
    at_width = width * (Fraction(expanded, width + gap) - gap)
    at_height = height * (Fraction(expanded, height + gap) - gap)
    # A grid enclosure has integral area, so the ceiling remains a lower bound.
    return -(-min(at_width, at_height) // 1)


def measure(gds, placement, gap_nm):
    if gap_nm < 0:
        raise ValueError("Clearance must be nonnegative")
    layout = db.Layout()
    layout.read(str(gds))
    if layout.dbu != 0.001 or layout.top_cell().name != "chip_top":
        raise ValueError("Expected the chip_top full-die GDS on a 1 nm grid")
    source = {}
    for inst in layout.top_cell().each_inst():
        name = inst.cell.name
        if name.startswith(("sw_bank_", "mim_", "dut_")) or name == "cryo_char_ctrl":
            if name in source:
                raise ValueError(f"Duplicate core master {name}")
            source[name] = inst.bbox()
    boxes = {}
    with placement.open() as f:
        for row in csv.DictReader(f):
            name = row["id"]
            x, y, w, h = (
                int(row[field]) for field in ("x_nm", "y_nm", "width_nm", "height_nm")
            )
            if (
                name in boxes
                or name not in source
                or (w, h) != (source[name].width(), source[name].height())
            ):
                raise ValueError(f"Incorrect or duplicated placed footprint {name}")
            boxes[name] = db.Box(x, y, x + w, y + h)
    if boxes.keys() != source.keys() or len(boxes) != 45:
        raise ValueError("Expected all 45 core macros")
    gap = min(
        max(b.left - a.right, a.left - b.right, b.bottom - a.top, a.bottom - b.top)
        for a, b in combinations(boxes.values(), 2)
    )
    if gap < gap_nm:
        raise ValueError(f"Minimum rectilinear clearance is {gap} nm")

    def metrics(boxes):
        union = db.Region()
        for box in boxes:
            union.insert(box)
        outline = union.bbox()
        return {
            "width_nm": outline.width(),
            "height_nm": outline.height(),
            "footprint_area_nm2": union.area(),
            "open_fraction": 1 - union.area() / outline.area(),
        }

    return {
        "macros": len(boxes),
        "minimum_gap_nm": gap,
        "current": metrics(source.values()),
        "packing": metrics(boxes.values()),
        "minimum_enclosure_area_nm2": minimum_enclosure_area(source.values(), gap_nm),
    }


if __name__ == "__main__":
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gds", type=Path)
    parser.add_argument("placement", type=Path)
    parser.add_argument("--gap-nm", type=int, default=4000)
    args = parser.parse_args()
    print(json.dumps(measure(args.gds, args.placement, args.gap_nm), indent=2))
