"""Fault control: open the complement's Metal2 trunk on a copy of the receiver stream."""

import argparse
from pathlib import Path

import klayout.db as db

from assemble import stream
from layout.selection import route

# Centre of the cut on the ro_read_b trunk and its 0.8 µm length, in nanometres.
CENTRE = (1809920, 1350400)
LENGTH = 800
WIDTH = 280


def open_trunk(source, output):
    layout = stream(source)
    top = layout.top_cell()
    shapes = top.shapes(layout.layer(36, 0))
    x, y = CENTRE
    cut = db.Region(db.Box(x - 1000, y - LENGTH // 2, x + 1000, y + LENGTH // 2))
    metal = db.Region(shapes)
    if (metal & cut).area() != WIDTH * LENGTH:
        raise ValueError("The cut does not cross exactly one receiver trunk")
    shapes.clear()
    shapes.insert(metal - cut)
    options = route.options()
    options.select_cell(top.cell_index())
    layout.write(str(output), options)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    open_trunk(args.source, args.output)
