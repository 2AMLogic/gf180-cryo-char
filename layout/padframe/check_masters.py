# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14"]
# ///
"""Cross-check the prechecked template's complete pad/filler hierarchy against the configured nine-analog-pad GDS."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from layout.records import sha256_file  # noqa: E402


PAD = "gf180mcu_fd_io__"
ANALOG = PAD + "asig_5p0"
BIDIR = PAD + "bi_24t"


def read_layout(path):
    import klayout.db as db

    layout = db.Layout()
    layout.read(str(path))
    top = layout.top_cell()
    if top is None or top.name != "chip_top" or layout.dbu != 0.001:
        raise ValueError("Expected chip_top at 1 nm per database unit")
    return layout


def inventory(layout, changes, substitute):
    import klayout.db as db

    opening = layout.find_layer(37, 0)
    if substitute and opening < 0:
        raise ValueError("Missing bond opening layer (37, 0)")
    instances = Counter()
    for inst in layout.top_cell().each_inst():
        cell = inst.cell
        if not cell.name.startswith(PAD):
            continue
        if inst.is_regular_array():
            raise ValueError(f"Unexpected regular array instance for {cell.name}")
        master = cell.name
        if substitute and master == BIDIR:
            box = db.Region(cell.begin_shapes_rec(opening)).bbox()
            center = inst.trans.trans(box.center())
            if (center.x, center.y) in changes:
                master = ANALOG
        tr = inst.trans
        instances[(master, tr.angle, tr.is_mirror(), tr.disp.x, tr.disp.y)] += 1
    return instances


def compare_masters(
    reference,
    configured,
    comparison,
    *,
    expected_substitutions=7,
    expected_masters=11,
    expected_placements=1140,
):
    import klayout.db as db

    original = read_layout(reference)
    candidate = read_layout(configured)
    changes = {
        tuple(s["center_nm"]) for s in json.loads(comparison.read_text())["substitutions"]
    }
    if len(changes) != expected_substitutions:
        raise ValueError(
            f"Expected {expected_substitutions} substitutions, found {len(changes)}"
        )
    expected = inventory(original, changes, True)
    actual = inventory(candidate, changes, False)
    if expected != actual:
        raise ValueError(
            f"I/O placement mismatch: missing={dict(expected - actual)} extra={dict(actual - expected)}"
        )
    masters = sorted({key[0] for key in expected})
    if len(masters) != expected_masters or sum(expected.values()) != expected_placements:
        raise ValueError(
            f"Expected {expected_masters} masters and {expected_placements} placements, "
            f"found {len(masters)} masters and {sum(expected.values())} placements"
        )
    same = {
        name: db.LayoutDiff().compare(original.cell(name), candidate.cell(name), 0, 0)
        for name in masters
    }
    mismatched = [name for name, equal in same.items() if not equal]
    if mismatched:
        raise ValueError(f"Master geometry mismatch: {', '.join(mismatched)}")
    return {
        "master_geometries_equal": same,
        "placement_count": sum(actual.values()),
        "unique_masters": len(masters),
        "substituted_north_pads": len(changes),
        "placement_table_sha256": hashlib.sha256(
            json.dumps(sorted(expected.items())).encode()
        ).hexdigest(),
        "gds_sha256": {
            "reference": sha256_file(reference),
            "configured": sha256_file(configured),
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("configured", type=Path)
    parser.add_argument("comparison", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args(argv)
    result = compare_masters(args.reference, args.configured, args.comparison)
    args.report.write_text(json.dumps(result, indent=2) + "\n")
    print(
        "matching placements",
        result["placement_count"],
        "geometry matches",
        sum(result["master_geometries_equal"].values()),
        "/",
        result["unique_masters"],
    )


if __name__ == "__main__":
    main()
