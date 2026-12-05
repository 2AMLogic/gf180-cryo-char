"""Open one proven strap and require the geometry checker to identify that finger alone."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
for name in ("out", "template", "technology"):
    parser.add_argument(name, type=Path)
parser.add_argument("--routed", type=Path)
parser.add_argument("--populated-lefs", type=Path)
args = parser.parse_args()
out, template, technology = args.out, args.template, args.technology
pads = json.loads((out / "pads.json").read_text())
pad = min(pads)
finger = pads[pad]["fingers"][0]
(x, y), (a, b) = finger["pad_m2"], finger["ring"]
routed = (args.routed or out / "routed.def").read_text()
# The strap leaves the pad at (x, y). It ends on the landing or, on the populated
# carrier, on the far edge of the landing's Via2 pad. Either way it is one line.
strap = "      NEW Metal2 8000 + SHAPE STRIPE "
segments = [
    line for line in routed.splitlines(keepends=True)
    if line.startswith(f"{strap}( {x} {y} ) ( ") or line == f"{strap}( {a} {b} ) ( {x} {y} )\n"
]
if len(segments) != 1 or routed.count(segments[0]) != 1:
    sys.exit(f"Expected one Metal2 strap from {pad}/0 at {(x, y)}, found {len(segments)}")
(segment,) = segments
damaged = out / "open-finger.def"
damaged.write_text(routed.replace(segment, ""))
checker = Path(__file__).with_name("check_fingers.py")
with tempfile.TemporaryDirectory(dir=out) as directory:
    report = Path(directory) / "open-finger.json"
    command = [sys.executable, checker, damaged, template, technology, report]
    if args.populated_lefs:
        command.extend(["--populated-lefs", args.populated_lefs])
    run = subprocess.run(command, capture_output=True, text=True, check=False)
    if not report.is_file():
        sys.exit(run.stderr or "The checker did not produce a fault report")
    fault = json.loads(report.read_text())
    expected_cuts = sum(
        count for record in pads.values() for finger in record["fingers"] for _, count in finger["cuts"]
    )
    if run.returncode == 0 or fault["failed"] != [f"{pad}/0"] or fault["cut_count"] != expected_cuts:
        sys.exit(f"Unexpected result for an open strap at {pad}/0")
    report.replace(out / report.name)
print(f"Opening {pad}/0 removed exactly one of the 108 continuous pad straps.")
