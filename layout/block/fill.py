"""Fill a pad-free block to its outline with the pinned GF180D dummy fill deck.

    python3 -m layout.block.fill wrap IN.gds OUT.gds
    python3 -m layout.block.fill transplant FILLED_WRAP.gds OUT.gds

The deck (open_pdks ``fill_all.rb``, as ``layout/fill.sh`` runs it) fills the
top cell's bounding box less a border: on the die that border is the 26 µm
seal ring, which the deck leaves to it and the COMP-void rule exempts. A
pad-free block has no seal ring, so ``wrap`` gives the deck a top cell whose
bounding box is ``PAD_NM`` larger on every side, drawn as a boundary on the
layer the frame uses for its die area, with the block instanced inside it.
The deck then fills to the block's own edge. ``transplant`` moves the seven
fill cells into the block's top cell at their places and drops the wrapper,
so the filled stream is the block and nothing else: the same readback as the
die's fill (``flow/shuttle-stream/check_fill.py``) applies to it.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from layout.gds import write_gds

# The deck's border, measured on the filled die, on the block and on the block
# under a wrapper: 26.0 µm for Metal1 to Metal3, 27.2 for poly2 and 27.5 for
# COMP, each to the deck's grid of about 0.3 µm. Padding by a little more than
# the largest brings every fill to within half a micrometre of the block's
# edge and keeps it inside.
PAD_NM = 28_000
BOUNDARY = (0, 0)
WRAPPER = "cryo_char_block_fill_wrap"
FILL_LAYERS = {
    "COMP_FILL": 22,
    "POLY2_FILL": 30,
    "METAL1_FILL": 34,
    "METAL2_FILL": 36,
    "METAL3_FILL": 42,
    "METAL4_FILL": 46,
    "METAL5_FILL": 81,
}


def block_top(layout):
    tops = [cell.name for cell in layout.top_cells()]
    if tops != ["cryo_char_block"]:
        raise ValueError(f"expected the block as the only top cell, found {tops}")
    return layout.cell("cryo_char_block")


def wrap(source: Path, dest: Path) -> None:
    """The block under a wrapper top cell whose boundary is padded by ``PAD_NM``."""
    import klayout.db as db

    layout = db.Layout()
    layout.read(str(source))
    top = block_top(layout)
    box = top.bbox()
    wrapper = layout.create_cell(WRAPPER)
    wrapper.insert(db.CellInstArray(top.cell_index(), db.Trans()))
    wrapper.shapes(layout.layer(*BOUNDARY)).insert(box.enlarged(PAD_NM, PAD_NM))
    write_gds(layout, dest)


def transplant(source: Path, dest: Path) -> dict:
    """Move the fill cells from the wrapper into the block; the counts per fill."""
    import klayout.db as db

    layout = db.Layout()
    layout.read(str(source))
    wrapper = layout.cell(WRAPPER)
    if wrapper is None or [cell.name for cell in layout.top_cells()] != [WRAPPER]:
        raise ValueError(f"{source} is not a filled wrapper")
    top = layout.cell("cryo_char_block")
    blocks = [i for i in wrapper.each_inst() if i.cell.name == "cryo_char_block"]
    if top is None or len(blocks) != 1 or blocks[0].trans != db.Trans():
        raise ValueError(f"{source} does not hold the block once, untransformed")
    outline = db.Region(db.Box(top.bbox()))
    counts = {}
    for instance in list(wrapper.each_inst()):
        cell = instance.cell
        if cell.name == "cryo_char_block":
            instance.delete()
            continue
        if cell.name not in FILL_LAYERS:
            raise ValueError(f"the wrapper holds a {cell.name}, which is no fill cell")
        drawn = db.Region(cell.begin_shapes_rec(layout.layer(FILL_LAYERS[cell.name], 4)))
        if (drawn - outline).area() != 0:
            raise ValueError(f"{cell.name} draws outside the block")
        top.insert(db.CellInstArray(cell.cell_index(), instance.trans))
        counts[cell.name] = sum(1 for _ in cell.begin_shapes_rec(layout.layer(FILL_LAYERS[cell.name], 4)).each())
        instance.delete()
    if sorted(counts) != sorted(FILL_LAYERS):
        raise ValueError(f"the wrapper holds the fill cells {sorted(counts)}")
    wrapper.delete()
    if [cell.name for cell in layout.top_cells()] != ["cryo_char_block"]:
        raise ValueError("the block is not the only top cell after the transplant")
    write_gds(layout, dest)
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="layout.block.fill", description=__doc__.split("\n\n")[0])
    parser.add_argument("action", choices=("wrap", "transplant"))
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args(argv)
    if args.action == "wrap":
        wrap(args.source, args.dest)
    else:
        counts = transplant(args.source, args.dest)
        print(f"{args.dest}: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
