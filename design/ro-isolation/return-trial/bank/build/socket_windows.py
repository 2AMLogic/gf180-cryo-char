"""Derive the 21 Metal2 socket windows of the earlier oscillator bank.

The isolated bank keeps the contacts of `design/bank/ro_bank.gds`, so the
carrier meets them where it did before. This applies the carrier view's rule
(`build_views` in `flow/shuttle-stream/specimen_banks.py`) to that bank: at
each pin label of its socket record, the largest square of the tried half
widths that lies wholly inside drawn metal, or else the largest drawn
rectangle at least 0.28 um wide within 0.5 um that holds the label, relative
to the lower-left corner of the mask.

    python socket_windows.py <ro_bank.gds> <socket.json>
"""
from pathlib import Path
import json
import sys

import klayout.db as db

from assemble import stream
from specimen_banks import PHYSICAL_LAYERS, contacts, pin_labels

HALVES = (500, 400, 300, 250, 200, 150, 140)


def windows(path):
    src = stream(path)
    cell = src.top_cell()
    origin = cell.bbox().p1
    shift = db.Trans(-origin.x, -origin.y)
    drawn = {n: db.Region(cell.begin_shapes_rec(src.layer(n, 0))).merged() for n in PHYSICAL_LAYERS}
    pins = {}
    for pin, _, layer, x, y in contacts(path, cell, pin_labels(cell)):
        for half in HALVES:
            rect = db.Box(x - half, y - half, x + half, y + half)
            if (db.Region(rect) - drawn[layer]).is_empty():
                break
        else:
            near = drawn[layer] & db.Region(db.Box(x - 500, y - 500, x + 500, y + 500))
            boxes = [
                part.bbox()
                for poly in near.each()
                for part in poly.decompose_trapezoids()
                if part.bbox().area() == part.area()
                and part.bbox().contains(db.Point(x, y))
                and min(part.bbox().width(), part.bbox().height()) >= 280
            ]
            if not boxes:
                raise ValueError(f"No 0.28 um access at {pin}")
            rect = max(boxes, key=lambda b: b.area())
        if layer != 36 or pin in pins:
            raise ValueError(f"Expected one Metal2 contact named {pin}")
        q, bb = shift * db.Point(x, y), shift * rect
        pins[pin] = {"center_nm": [q.x, q.y], "rect_nm": [bb.left, bb.bottom, bb.right, bb.top]}
    if len(pins) != 21:
        raise ValueError(f"Expected the 21 contacts of the earlier bank, found {len(pins)}")
    return pins


if __name__ == "__main__":
    source, dest = Path(sys.argv[1]), Path(sys.argv[2])
    dest.write_text(json.dumps(windows(source), indent=2, sort_keys=True) + "\n")
