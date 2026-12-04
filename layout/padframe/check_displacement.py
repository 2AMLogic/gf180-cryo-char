# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14"]
# ///
"""Open one pad-placement fault in a copy of the configured GDS and verify its detection."""

import argparse
import json
from pathlib import Path
import sys
import tempfile

import klayout.db as db
from check import ANALOG, compare, inventory

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from layout.records import sha256_file  # noqa: E402


def run(reference, candidate):
    before = inventory(reference)
    measurements = compare(before, inventory(candidate))
    target = measurements["substitutions"][0]["center_nm"]
    layout = db.Layout()
    layout.read(str(candidate))
    matches = []
    for inst in layout.top_cell().each_inst():
        if inst.cell.name == ANALOG:
            mask = db.Region(inst.cell.begin_shapes_rec(layout.layer(37, 0)))
            center = mask.bbox().transformed(inst.trans).center()
            if [center.x, center.y] == target:
                matches.append(inst)
    (pad,) = matches
    pad.trans = db.Trans(1, 0) * pad.trans
    with tempfile.TemporaryDirectory() as directory:
        changed = Path(directory) / "displaced.gds"
        layout.write(str(changed))
        try:
            compare(before, inventory(changed))
        except ValueError as error:
            if "bond centers" not in str(error):
                raise
            return {
                "candidate_sha256": sha256_file(candidate),
                "original_center_nm": target,
                "displaced_center_nm": [target[0] + 1, target[1]],
                "diagnostic": str(error),
            }
    raise ValueError("The checker accepted the displaced bond opening")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.reference, args.candidate), indent=2))
