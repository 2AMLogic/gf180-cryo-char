"""Check that the filled stream adds only the seven GF180D dummy-fill masks."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import klayout.db as db

FILL_LAYERS = {
    "COMP_FILL": 22,
    "POLY2_FILL": 30,
    "METAL1_FILL": 34,
    "METAL2_FILL": 36,
    "METAL3_FILL": 42,
    "METAL4_FILL": 46,
    "METAL5_FILL": 81,
}


def read(path):
    layout = db.Layout()
    layout.read(str(path))
    return layout


def check(before, after):
    source = before.top_cell()
    filled = after.top_cell()
    if (
        source.name != "chip_top"
        or filled.name != source.name
        or before.dbu != after.dbu
        or filled.bbox() != source.bbox()
    ):
        raise ValueError("Die name, scale or boundary changed during density fill")
    parents = [inst for inst in filled.each_inst() if inst.cell.name in FILL_LAYERS]
    if Counter(inst.cell.name for inst in parents) != Counter(FILL_LAYERS.keys()):
        raise ValueError("Expected exactly one each of the seven GF180D fill cells")
    counts = {}
    for ref in parents:
        name = ref.cell.name
        if ref.is_regular_array() or ref.cplx_trans != db.ICplxTrans():
            raise ValueError(f"{name} has an unexpected transform")
        allowed = after.layer(FILL_LAYERS[name], 4)
        for idx in after.layer_indices():
            shapes = ref.cell.begin_shapes_rec(idx)
            if idx != allowed and not shapes.at_end():
                raise ValueError(f"{name} introduced geometry on {after.get_info(idx)}")
        region = db.Region(ref.cell.begin_shapes_rec(allowed))
        if region.is_empty():
            raise ValueError(f"Empty fill layer in {name}")
        counts[name] = {
            "gds_layer": str(after.get_info(allowed)),
            "polygons": region.count(),
        }
        ref.delete()
    # LayoutDiff also compares globally declared layer tables. Make a truly
    # empty layer comparable when the other stream introduced a fill layer.
    for layer in after.layer_infos():
        before.layer(layer)
    for layer in before.layer_infos():
        after.layer(layer)
    if not db.LayoutDiff().compare(source, filled, 0, 0):
        raise ValueError("Mask, property or placement outside fill cells changed")
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("unfilled", "filled", "report"):
        parser.add_argument(name, type=Path)
    parser.add_argument(
        "--reference", type=Path, help="recorded fill that the readback must reproduce"
    )
    args = parser.parse_args()
    counts = check(read(args.unfilled), read(args.filled))
    hashes = {}
    for name, path in [("unfilled", args.unfilled), ("filled", args.filled)]:
        with path.open("rb") as data:
            hashes[name] = hashlib.file_digest(data, "sha256").hexdigest()
    report = {"sha256": hashes, "fill": counts}
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    if args.reference and json.loads(args.reference.read_text()) != report:
        raise ValueError(f"Fill readback differs from the recorded {args.reference}")


if __name__ == "__main__":
    main()
