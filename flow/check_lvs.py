"""Replay the GF180D macro LVS, optionally recording it or exercising physical faults."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import klayout.db as db

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from flow import reproduce  # noqa: E402
from layout.records import sha256_file  # noqa: E402

MACRO = Path(__file__).resolve().parent / "readout"
REQUEST = MACRO / "lvs.json"
REPORT = MACRO / "lvs.report.json"


def inputs():
    config = json.loads(REQUEST.read_text())
    names = [
        config["layout"]["file"],
        config["layout"]["def_pins"],
        config["reference"]["netlist"],
        REQUEST.name,
    ]
    return {
        name: sha256_file(MACRO / name) for name in names
    }


def compare(request):
    result = subprocess.run(
        [os.environ.get("KLT", "klt"), "lvs", str(request), "--format", "json"],
        capture_output=True,
        text=True,
    )
    if result.returncode not in (0, 3):
        raise RuntimeError(result.stderr or result.stdout)
    report = json.loads(result.stdout)
    if report.get("provenance", {}).get("klt_version") != "0.9.2":
        raise ValueError("Expected a KLT 0.9.2 LVS report")
    return report


def verify(report):
    power = report["power_connectivity"]
    if (
        report["status"] != "match"
        or report["error_count"]
        or power["status"] != "match"
        or power["finding_count"]
    ):
        raise ValueError("The routed controller failed signal or supply LVS")
    if report["lvs_input_sha256"] != inputs():
        raise ValueError(
            "LVS inputs differ from the recorded GDS, DEF, as-built netlist or request"
        )
    if (
        set(power["power_pins"]) != {"VDD", "VSS"}
        or set(power["unchecked_expected_pins"]) != {"VNW", "VPW"}
        or power["instance_count"]
        != json.loads((MACRO / "route.json").read_text())["placed_components"]
    ):
        raise ValueError("Supply coverage differs from the recorded VDD/VSS check")
    anchored = [
        m
        for m in report.get("mismatches") or []
        if m["category"] == "topology.top_level_pins_anchored"
    ]
    pins = reproduce.port_count()
    if len(anchored) != 1 or anchored[0]["details"]["pin_count"] != pins:
        raise ValueError(f"LVS did not anchor the {pins} named top-level pins")


def fault_controls(directory):
    request = json.loads(REQUEST.read_text())
    for obj, key in (
        (request["layout"], "file"),
        (request["layout"], "def_pins"),
        (request["reference"], "netlist"),
    ):
        obj[key] = str(MACRO / obj[key])

    def reject(name, category, signal, power):
        path = directory / f"{name}.json"
        path.write_text(json.dumps(request))
        report = compare(path)
        findings = set(report["category_error_counts"])
        findings.update(f["category"] for f in report["power_connectivity"]["findings"])
        if (report["status"], report["power_connectivity"]["status"]) != (
            signal,
            power,
        ) or category not in findings:
            raise ValueError(f"{name} failed to produce {category}: {findings}")
        print(f"{name}: signal {signal}, supply {power}, detected {category}")

    layout = db.Layout()
    original = request["layout"]["file"]
    layout.read(original)
    top = layout.top_cell()
    pins = {}
    for s in top.shapes(layout.find_layer(36, 10)).each():
        if s.is_text():
            pins.setdefault(s.text.string, s.text.trans.disp)
    # The two closest Metal2 pin labels that share a row: the pin order is
    # the router's, so the pair is read from the stream, not named.
    rows = {}
    for name, point in pins.items():
        rows.setdefault(point.y, []).append((point.x, name))
    pairs = [
        (row[i + 1][0] - row[i][0], row[i], row[i + 1])
        for row in (sorted(r) for r in rows.values())
        if len(row) > 1
        for i in range(len(row) - 1)
    ]
    _, (ax, a), (bx, b) = min(pairs, key=lambda pair: pair[0])
    left, right = (pins[a], pins[b]) if ax <= bx else (pins[b], pins[a])
    top.shapes(layout.find_layer(36, 0)).insert(
        db.Box(left.x, left.y - 40, right.x, right.y + 40)
    )
    bridged = directory / "bridged.gds"
    layout.write(str(bridged))
    request["layout"]["file"] = str(bridged)
    print(f"bridging the Metal2 ports at {left.to_s()} and {right.to_s()}")
    reject("short-two-ring-ports", "net.merged", "mismatch", "match")
    request["layout"]["file"] = original

    # Clock the bit-zero register of divider 7 from a neighbouring leaf.
    netlist = Path(request["reference"]["netlist"])
    source = netlist.read_text()
    clock = re.compile(r"\.CLK\((clknet_\d+_\d+__leaf_ro_clk\[7\])\)")
    match = next(
        m
        for m in re.finditer(
            r"gf180mcu_fd_sc_mcu7t5v0__\w+\s+\\?\S+\s*\((.*?)\);", source, re.S
        )
        if r".Q(\ring[7].count [0])" in m.group(1) and clock.search(m.group(1))
    )
    leaf = clock.search(match.group(1)).group(1)
    neighbor = leaf[:-2] + "6]"
    changed = directory / "wrong-bank.v"
    changed.write_text(
        source[: match.start(1)]
        + match.group(1).replace(f".CLK({leaf})", f".CLK({neighbor})")
        + source[match.end(1) :]
    )
    print(f"clocking divider 7 bit zero from {neighbor} instead of {leaf}")
    request["reference"]["netlist"] = str(changed)
    reject("wrong-divider-clock", "topology", "mismatch", "match")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--record", action="store_true", help="update the published LVS report"
    )
    p.add_argument(
        "--negative-controls",
        action="store_true",
        help="short two physical ports and miswire a reference clock in temporary files",
    )
    args = p.parse_args()
    before = inputs()
    report = compare(REQUEST)
    report["lvs_input_sha256"] = before
    verify(report)
    if args.negative_controls:
        with tempfile.TemporaryDirectory() as directory:
            fault_controls(Path(directory))
    if args.record:
        with tempfile.NamedTemporaryFile(mode="w", dir=MACRO, delete=False) as out:
            json.dump(report, out, indent=2, allow_nan=False)
            out.write("\n")
        Path(out.name).replace(REPORT)
    print("GF180D readout signal and supply connectivity match.")


if __name__ == "__main__":
    main()
