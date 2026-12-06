"""Run both routed GF180D timing cases and bind each result to its physical inputs."""

import json
import os
from pathlib import Path
import sys
import tempfile

MACRO = Path(__file__).resolve().parent / "readout"
sys.path.insert(0, str(MACRO.parents[1]))
from layout import klt  # noqa: E402
from layout.records import sha256_file  # noqa: E402


def input_hashes(request):
    config = json.loads(request.read_text())
    files = [request, request.parent / config["def"], request.parent / config["spef"]]
    return {path.name: sha256_file(path) for path in files}


def record(request):
    hashes = input_hashes(request)
    report = klt.run(
        ["sta", str(request), "--pdk", "gf180mcuD"],
        klt=os.environ.get("KLT", "klt"),
        codes=(0, 3),
    )
    if report.get("provenance", {}).get("klt_version") != "0.9.2" or not report.get(
        "corners"
    ):
        raise ValueError("Expected a completed KLT 0.9.2 STA run")
    if hashes != input_hashes(request):
        raise ValueError("Timing inputs changed during STA")
    report["timing_input_sha256"] = hashes
    with tempfile.NamedTemporaryFile(
        mode="w", dir=request.parent, delete=False
    ) as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    Path(output.name).replace(request.with_suffix(".report.json"))


if __name__ == "__main__":
    for filename in ("timing.json", "timing-stress.json"):
        record(MACRO / filename)
