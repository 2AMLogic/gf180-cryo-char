#!/usr/bin/env python3
"""Standalone pin, toolchain and summary-record helper for layout/jobs/ (issue #4).

Invoked via ``python3 layout/jobs/summary.py <subcommand> ...`` inside a Spot
``repo-script`` shard using only the Python stdlib and files under ``layout/``.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import importlib.metadata
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

LAYOUT_DIR = Path(__file__).resolve().parents[1]
BATCH_IMAGE_JSON = Path("/etc/eda-batch-image.json")
TOOL_PROBES = (
    ("nix", ["nix", "--version"]),
    ("python", ["python3", "--version"]),
    ("klayout", ["klayout", "-v"]),
    ("magic", ["magic", "--version"]),
    ("yosys", ["yosys", "-V"]),
    ("openroad", ["openroad", "-version"]),
)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_interrupted_report(path: Path):
    """A budgeted SIGKILL can leave a complete report, a prefix, or no file."""
    try:
        return load_json(path)
    except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def _check_status(path: Path):
    """The status klt lvs --check printed, or None if it emitted no JSON."""
    try:
        return (load_json(path) or {}).get("status")
    except (OSError, ValueError):
        return None


# A control or replay not run because the compare produced no report.
SKIPPED_RC = -2


def first_json(*paths: Path):
    for path in paths:
        if path.is_file():
            return load_json(path)
    return None


def digest(path: Path) -> str:
    sha = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            sha.update(chunk)
    return sha.hexdigest()


def gds_descriptor(path: Path) -> dict:
    return {"name": path.name, "sha256": digest(path), "bytes": path.stat().st_size}


def wall_seconds(out: Path) -> dict[str, int]:
    phases = {
        name.strip(): int(stamp)
        for line in (out / "phases.txt").read_text(encoding="utf-8").splitlines()
        for _, stamp, name in [line.split(" ", 2)]
    }
    ordered = sorted(phases.items(), key=lambda item: item[1])
    wall = {
        ordered[i][0]: ordered[i + 1][1] - ordered[i][1]
        for i in range(len(ordered) - 1)
    }
    if ordered:
        wall[ordered[-1][0]] = int(time.time()) - ordered[-1][1]
    return wall


def batch_image():
    try:
        return load_json(BATCH_IMAGE_JSON)
    except (OSError, ValueError):
        return None


def observed_open_pdks(upstream: str, pdk_name: str) -> list[str]:
    sources = LAYOUT_DIR / "vendor" / upstream / "gf180mcu" / pdk_name / "SOURCES"
    return [
        line
        for line in sources.read_text(encoding="utf-8").splitlines()
        if line.startswith("open_pdks")
    ]


def write_summary(out: Path, filename: str, fields: dict, message: str) -> None:
    record = {
        **fields,
        "tools": load_json(out / "tools.json"),
        "wall_seconds": wall_seconds(out),
        "host": socket.gethostname(),
        "image": batch_image(),
    }
    (out / filename).write_text(
        json.dumps(record, indent=2, sort_keys=True), encoding="utf-8"
    )
    print(dt.datetime.now(dt.UTC).isoformat(), message)


def cmd_pin(dotted_key: str) -> None:
    node = load_json(LAYOUT_DIR / "toolchain.json")
    for key in dotted_key.split("."):
        node = node[key]
    print(node)


def cmd_verify_klt() -> None:
    expected = load_json(LAYOUT_DIR / "toolchain.json")["klt_last_verified_commit"]
    build = json.load(sys.stdin)
    commit = build.get("git_commit")
    if commit != expected:
        raise SystemExit(f"FATAL: installed klt {commit} differs from layout pin {expected}")
    if build.get("dirty") is not False:
        raise SystemExit(f"FATAL: installed klt {commit} must report dirty=false")
    print(commit)


def cmd_tools() -> None:
    def probe(command: list[str]) -> str:
        try:
            out = subprocess.run(
                command, capture_output=True, text=True, timeout=300, check=False
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return f"unavailable: {exc}"
        lines = (out.stdout or out.stderr).strip().splitlines()
        return lines[0] if lines else f"no output (exit {out.returncode})"

    tools: dict = {name: probe(cmd) for name, cmd in TOOL_PROBES}
    try:
        tools["librelane"] = importlib.metadata.version("librelane")
    except importlib.metadata.PackageNotFoundError:
        tools["librelane"] = "unavailable: no librelane distribution in this python"
    tools["paths"] = {name: shutil.which(name) for name, _ in TOOL_PROBES[2:]}
    print(json.dumps(tools, indent=2, sort_keys=True))


def cmd_build(argv: list[str]) -> None:
    out_arg, gds_arg, run_dir, target, probe_arg, *make_vars = argv
    out = Path(out_arg)
    is_probe = probe_arg == "1"
    pinned = load_json(LAYOUT_DIR / "toolchain.json")
    pdk_name = pinned["wafer_space"]["pdk"]["name"]
    write_summary(
        out,
        "build.json",
        {
            "pass": not is_probe,
            "probe": is_probe,
            "template_commit": pinned["wafer_space"]["template"]["commit"],
            **({"north_analog_patch_sha256": os.environ["CRYO_PAD_PLAN_SHA256"]}
               if os.environ.get("CRYO_PAD_PLAN_SHA256") else {}),
            "target": target,
            "make": dict(argument.split("=", 1) for argument in make_vars),
            "run_tag": os.path.basename(run_dir.rstrip("/")),
            "gds": gds_descriptor(out / "chip_top.gds"),
            "pdk": {
                "name": pdk_name,
                "open_pdks_commit_observed": observed_open_pdks("template", pdk_name),
                "source_gds_sha256": digest(Path(gds_arg)),
            },
            "metrics": first_json(out / "metrics.json"),
        },
        "build.json written",
    )


def cmd_precheck(argv: list[str]) -> None:
    out_arg, gds_arg, rc_arg, die_id, threads, workers, cob, run_dir = argv
    out, rc = Path(out_arg), int(rc_arg)
    pinned = load_json(LAYOUT_DIR / "toolchain.json")
    pdk_name = pinned["wafer_space"]["pdk"]["name"]
    metrics_candidates = (
        (Path(run_dir) / "final/metrics.json", Path(run_dir) / "metrics.json")
        if run_dir
        else ()
    )
    write_summary(
        out,
        "precheck.json",
        {
            "pass": rc == 0,
            "exit_code": rc,
            "input": gds_descriptor(Path(gds_arg)),
            "options": {
                "top": pinned["die"]["top"],
                "slot": pinned["die"]["slot"],
                "id": die_id,
                "cob": cob == "1",
                "threads": int(threads),
                "workers": workers,
            },
            "pins": {
                "precheck_commit": pinned["wafer_space"]["precheck"]["commit"],
                "pdk": pinned["wafer_space"]["pdk"],
            },
            "run_tag": os.path.basename(run_dir.rstrip("/")) if run_dir else None,
            "metrics": first_json(*metrics_candidates),
            "pdk_open_pdks_observed": observed_open_pdks("precheck", pdk_name),
        },
        f"precheck exit {rc}",
    )


def _entry_key(mismatch: dict) -> tuple:
    return (
        mismatch.get("category"),
        mismatch.get("description"),
        json.dumps(mismatch.get("net"), sort_keys=True),
        json.dumps(mismatch.get("instance"), sort_keys=True),
    )


def diecheck_verdicts(out: Path, gds: Path, def_path: Path, rc_lvs: int, rc_open: int, rc_drc: int, rc_check: int, rc_check_open: int, break_pin: str, budget_lvs: int = 0, budget_drc: int = 0) -> dict:
    """The three verdicts of a die check, each read back from its own report.

    ``pass`` needs all three: the compare matched (exit 0), the open control
    mismatched with at least one entry the clean compare did not have, naming
    the opened pin's net, and the deck found no violation. A native deck that
    found nothing but was not given a coverage assertion exits 4
    (``coverage_unknown``); that is a clean verdict without the proof of
    coverage, and is recorded as the status it is.

    Exit 124 without a report, or a budgeted SIGKILL (137) before the
    writer finished, is recorded as a timeout. Completed reports keep
    their verdicts. A report missing for any other reason is an error.
    A control or replay that was not run because the compare produced no
    report exits ``SKIPPED_RC``.
    """
    def read(name: str, rc: int, budget_s: int):
        """Read the report of a verdict that ran. Only a timeout can omit it."""
        path = out / name
        if rc == 137 and budget_s > 0:
            return read_interrupted_report(path)
        report = load_json(path) if path.is_file() else None
        if report is not None or rc == 124:
            return report
        raise FileNotFoundError(f"{name} missing after exit {rc} (budget {budget_s}s)")

    lvs = read("lvs.json", rc_lvs, budget_lvs)
    control = read("lvs-open.json", rc_open, budget_lvs) if rc_open >= 0 else None
    drc = read("drc.json", rc_drc, budget_drc)
    pins = load_json(out / "pins.json")

    def prov(report: dict) -> dict:
        p = report.get("provenance") or {}
        deck = p.get("deck") or {}
        return {
            "klt_version": p.get("klt_version"),
            "klayout_version": p.get("klayout_version"),
            "deck": deck.get("name"),
            "deck_content_hash": deck.get("content_hash"),
            "pdk": (p.get("pdk") or {}).get("version"),
        }

    lvs_match = rc_lvs == 0 and lvs["status"] == "match" and not lvs["error_count"]
    opened = []
    if control is not None:
        baseline = {_entry_key(m) for m in lvs.get("mismatches") or []}
        opened = [
            m for m in control.get("mismatches") or []
            if _entry_key(m) not in baseline and "OPEN_" in json.dumps(m.get("net"))
        ]
    control_failed = (
        control is not None
        and rc_open == 3
        and control["status"] == "mismatch"
        and bool(opened)
    )
    drc_clean = (
        rc_drc == 0
        and drc.get("status") == "clean"
        and drc.get("violation_count") == 0
    )
    replayed = rc_check == 0 and (rc_open < 0 or rc_check_open == 0)
    open_control = {
        "break": break_pin or None,
        "exit_code": rc_open,
        "status": control["status"] if control else None,
        "mismatch_count": control["mismatch_count"] if control else None,
        "category_error_counts": control["category_error_counts"] if control else None,
        "opened_net_entries": opened,
    }
    if rc_open == SKIPPED_RC:
        open_control["skipped"] = "the compare produced no report"
    elif rc_open >= 0 and control is None:
        open_control.update(status="timeout", budget_s=budget_lvs)
    return {
        "pass": lvs_match and control_failed and drc_clean and replayed,
        "check": {
            "exit_code": rc_check,
            "open_exit_code": rc_check_open,
            "status": _check_status(out / "lvs.check.json"),
            "layout_scope": (lvs.get("layout") or {}).get("scope") if lvs else None,
        },
        "lvs": (
            {"status": "timeout", "exit_code": rc_lvs, "budget_s": budget_lvs}
            if lvs is None
            else {
                "status": lvs["status"],
                "exit_code": rc_lvs,
                "budget_s": budget_lvs,
                "mismatch_count": lvs["mismatch_count"],
                "error_count": lvs["error_count"],
                "category_error_counts": lvs["category_error_counts"],
                "counts": lvs["counts"],
                "abstracted_cells": lvs.get("abstracted_cells"),
                "provenance": prov(lvs),
            }
        ),
        "open_control": open_control,
        "drc": (
            {"status": "timeout", "exit_code": rc_drc, "budget_s": budget_drc}
            if drc is None
            else {
                "status": drc.get("status"),
                "exit_code": rc_drc,
                "budget_s": budget_drc,
                "engine": drc.get("engine"),
                "violation_count": drc.get("violation_count"),
                "rule_counts": drc.get("rule_counts"),
                "provenance": prov(drc),
            }
        ),
        "input": {"gds": gds_descriptor(gds), "def": gds_descriptor(def_path)},
        "pins": {
            "gds_sha256": pins["gds_sha256"],
            "abstract_cells": pins["abstract_cells"],
            "unlabelled": pins["unlabelled"],
            "terminals": len(pins["terminals"]),
        },
        "options": {
            "drc": {"decks": "all", "variant": pinned_name(), "workers": 8},
            "netlist": {"label_layers": {"well": None}},
            "budget": {"lvs": budget_lvs, "drc": budget_drc},
        },
    }


def pinned_name() -> str:
    return load_json(LAYOUT_DIR / "toolchain.json")["wafer_space"]["pdk"]["name"]


def _prov(report: dict) -> dict:
    p = report.get("provenance") or {}
    return {
        "klt_version": p.get("klt_version"),
        "klt_git_commit": p.get("klt_git_commit"),
        "klayout_version": p.get("klayout_version"),
        "pdk": (p.get("pdk") or {}).get("version"),
        "input": (p.get("input") or {}).get("content_hash"),
    }


def reroute_verdicts(out: Path, rc: dict[str, int]) -> dict:
    """The re-route's verdicts, each read back from the artifact it is about.

    ``pass`` needs the route clean under the pinned OpenROAD and every
    verification green. The native-engine DRC is recorded, not judged: a
    bare macro carries density markers until die assembly and fill
    (flow/readout/README.md), so its status and counts are evidence and
    only a run that did not complete fails it.
    """
    pins = load_json(LAYOUT_DIR / "toolchain.json")["reroute"]
    readout = out / "artifacts" / "flow" / "readout"
    record = load_json(readout / "route.json") or {}
    pnr = load_json(readout / "pnr.report.json") or {}
    curated = load_json(readout / "drc-curated.json") or {}
    native = load_json(readout / "drc-klayout.json") or {}
    lvs = load_json(readout / "lvs.report.json") or {}
    erc = load_json(readout / "erc.report.json") or {}
    extraction = load_json(readout / "extraction.json") or {}
    timing = {n: load_json(readout / f"{n}.report.json") or {} for n in ("timing", "timing-stress")}
    integration = load_json(out / "artifacts" / "flow" / "controller-integration" / "evidence.json") or {}
    openroad = ""
    version_file = out / "openroad-version.txt"
    if version_file.is_file():
        openroad = version_file.read_text(encoding="utf-8").strip().splitlines()[0]

    route = {
        "status": pnr.get("status"),
        "stage_reached": pnr.get("stage_reached"),
        "route_drc_violation_count": record.get("route_drc_violation_count"),
        "engine_version": record.get("engine_version"),
        "pinned_openroad_version": pins["openroad_version"],
        "openroad_matches_pin": record.get("engine_version") == pins["openroad_version"] == openroad,
        "klt_version": pnr.get("provenance", {}).get("klt_version"),
        "klt_git_commit": pnr.get("provenance", {}).get("klt_git_commit"),
        "klt_matches_pin": pnr.get("provenance", {}).get("klt_git_commit") == pins["klt_route_commit"],
        "pdk": record.get("pdk"),
        "pdk_matches_pin": record.get("pdk") == "open_pdks " + pins["route_pdk_open_pdks_commit"],
        "source_dbu_um": record.get("source_dbu_um"),
        "shipped_dbu_um": record.get("shipped_dbu_um"),
        "core_area_um2": record.get("core_area_um2"),
        "die_area_um2": record.get("die_area_um2"),
        "global_connect": record.get("global_connect"),
        "pdn": record.get("pdn"),
        "placed_components": record.get("placed_components"),
        "placed_taps": record.get("placed_taps"),
        "cts_sinks": record.get("cts_sinks"),
    }
    route_ok = (
        rc["route"] == 0
        and route["status"] == "ok"
        and route["stage_reached"] == "route"
        and route["route_drc_violation_count"] == 0
        and route["openroad_matches_pin"]
        and route["klt_matches_pin"]
        and route["pdk_matches_pin"]
    )
    curated_ok = rc["drc_curated"] == 0 and curated.get("status") == "clean" and curated.get("violation_count") == 0
    native_ok = rc["drc_klayout"] in (0, 3) and native.get("status") in ("clean", "violations")
    power = lvs.get("power_connectivity") or {}
    lvs_ok = (
        rc["lvs"] == 0
        and lvs.get("status") == "match"
        and not lvs.get("error_count")
        and power.get("status") == "match"
        and not power.get("finding_count")
    )
    erc_ok = rc["erc"] == 0 and erc.get("erc_status") == "clean" and not erc.get("erc_finding_count")
    extract_ok = rc["extract"] == 0 and extraction.get("status") == "extracted"
    sta_ok = rc["sta"] == 0 and all(t.get("status") == "ok" for t in timing.values())
    connections = integration.get("supply_connections") or {}
    integration_ok = (
        rc["controller"] == 0
        and connections.get("connected") == {"VDD": "VDD", "VSS": "VSS"}
        and connections.get("without_macro_grid") == {"VDD": None, "VSS": None}
    )
    artifacts = [
        {"path": p.relative_to(out / "artifacts").as_posix(), "sha256": digest(p), "bytes": p.stat().st_size}
        for p in sorted((out / "artifacts").rglob("*"))
        if p.is_file()
    ]
    return {
        "replay_ok": rc["replay"] == 0,
        "pass": all((route_ok, curated_ok, native_ok, lvs_ok, erc_ok, extract_ok, sta_ok, integration_ok, rc["replay"] == 0)),
        "route": route,
        "drc": {
            "curated": {"status": curated.get("status"), "violation_count": curated.get("violation_count"),
                        "checked_rules": len((curated.get("coverage") or {}).get("checked") or []),
                        "provenance": _prov(curated), "pass": curated_ok},
            "klayout": {"status": native.get("status"), "violation_count": native.get("violation_count"),
                        "rule_counts": native.get("rule_counts"), "klayout_binary": (native.get("environment") or {}).get("klayout_binary"),
                        "provenance": _prov(native), "completed": native_ok},
        },
        "lvs": {"status": lvs.get("status"), "error_count": lvs.get("error_count"),
                "mismatch_count": lvs.get("mismatch_count"), "power_status": power.get("status"),
                "power_finding_count": power.get("finding_count"), "instance_count": power.get("instance_count"),
                "provenance": _prov(lvs), "pass": lvs_ok},
        "erc": {"erc_status": erc.get("erc_status"), "erc_finding_count": erc.get("erc_finding_count"),
                "islands": {n["name"]: n["matched_islands"] for n in erc.get("nets") or []},
                "provenance": _prov(erc), "pass": erc_ok},
        "extraction": {"status": extraction.get("status"), "device_count": extraction.get("device_count"),
                       "net_count": extraction.get("net_count"), "pin_count": extraction.get("pin_count"),
                       "provenance": _prov(extraction), "pass": extract_ok},
        "timing": {name: {"status": t.get("status"), "engine_version": t.get("engine_version"),
                          "worst_slack_ns": {c["corner"]: c.get("worst_slack_ns") for c in t.get("corners") or []},
                          "setup_violations": {c["corner"]: c.get("setup_violation_count") for c in t.get("corners") or []},
                          "provenance": _prov(t)}
                   for name, t in timing.items()} | {"pass": sta_ok},
        "controller_integration": {"named_terminals": integration.get("named_terminals"),
                                   "supply_connections": connections,
                                   "openroad_binary": integration.get("openroad_binary"),
                                   "openroad_image": integration.get("openroad_image"),
                                   "pass": integration_ok},
        "exit_codes": rc,
        "artifacts": artifacts,
    }


def cmd_reroute(argv: list[str]) -> None:
    out_arg, *codes = argv
    names = ("route", "drc_curated", "drc_klayout", "lvs", "erc", "extract", "sta", "controller", "replay")
    rc = dict(zip(names, map(int, codes)))
    out = Path(out_arg)
    verdicts = reroute_verdicts(out, rc)
    write_summary(out, "reroute.json", verdicts, f"reroute pass={verdicts['pass']}")


def cmd_diecheck(argv: list[str]) -> None:
    out_arg, gds_arg, def_arg, rc_lvs, rc_open, rc_drc, rc_check, rc_check_open, break_pin, budget_lvs, budget_drc = argv
    out = Path(out_arg)
    verdicts = diecheck_verdicts(
        out, Path(gds_arg), Path(def_arg), int(rc_lvs), int(rc_open), int(rc_drc),
        int(rc_check), int(rc_check_open), break_pin, int(budget_lvs), int(budget_drc),
    )
    write_summary(out, "diecheck.json", verdicts, f"diecheck pass={verdicts['pass']}")


def main(argv: list[str]) -> int:
    action, *rest = argv if argv else [""]
    if action == "pin" and len(rest) == 1:
        cmd_pin(rest[0])
    elif action == "verify-klt" and not rest:
        cmd_verify_klt()
    elif action == "tools" and not rest:
        cmd_tools()
    elif action == "build" and len(rest) >= 5:
        cmd_build(rest)
    elif action == "precheck" and len(rest) == 8:
        cmd_precheck(rest)
    elif action == "report-complete" and len(rest) == 1:
        return int(read_interrupted_report(Path(rest[0])) is None)
    elif action == "diecheck" and len(rest) == 11:
        cmd_diecheck(rest)
    elif action == "reroute" and len(rest) == 10:
        cmd_reroute(rest)
    else:
        raise SystemExit(
            f"usage: summary.py {{pin|verify-klt|tools|build|precheck|report-complete|diecheck|reroute}} ... ({argv!r})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
