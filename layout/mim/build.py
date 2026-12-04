# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14"]
# ///
"""Place, route and fill the four MIM specimens from the characterization map."""

import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen

import klayout.db as db

HERE = Path(__file__).resolve().parent
CODES = (452, 453, 454, 455)
# Only perimeter specimens 454/455 carry the spec/structure-map.md standalone
# density carve-out; area specimens 452/453 must pass local fill.
UNFILLED_CODES = frozenset({454, 455})
FILL_URL = "https://raw.githubusercontent.com/2AMLogic/gf180-efuse-otp/5ff12fe481ca9c52c653896f298aea3241184c51/layout/fill_partitions.py"
# Exit status of fill_partitions.py when its fill cannot meet a density rule.
FILL_BELOW_TARGET = 5
FILL_SHA256 = "945cf0d3ebac6e2342eb029c3e293320e28dea642fa928d18b65f8c1916c8c17"
# The published area streams use this sequence of west-to-east box indices
# on both COMP dummy and Poly2 dummy. The fill generator takes these boxes
# from a KLayout Region whose iteration order can differ between builds.
AREA_FEOL_BOX_ORDER = (
    28, 14, 25, 24, 26, 7, 22, 20, 27, 23, 19, 18, 17, 15, 11,
    6, 13, 12, 10, 9, 16, 21, 5, 8, 4, 3, 2, 1, 0,
)
# Pitch of the repeated perimeter windows in µm. The window is 175 µm square, so
# 175 µm abuts neighbours with no gap; spec/mim-perimeter-placement.md derives
# it from the die-level density rule (layout/mim/die_density.py), and a wider
# pitch is available for the sweep through build.py --window-pitch.
WINDOW_PITCH_UM = 175


def dimensions(code):
    # Plate side, centre pitch, columns, rows and repeated windows in X/Y, in µm.
    if code in (452, 453):
        return 40, 44, 5, 1, 1, 1
    if code == 454:
        return 5, 12.4, 14, 14, 5, 4
    if code == 455:
        return 10, 20, 9, 9, 5, 4
    raise ValueError(f"Unknown MIM code {code}")


def options():
    opts = db.SaveLayoutOptions()
    opts.gds2_write_timestamps = False
    return opts


def assemble(code, units, output, window_pitch=WINDOW_PITCH_UM):
    side, pitch, columns, rows, across, down = dimensions(code)
    layout = db.Layout()
    layout.dbu = 0.001
    seed = db.Layout()
    seed.read(str(units / f"{side}.gds"))
    unit = layout.create_cell(f"cryo_mim_{side}")
    unit.copy_tree(seed.top_cell())
    # Take each lower plate down separately. A common continuous Metal4 plate
    # would exceed MIMTM.11 on the two perimeter specimens.
    tap_x = side / 2 + 1.25
    unit.shapes(layout.layer(46, 0)).insert(db.DBox(side / 2, -0.3, tap_x + 0.3, 0.3))
    unit.shapes(layout.layer(42, 0)).insert(
        db.DBox(tap_x - 0.3, -0.3, tap_x + 0.3, 0.3)
    )
    unit.shapes(layout.layer(40, 0)).insert(
        db.DBox(tap_x - 0.13, -0.13, tap_x + 0.13, 0.13)
    )
    top = layout.create_cell(f"mim_{code}")
    # Plate grids are anchored at (pitch*ix, pitch*iy) without an unmarked
    # window frame: a uniform 4.4 / 2.5 um translation absorbed by the outer bus
    # margins, leaving every inter-plate and inter-window spacing unchanged.
    # Density is a die-level rule (spec/mim-perimeter-placement.md), so the pitch
    # is not chosen to satisfy it on the standalone macro.
    xs = [window_pitch * window + pitch * i for window in range(across) for i in range(columns)]
    ys = [window_pitch * window + pitch * i for window in range(down) for i in range(rows)]
    for iy in range(down):
        for ix in range(across):
            top.insert(
                db.CellInstArray(
                    unit.cell_index(),
                    db.Trans(round(window_pitch * 1000) * ix, round(window_pitch * 1000) * iy),
                    db.Vector(round(pitch * 1000), 0),
                    db.Vector(0, round(pitch * 1000)),
                    columns,
                    rows,
                )
            )

    def wire(layer, x0, y0, x1, y1):
        path = db.DPath([db.DPoint(x0, y0), db.DPoint(x1, y1)], 0.8)
        top.shapes(layout.layer(layer, 0)).insert(path.polygon())

    left, right = xs[0] - side / 2 - 35, xs[-1] + side / 2 + 35
    for y in ys:
        wire(42, left, y, xs[-1] + tap_x, y)
        wire(81, xs[0], y, right, y)
    for layer, x, pin in ((42, left, "bot"), (81, right, "top")):
        lower = ys[0] - side / 2 - 45
        wire(layer, x, lower, x, ys[-1] + side / 2 + 45)
        top.shapes(layout.layer(layer, 10)).insert(
            db.DText(pin, db.DTrans(x, lower + 1))
        )
    layout.write(str(output), options())


