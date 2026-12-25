"""Replay the routed controller's SDF export, functional suite and fault controls."""

import argparse
import json
import re
import shutil
import tempfile
from collections import Counter
from pathlib import Path

from layout import klt
from layout.records import sha256_file

ROOT = Path(__file__).resolve().parents[1]
MACRO = ROOT / "flow/readout"
OUT = MACRO / "post-layout"
TOP = "cryo_char_ctrl"
NETLIST = MACRO / f"{TOP}.asbuilt.v"
KLT_VERSION = "0.10.9"
CORNERS = {"ff_n40C_3v60": "min", "ss_125C_3v00": "max"}
TESTS = {"selector": "check_switch_controls", "ring": "tb_ring_readout"}
SELECTOR_INPUTS = ("verification/selector_cocotb.py", "spec/structure-map.md")


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def sdf_file(corner):
    return OUT / f"{TOP}.{corner}.sdf"


def check_annotation(report, corner, path):
    digest = sha256_file(path)
    sdf = report["environment"]["sdf"]
    if not (
        sdf
        and sdf["annotated"] is True
        and sdf["corner"] == CORNERS[corner]
        and sdf["entries"] == "all"
        and sdf["time_unit"] == sdf["timescale"] == "1ns"
        and sdf["file"]["path"] == str(sdf_file(corner).relative_to(ROOT))
        and sdf["file"]["sha256"] == "sha256:" + digest
        and report["provenance"]["sdf_sha256"] == digest
    ):
        raise ValueError(f"Missing, stale or unapplied SDF at {corner}")


def check_run(report, bench, corner):
    env = report["environment"]
    if not (
        report["provenance"]["klt_version"] == KLT_VERSION
        and report["hdl_toplevel"] == TOP
        and report["status"] == "pass"
        and [(t["name"], t["status"]) for t in report["tests"]]
        == [(TESTS[bench], "passed")]
        and env["engine_version"] == "13.0"
    ):
        raise ValueError(f"Expected passing {bench} at {corner}")
    sources = {s["path"]: s["sha256"] for s in env["sources"]}
    if sources.get(str(NETLIST.relative_to(ROOT))) != sha256_file(NETLIST):
        raise ValueError("Stale as-built netlist")
    # klt's sources cover the HDL only. Bind the Python oracle and its map too.
    if bench == "selector":
        if report["selector_sha256"] != selector_hashes():
            raise ValueError("Stale selector bench or structure map")
    else:
        bench_file = "verification/tb_ring_readout.v"
        if sources.get(bench_file) != sha256_file(ROOT / bench_file):
            raise ValueError("Stale ring bench")
    if corner != "zero":
        check_annotation(report, corner, sdf_file(corner))
    elif env["sdf"] is not None:
        raise ValueError("Expected a zero-delay control")


def selector_hashes():
    return {p: sha256_file(ROOT / p) for p in SELECTOR_INPUTS}


def without_date(path):
    # OpenSTA stamps the export time even on identical inputs.
    return re.sub(rb'^ \(DATE "[^"]+"\)$', b"", path.read_bytes(), flags=re.MULTILINE)


def export_sdf(record):
    report = klt.run(["sta", str(OUT / "sta.json"), "--pdk", "gf180mcuD"], cwd=ROOT)
    if (
        report["provenance"]["klt_version"] != KLT_VERSION
        or report["status"] != "ok"
        or [c["corner"] for c in report["corners"]] != list(CORNERS)
    ):
        raise ValueError("Expected both routed corners from klt " + KLT_VERSION)
    for c in report["corners"]:
        path = ROOT / c["sdf"]["path"]
        digest = "sha256:" + sha256_file(path)
        if (
            not c["spef_annotation"]["annotation_complete"]
            or c["sdf"]["content_hash"] != digest
        ):
            raise ValueError(f"Incomplete SDF export at {c['corner']}")
        dest = sdf_file(c["corner"])
        if record:
            shutil.copyfile(path, dest)
        elif without_date(path) != without_date(dest):
            raise ValueError(f"Replayed delays differ from {dest.name}")
    if record:
        write(OUT / "sta.report.json", report)


def instances(text):
    # OpenSTA escapes / and [] inside flat instance names.
    for block in text.replace("\\", "").split("(INSTANCE")[1:]:
        yield block.split(")", 1)[0].strip(), block


def arc_list(text, kind):
    """Instance-qualified endpoints in this flat OpenSTA write_sdf format."""
    arcs = Counter()
    for instance, block in instances(text):
        for src, dst in re.findall(r"\(" + kind + r" (\S+) (\S+)", block):
            arcs[f"{instance} {src} {dst}".strip()] += 1
    return arcs


