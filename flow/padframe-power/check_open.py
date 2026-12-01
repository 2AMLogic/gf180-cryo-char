"""Open one proven strap and require the geometry checker to identify that finger alone."""

import json
from pathlib import Path
import subprocess
import sys

out, template, technology = map(Path, sys.argv[1:])
pads = json.loads((out / "pads.json").read_text())
pad = sorted(pads)[0]
finger = pads[pad]["fingers"][0]
(x, y), (a, b) = finger["pad_m2"], finger["ring"]
routed = (out / "routed.def").read_text()
segments = [
    f"      NEW Metal2 8000 + SHAPE STRIPE ( {start_x} {start_y} ) ( {end_x} {end_y} )\n"
    for start_x, start_y, end_x, end_y in ((x, y, a, b), (a, b, x, y))
]
(segment,) = (line for line in segments if line in routed)
assert routed.count(segment) == 1
damaged = out / "open-finger.def"
damaged.write_text(routed.replace(segment, ""))
report = out / "open-finger.json"
checker = Path(__file__).with_name("check_fingers.py")
run = subprocess.run(
    [sys.executable, checker, damaged, template, technology, report],
    capture_output=True,
    text=True,
)
if not report.is_file():
    sys.exit(run.stderr or "The checker did not produce a fault report")
fault = json.loads(report.read_text())
expected_cuts = sum(count for record in pads.values() for finger in record["fingers"] for _, count in finger["cuts"])
if run.returncode == 0 or fault["failed"] != [f"{pad}/0"] or fault["cut_count"] != expected_cuts:
    sys.exit(f"Unexpected result for an open strap at {pad}/0")
print(f"Opening {pad}/0 removed exactly one of the 108 continuous pad straps.")
