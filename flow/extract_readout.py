"""Extract the routed GF180D macro's parasitics and bind the SPEF to its layout."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

MACRO = Path(__file__).resolve().parent / "readout"
ROOT = MACRO.parents[1]
sys.path.insert(0, str(ROOT))
from layout.records import sha256_file  # noqa: E402

TOP = "cryo_char_ctrl"
EXTRACTOR = "ab8e93cca745e3bda20a826fd41864eecd5bd9dd"


def slim(report, spef, def_file):
    """The extraction record: the full report's identity and counts, with
    the SPEF and DEF it was derived from bound by hash. The report itself
    lists every device and net and is not published."""
    provenance = report["provenance"]
    if provenance["klt_git_commit"] != EXTRACTOR:
        raise ValueError("Use the recorded extractor revision")
    return {
        "top": report["top"],
        "status": report["status"],
        "provenance": provenance,
        "device_count": report["device_count"],
        "net_count": report["net_count"],
        "pin_count": report["pin_count"],
        "spef": {"path": spef.relative_to(ROOT).as_posix(), "sha256": sha256_file(spef)},
        "distributed_rc": report["parasitics"]["distributed_rc"],
        "rc_model_revision": report["parasitics"]["model_revision"],
        "def_sha256": sha256_file(def_file),
    }


def record():
    klt = os.environ.get("KLT", "klt")
    macro = f"flow/readout/{TOP}"
    spef, def_file = MACRO / f"{TOP}.spef", MACRO / f"{TOP}.def"
    result = subprocess.run(
        [
            klt, "extract", f"{macro}.gds",
            "--pdk", "gf180mcuD", "--deck", "gf180mcu", "--top", TOP,
            "--deck-option", "metal_top=11K", "--parasitics",
            "--def-net-names", "--def-net-connections", f"{macro}.def",
            "--def-pins", f"{macro}.def", "--spef", f"{macro}.spef",
            "--no-netlist", "--format", "json",
        ],
        cwd=ROOT, capture_output=True, text=True,
    )
    if result.returncode not in (0, 3):
        raise RuntimeError(result.stderr or result.stdout[-1800:])
    report = json.loads(result.stdout)
    if report.get("status") != "extracted":
        raise ValueError(f"Extraction did not complete: {report.get('status')}")
    with tempfile.NamedTemporaryFile(mode="w", dir=MACRO, delete=False) as output:
        json.dump(slim(report, spef, def_file), output, indent=2, allow_nan=False)
        output.write("\n")
    Path(output.name).replace(MACRO / "extraction.json")


if __name__ == "__main__":
    record()