def order_area_fill_boxes(layout, fill_cell):
    for layer in (22, 30):
        shapes = fill_cell.shapes(layout.layer(layer, 4))
        boxes = sorted((s.box, s.prop_id) for s in shapes.each(db.Shapes.SBoxes))
        if len(boxes) == len(AREA_FEOL_BOX_ORDER):
            boxes = [boxes[i] for i in AREA_FEOL_BOX_ORDER]
        shapes.clear(db.Shapes.SBoxes)
        for box, prop_id in boxes:
            shapes.insert(box, prop_id)


def apply_fill(code, raw, fill, output_dir, tmp):
    name = f"mim_{code}"
    filled = tmp / f"{name}.filled.gds"
    done = subprocess.run(
        [
            sys.executable,
            fill,
            "--input",
            raw,
            "--output",
            filled,
            "--top",
            name,
            "--report",
            tmp / f"{name}.fill.json",
        ]
    )
    if done.returncode == FILL_BELOW_TARGET and int(code) in UNFILLED_CODES:
        # The generator writes nothing when a perimeter macro alone cannot
        # reach the die-level density thresholds. Only codes 454/455 carry that
        # carve-out (spec/structure-map.md); area codes 452/453 must pass fill.
        print(f"{name}: standalone density target unmet; stream left unfilled")
        with tempfile.TemporaryDirectory(dir=output_dir) as staging:
            staged = Path(staging) / f"{name}.gds"
            shutil.move(raw, staged)
            staged.replace(output_dir / staged.name)
        return
    done.check_returncode()
    layout = db.Layout()
    layout.read(str(filled))
    fill_cell = layout.cell("density_fill")
    if fill_cell is None:
        raise ValueError(f"{name}: fill generator exited 0 without writing density_fill")
    fill_cell.name = f"{name}__density_fill"
    if int(code) in (452, 453):
        order_area_fill_boxes(layout, fill_cell)
    layout.write(str(output_dir / f"{name}.gds"), options())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--units", type=Path, help="existing output from glayout_units.py"
    )
    parser.add_argument(
        "--window-pitch", type=float, default=WINDOW_PITCH_UM,
        help="window pitch in µm (default: the selected pitch)",
    )
    parser.add_argument(
        "--fill-script", type=Path, help="offline copy of the pinned fill generator"
    )
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as scratch:
        tmp = Path(scratch)
        units = args.units or tmp / "units"
        if not args.units:
            subprocess.run(
                ["uv", "run", "--script", HERE / "glayout_units.py", units], check=True
            )
        if args.fill_script:
            fill = args.fill_script.resolve()
        else:
            fill = tmp / "fill_partitions.py"
            with urlopen(FILL_URL, timeout=30) as response:
                fill.write_bytes(response.read())
        if hashlib.sha256(fill.read_bytes()).hexdigest() != FILL_SHA256:
            raise ValueError("Fill generator digest differs")
        for code in CODES:
            name = f"mim_{code}"
            raw = tmp / f"{name}.gds"
            assemble(code, units, raw, args.window_pitch)
            apply_fill(code, raw, fill, args.output, tmp)


if __name__ == "__main__":
    main()
