# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14"]
# ///
"""Check the proposed seven pad substitutions against the prechecked 1×1 GDS."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from layout.records import sha256_file  # noqa: E402


PAD = "gf180mcu_fd_io__"
ANALOG = PAD + "asig_5p0"
BIDIR = PAD + "bi_24t"


def inventory(path):
    import klayout.db as db

    layout = db.Layout()
    layout.read(str(path))
    top = layout.top_cell()
    if top is None or top.name != "chip_top" or layout.dbu != 0.001:
        raise ValueError("Expected chip_top at 1 nm per database unit")
    opening = layout.find_layer(37, 0)
    pads = {}
    for inst in top.each_inst():
        master = inst.cell
        if not master.name.startswith(PAD):
            continue
        mask = db.Region(master.begin_shapes_rec(opening)).merged()
        if mask.is_empty():
            continue
        if mask.count() != 1 or mask.area() != mask.bbox().area() or inst.na > 1 or inst.nb > 1:
            raise ValueError(f"Expected one rectangular bond opening in {master.name}")
        box = mask.bbox().transformed(inst.trans)
        center = box.center()
        key = center.x, center.y
        if key in pads:
            raise ValueError(f"Duplicate pad at {key}")
        pads[key] = (master.name, box.to_s(), inst.trans.to_s())
    if len(pads) != 74:
        raise ValueError(f"Expected 74 bond openings, found {len(pads)}")
    return top.bbox().to_s(), pads


def compare(reference, candidate):
    base_box, base = reference
    new_box, new = candidate
    if base_box != new_box or base.keys() != new.keys():
        raise ValueError("Die outline or bond centers changed")
    north_y = max(y for _, y in base)
    north = sorted(p for p in base if p[1] == north_y)
    # Pinned slot_1x1.yaml orders the north side from west to east. Its first
    # two pads are analog[1:0]. An I/O ground pad separates bidir[34] and [33].
    if [base[p][0] for p in north[:10]] != [ANALOG] * 2 + [BIDIR] * 6 + [PAD + "dvss", BIDIR]:
        raise ValueError("Reference north edge differs from the pinned slot")
    changed = dict(zip((north[i] for i in (2, 3, 4, 5, 6, 7, 9)), range(2, 9)))
    for point, (kind, box, transform) in base.items():
        expected = ANALOG if point in changed else kind
        if new[point] != (expected, box, transform):
            raise ValueError(f"Wrong pad type, opening or orientation at {point}")
    return {"bond_openings": len(new), "pad_counts": dict(sorted(Counter(v[0] for v in new.values()).items())),
            "substitutions": [{"planned_analog_index": index, "center_nm": list(point)}
                              for point, index in sorted(changed.items())]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("reference", type=Path)
    p.add_argument("candidate", type=Path)
    args = p.parse_args()
    report = compare(inventory(args.reference), inventory(args.candidate))
    report["gds_sha256"] = {key: sha256_file(path) for key, path in vars(args).items()}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
