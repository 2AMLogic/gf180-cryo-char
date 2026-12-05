"""Generate the isolated 12T read-ring island from the committed master and the pinned fill driver.

Unchanged from `design/ro-isolation/return-trial/build.py` at 78f7e63 except for the
repository root depth.

    python island_12t.py <fill_partitions.py> <ro_12t_island.gds>
"""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

import klayout.db as db

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))
from layout.gds import save_options as options

FILL_SHA256 = "945cf0d3ebac6e2342eb029c3e293320e28dea642fa928d18b65f8c1916c8c17"


def run(fill, dest):
    if hashlib.sha256(fill.read_bytes()).hexdigest() != FILL_SHA256:
        raise ValueError("Unexpected GF180 partition fill generator")
    layout = db.Layout()
    layout.read(str(ROOT / "design/ro-isolation/ro_12t_read.gds"))
    cell = layout.top_cell()
    if layout.dbu != 0.001 or cell.name != "ro_12t_read":
        raise ValueError("Expected the 1 nm 12T oscillator master")
    original = cell.bbox()

    def region(number):
        return db.Region(cell.begin_shapes_rec(layout.layer(number, 0))).merged()

    def draw(number, shapes):
        cell.shapes(layout.layer(number, 0)).insert(shapes)

    active, nwell, nplus, pplus = (region(n) for n in (22, 21, 32, 31))
    pwell = active.bbox().enlarged(600)
    pwell.right += 500
    deep = pwell.enlarged(2500)
    inner = deep.enlarged(2500)
    outer = inner.enlarged(650)
    guard = db.Region(outer) - db.Region(inner)
    implant = db.Region(outer.enlarged(200)) - db.Region(inner.enlarged(-200))
    if not (guard & region(34).sized(230)).is_empty():
        raise ValueError("Substrate guard approaches existing Metal1")
    draw(204, db.Region(pwell) - nwell)
    draw(12, db.Region(deep))
    draw(22, guard)
    draw(34, guard)

    # Some standard-cell Nwell pickups approach PPLUS by 0.12 µm. In a
    # deep Nwell, PP.3a requires 0.16 µm. Trim the facing pickup edge only.
    trimmed = db.Region()
    for tap in (active & nplus & nwell).each():
        pickup = db.Region(tap)
        intrusion = pickup & pplus.sized(160)
        if intrusion.is_empty():
            continue
        box, cut = tap.bbox(), intrusion.bbox()
        if cut.height() > 45 or (cut.top != box.top and cut.bottom != box.bottom):
            raise ValueError(f"Unrecognized Nwell pickup at {box}")
        if cut.top == box.top:
            box.top = cut.bottom
        else:
            box.bottom = cut.top
        trimmed += pickup - db.Region(box)
    revised_active = region(22) - trimmed
    layout.clear_layer(layout.layer(22, 0))
    draw(22, revised_active)
    draw(31, implant)

    for horizontal, offset in ((True, outer.bottom + 325), (True, outer.top - 325),
                               (False, outer.left + 325), (False, outer.right - 325)):
        start, end = (outer.left, outer.right) if horizontal else (outer.bottom, outer.top)
        for along in range(start + 1100, end - 1000, 1000):
            x, y = (along, offset) if horizontal else (offset, along)
            draw(33, db.Box(x - 110, y - 110, x + 110, y + 110))
    label = db.Text("vsub", db.Trans(outer.left + 325, outer.bottom + 1100))
    cell.shapes(layout.layer(34, 10)).insert(label)
    layout.delete_cell(layout.cell("ro_12t_read__density_fill").cell_index())

    # Give the fill driver the reserved macro extent. Drop this temporary
    # marker before writing the mask.
    cell.shapes(layout.layer(999, 0)).insert(original + outer.enlarged(200))
    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        layout.write(str(tmp / "unfilled.gds"), options())
        subprocess.run([sys.executable, str(fill), "--input", str(tmp / "unfilled.gds"),
                        "--output", str(tmp / "filled.gds"), "--top", cell.name,
                        "--report", str(tmp / "fill.json")], check=True)
        saved = db.Layout()
        saved.read(str(tmp / "filled.gds"))
    saved.clear_layer(saved.layer(999, 0))
    saved.write(str(dest), options())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fill_generator", type=Path)
    parser.add_argument("output_gds", type=Path)
    args = parser.parse_args()
    run(args.fill_generator, args.output_gds)
