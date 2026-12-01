# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14"]
# ///
"""Check the physical FuseTop rectangles against each declared perimeter MIM window."""
import argparse
from collections import Counter
from pathlib import Path

import klayout.db as db

# Dimensions in nm, from spec/structure-map.md. The first plate is centered at
# (0, 0). Each of the 5 by 4 windows is indexed by the same plate-center anchor.
WINDOW = 175_000
PITCH = 175_000
PLATES = {454: (5_000, 12_400, 14, 4_400), 455: (10_000, 20_000, 9, 2_500)}


def check(code, stream):
    layout = db.Layout()
    layout.read(str(stream))
    top = layout.top_cell()
    if layout.dbu != 0.001 or top is None or top.name != f"mim_{code}":
        raise ValueError("Unexpected specimen or GDS grid")
    side, pitch, repetitions, inset = PLATES[code]
    if side + (repetitions - 1) * pitch + 2 * inset != WINDOW:
        raise ValueError("Plate span and edge clearances differ from the 175 µm window")
    expected = Counter()
    for ix in range(5):
        for iy in range(4):
            for col in range(repetitions):
                for row in range(repetitions):
                    x = ix * PITCH + col * pitch - side // 2
                    y = iy * PITCH + row * pitch - side // 2
                    expected[x, y, x + side, y + side] += 1
    found = Counter()
    for polygon in db.Region(top.begin_shapes_rec(layout.layer(75, 0))).each():
        box = polygon.bbox()
        if polygon.area() != box.area():
            raise ValueError("The FuseTop mask contains a nonrectangular plate")
        found[box.left, box.bottom, box.right, box.top] += 1
    if found != expected:
        raise ValueError(f"{code}: {(expected - found).total()} missing or displaced plates, "
                         f"{(found - expected).total()} unexpected plates")
    return sum(found.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("code", type=int, choices=PLATES)
    parser.add_argument("stream", type=Path)
    args = parser.parse_args()
    print(f"{check(args.code, args.stream)} plates match all 20 windows")
