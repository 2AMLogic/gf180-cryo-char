# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14"]
# ///
"""Cross-check the routed candidate's complete pad/filler hierarchy against the configured stream."""

from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import klayout.db as db

ref, final, intended, report = map(Path, sys.argv[1:])


def read(p):
    layout = db.Layout()
    layout.read(str(p))
    assert layout.dbu == 0.001 and layout.top_cell().name == "chip_top"
    return layout


original, configured = map(read, (ref, final))
changes = {
    tuple(s["center_nm"]) for s in json.loads(intended.read_text())["substitutions"]
}
assert len(changes) == 7


def inventory(layout, substitute):
    instances = Counter()
    for inst in layout.top_cell().each_inst():
        cell = inst.cell
        if not cell.name.startswith("gf180mcu_fd_io__"):
            continue
        assert not inst.is_regular_array()
        master = cell.name
        if substitute and master.endswith("__bi_24t"):
            opening = db.Region(cell.begin_shapes_rec(layout.layer(37, 0))).bbox()
            center = inst.trans.trans(opening.center())
            if (center.x, center.y) in changes:
                master = "gf180mcu_fd_io__asig_5p0"
        tr = inst.trans
        instances[(master, tr.angle, tr.is_mirror(), tr.disp.x, tr.disp.y)] += 1
    return instances


expected = inventory(original, True)
actual = inventory(configured, False)
assert expected == actual, (expected - actual, actual - expected)
masters = sorted({key[0] for key in expected})
assert len(masters) == 11 and sum(expected.values()) == 1140
same = {
    name: db.LayoutDiff().compare(original.cell(name), configured.cell(name), 0, 0)
    for name in masters
}
report.write_text(
    json.dumps(
        {
            "master_geometries_equal": same,
            "placement_count": sum(actual.values()),
            "unique_masters": len(masters),
            "substituted_north_pads": len(changes),
            "placement_table_sha256": hashlib.sha256(
                json.dumps(sorted(expected.items())).encode()
            ).hexdigest(),
            "gds_sha256": {
                "reference": hashlib.sha256(ref.read_bytes()).hexdigest(),
                "configured": hashlib.sha256(final.read_bytes()).hexdigest(),
            },
        },
        indent=2,
    )
    + "\n"
)
print(
    "matching placements",
    sum(actual.values()),
    "geometry matches",
    sum(same.values()),
    "/",
    len(masters),
)
assert all(same.values()), same
