"""Read a global-routing trial's guide coverage, congestion and wire length."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re


def measure(directory):
    definition = (directory / "input.def").read_bytes()
    source = definition.decode()
    width, height = map(int, re.search(r"DIEAREA \( 0 0 \) \( (\d+) (\d+) \) ;", source).groups())
    regular = source.split("\nNETS ", 1)[1].split("\nEND NETS", 1)[0]
    expected = set(re.findall(r"^- (\S+) ", regular, re.M))
    guide = (directory / "global.guide").read_text()
    covered = set(re.findall(r"^(\S+)\n\($", guide, re.M))
    if not expected or expected != covered:
        raise ValueError(f"Global guides and DEF differ for {sorted(expected ^ covered)}")
    log = (directory / "global.log").read_text()
    lengths = {layer: float(microns) for layer, microns in
               re.findall(r"^(Metal\d+)\s+([\d.]+)um\s+\d+%", log, re.M)}
    if not lengths:
        raise ValueError("Missing OpenROAD wire-length summary")
    report = directory / "congestion.rpt"
    hot = report.read_text() if report.exists() else ""
    entries = [tuple(map(int, match)) for match in re.findall(
        r"capacity:(\d+) usage:(\d+) congestion:(\d+)", hot)]
    congested = "Global routing finished with congestion" in log
    if congested != bool(entries):
        raise ValueError("Global congestion status and report disagree")
    final = re.search(r"^Total\s+(\d+)\s+(\d+)\s+[\d.]+%\s+(\d+) /\s*(\d+) /\s*(\d+)", log, re.M)
    if not final:
        raise ValueError("Missing final per-layer congestion summary. Use global_route -verbose")
    resource, demand, max_horizontal, max_vertical, overflow = map(int, final.groups())
    return {"input_def_sha256": sha256(definition).hexdigest(),
            "width_um": width / 2000, "height_um": height / 2000,
            "core_nets": len(expected), "nets_with_guides": len(covered),
            "global_wire_length_um": round(sum(lengths.values()), 3),
            "wire_length_um_by_layer": lengths, "congested": congested,
            "final_3d_congestion": {"resource": resource, "demand": demand, "total_overflow": overflow,
                                    "max_horizontal": max_horizontal, "max_vertical": max_vertical},
            "reported_congestion_markers": len(entries),
            "overflow_in_reported_markers": sum(overflow for _, _, overflow in entries),
            "worst_reported_edge_overflow": max((overflow for _, _, overflow in entries), default=0),
            "distinct_nets_in_markers": len(set(re.findall(r"net:(\S+)", hot)))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(measure(args.directory), indent=2))