def instances_without_iopath(retained):
    # Include the constant ties, which have no CELL entry in the export.
    cells = {
        m.lstrip("\\")
        for m in re.findall(r"^ gf\w+ (\S+) +\(", NETLIST.read_text(), re.MULTILINE)
    }
    annotated = {arc.split()[0] for arc in retained}
    if not annotated or not annotated <= cells:
        raise ValueError("SDF instances do not match the as-built netlist")
    return sorted(cells - annotated)


def omissions(path, build):
    """Compare the export with both inputs to klt's two $sdf_annotate calls."""
    raw = path.read_text()
    applied = (build / "klt_sdf_safe.sdf").read_text() + (
        build / "klt_sdf_deferred_bus_ports.sdf"
    ).read_text()
    retained = arc_list(applied, "IOPATH")
    return {
        "instances_without_iopath": instances_without_iopath(retained),
        "dropped_iopath_counts": dict(
            sorted((arc_list(raw, "IOPATH") - retained).items())
        ),
        "dropped_interconnect": sorted(
            (
                arc_list(raw, "INTERCONNECT") - arc_list(applied, "INTERCONNECT")
            ).elements()
        ),
        "unsupported_timingcheck": sorted(
            name for name, block in instances(raw) if "(TIMINGCHECK" in block
        ),
    }


def simulate(request, build, codes=(0,)):
    return klt.run(
        [
            "functional-verification",
            str(request),
            "--base-dir",
            str(OUT),
            "-o",
            str(build),
        ],
        codes=codes,
        cwd=ROOT,
    )


def fault_control(bench, corner, build):
    # Change just one flop D input, keeping the hierarchy and SDF targets intact.
    if bench == "selector":
        old, new = r".D(\select_path/_000_ [0])", r".D(\select_path/_000_ [1])"
        marker = "address=1 RO_EN=True, got (0, 0, 2, 0"
    else:
        old, new = "_256_ (.D(_072_[9])", "_256_ (.D(_072_[8])"
        marker = "channel=7 pulse=258 expected RO_OUT=0, saw 1"
    source = NETLIST.read_text()
    if source.count(old) != 1:
        raise ValueError(f"Expected a unique {bench} fault site")
    faulty = build / "fault.v"
    faulty.write_text(source.replace(old, new))
    request = read(OUT / f"{bench}.{corner}.json")
    index = request["sources"].index("../" + NETLIST.name)
    request["sources"][index] = str(faulty)
    write(build / "fault.json", request)
    report = simulate(build / "fault.json", build, codes=(3,))
    check_annotation(report, corner, sdf_file(corner))
    digest = sha256_file(faulty)
    if (
        report["status"] != "fail"
        or report["failed_count"] != 1
        or digest not in {s["sha256"] for s in report["environment"]["sources"]}
        or marker not in (build / "test_icarus.log").read_text()
    ):
        raise ValueError(f"Expected {bench} fault to fail at {marker}")
    return {
        "replace": old,
        "with": new,
        "netlist_sha256": digest,
        "corner": corner,
        "sdf_sha256": report["provenance"]["sdf_sha256"],
        "annotated": report["environment"]["sdf"]["annotated"],
        "status": report["status"],
        "failure": report["tests"][0]["error_message"]
        if bench == "selector"
        else marker,
    }


def replay(record):
    export_sdf(record)
    dropped = None
    controls = {}
    for bench in TESTS:
        for corner in ("zero", *CORNERS):
            name = f"{bench}.{corner}"
            with tempfile.TemporaryDirectory() as tmp:
                build = Path(tmp)
                report = simulate(OUT / f"{name}.json", build)
                if bench == "selector":
                    report["selector_sha256"] = selector_hashes()
                check_run(report, bench, corner)
                if corner != "zero":
                    current = omissions(sdf_file(corner), build)
                    if dropped is not None and current != dropped:
                        raise ValueError(f"Different annotation coverage in {name}")
                    dropped = current
                if record:
                    write(OUT / f"{name}.report.json", report)
                print(name, "passed")
        with tempfile.TemporaryDirectory() as tmp:
            controls[bench] = fault_control(bench, "ss_125C_3v00", Path(tmp))
            print(bench, "fault detected")
    for name, data in (("omissions", dropped), ("faults", controls)):
        path = OUT / f"{name}.json"
        if record:
            write(path, data)
        elif read(path) != data:
            raise ValueError(f"Replayed {name} differ from the committed evidence")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--record", action="store_true", help="replace published evidence"
    )
    replay(parser.parse_args().record)
