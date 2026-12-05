"""Fault control: open one pad-control Metal2 route on a copy of the pad-control stream."""

import argparse
from pathlib import Path

import klayout.db as db

from assemble import stream
from layout.selection import route

# Centre of the cut on the static_pad1016_A trunk and its 0.8 µm length, in nanometres.
NET = "static_pad1016_A"
CENTRE = (2538480, 470000)
LENGTH = 800
WIDTH = 280


def open_route(source, output):
    layout = stream(source)
    top = layout.top_cell()
    shapes = top.shapes(layout.layer(36, 0))
    x, y = CENTRE
    # The neighbouring pad controls run 0.56 µm away, so the cut stays on one track.
    cut = db.Region(db.Box(x - WIDTH, y - LENGTH // 2, x + WIDTH, y + LENGTH // 2))
    metal = db.Region(shapes)
    if (metal & cut).area() != WIDTH * LENGTH:
        raise ValueError("The cut does not cross exactly one pad-control route")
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
    open_route(args.source, args.output)
