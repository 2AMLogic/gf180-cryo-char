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
from collections import Counter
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


def prov(report: dict) -> dict:
    """What a klt report names of the tool, the deck and the PDK it ran."""
    p = report.get("provenance") or {}
    deck = p.get("deck") or {}
    return {
        "klt_version": p.get("klt_version"),
        "klayout_version": p.get("klayout_version"),
        "deck": deck.get("name"),
        "deck_content_hash": deck.get("content_hash"),
        "pdk": (p.get("pdk") or {}).get("version"),
    }


def _read_report(out: Path, name: str, rc: int, budget_s: int):
    """The report of a verdict that ran. Only a timeout can omit it."""
    path = out / name
    if rc == 137 and budget_s > 0:
        return read_interrupted_report(path)
    report = load_json(path) if path.is_file() else None
    if report is not None or rc == 124:
        return report
    raise FileNotFoundError(f"{name} missing after exit {rc} (budget {budget_s}s)")


# The deck invocations of a die check, in the order the job runs them. The
# first three are the precheck's own selections and carry the verdict; the
# last is the CUP deck, which runs as a census and never does.
DRC_STAGES = ("drc", "density", "antenna", "cup")
RC_NAMES = ("lvs", "open", "drc", "density", "antenna", "cup", "check", "check_open")
BUDGET_NAMES = ("lvs", "drc", "density", "antenna", "cup")
# What klt calls a deck selection that found nothing: ``clean`` over the whole
# registry, and ``clean_partial`` whenever the selection leaves decks out, as
# every selection but ``all`` does.
CLEAN_STATUSES = ("clean", "clean_partial")


def drc_report(stage: str) -> str:
    """The file ``klt drc`` writes for one deck invocation."""
    return "drc.json" if stage == "drc" else f"drc-{stage}.json"


def selection_clean(report: dict) -> bool:
    """Whether one deck selection passed: it found nothing, its rule
    categories were asserted over a selection klt fully measured, and
    nothing was skipped but the decks the selection itself leaves out."""
    if report.get("status") not in CLEAN_STATUSES or report.get("violation_count") != 0:
        return False
    assertion = report.get("coverage_assertion") or {}
    selection = (report.get("native_deck") or {}).get("deck_selection") or {}
    if assertion.get("satisfied") is not True or selection.get("not_reached") != []:
        return False
    omitted = selection.get("omitted")
    if omitted is None:
        return False
    skipped = (report.get("coverage") or {}).get("skipped") or []
    return len(skipped) == len(omitted) and all(
        item.get("reason") == "not_selected" for item in skipped
    )


def deck_stages(out: Path, rc: dict, budgets: dict, decks: dict, stages_to_read=DRC_STAGES) -> list[dict]:
    """Each deck invocation's verdict, read back from its own report. A
    stage is ``clean`` by :func:`selection_clean`; ``status`` stays what klt
    called it, so a selection's ``clean_partial`` is on the record."""
    stages = []
    for stage in stages_to_read:
        report = _read_report(out, drc_report(stage), rc[stage], budgets[stage])
        entry = {"stage": stage, "decks": decks[stage], "report": drc_report(stage)}
        if report is None:
            entry.update(status="timeout", exit_code=rc[stage], budget_s=budgets[stage], clean=False)
        else:
            selection = (report.get("native_deck") or {}).get("deck_selection") or {}
            entry.update(
                status=report.get("status"),
                exit_code=rc[stage],
                budget_s=budgets[stage],
                engine=report.get("engine"),
                violation_count=report.get("violation_count"),
                rule_counts=report.get("rule_counts"),
                clean=selection_clean(report),
                asserted=(report.get("coverage_assertion") or {}).get("satisfied"),
                categories=len((report.get("coverage") or {}).get("rule_categories") or []),
                selected_decks=len(selection.get("selected") or []),
                omitted_decks=None if selection.get("omitted") is None else len(selection["omitted"]),
                provenance=prov(report),
            )
        stages.append(entry)
    return stages


def cup_census(out: Path, stages: list[dict]) -> dict:
    """The CUP census verdict, checked against the CUP deck's own report.

    A census that could not run is a failed one, never a missing verdict: the
    job reached its summary, and the record says why the census did not hold.
    """
    cup = stages[-1]
    path = out / "cup-census.json"
    census = load_json(path) if path.is_file() else None
    if cup["status"] == "timeout":
        return {"pass": False, "failures": [
            f"the CUP deck produced no report (exit {cup['exit_code']}, budget {cup['budget_s']}s)"
        ]}
    if census is None:
        return {"pass": False, "failures": ["cup-census.json is missing: the census did not run"]}
    if "report" in census:
        report = load_json(out / drc_report("cup")) or {}
        counted = Counter(v["rule"] for v in report.get("violations") or [])
        if (census["report"].get("items") != sum(counted.values())
                or census["report"].get("rule_counts") != dict(sorted(counted.items()))):
            raise ValueError("cup-census.json disagrees with drc-cup.json beside it")
    return census


def drc_verdict(stages: list[dict], decks: dict, census: dict) -> dict:
    """The DRC verdict over the precheck's deck set, with every invocation's
    own verdict beside it and the census under it.

    ``status`` is ``clean`` only when each of the three selections is clean
    by :func:`selection_clean`; a selection that timed out makes the whole
    verdict a timeout, since a deck that did not finish cannot be called
    clean. The three selections together are the precheck's whole deck set,
    so their verdict is the die check's and is not itself partial. The CUP
    deck's markers are the census's and are not counted; a pad-free block
    runs no CUP deck and carries no census.
    """
    verdicts = stages[: len(DRC_STAGES) - 1]
    timed = [s for s in verdicts if s["status"] == "timeout"]
    unclean = [s for s in verdicts if not s["clean"]]
    rule_counts: dict = {}
    for stage in verdicts:
        for rule, count in (stage.get("rule_counts") or {}).items():
            rule_counts[rule] = rule_counts.get(rule, 0) + count
    first = verdicts[0]
    return {
        "status": "timeout" if timed else (unclean[0]["status"] if unclean else "clean"),
        "exit_code": next((s["exit_code"] for s in verdicts if s["exit_code"] != 0), 0),
        "engine": first.get("engine"),
        "violation_count": None if timed else sum(s["violation_count"] or 0 for s in verdicts),
        "rule_counts": None if timed else dict(sorted(rule_counts.items())),
        "categories": None if timed else sum(s["categories"] for s in verdicts),
        "provenance": None if first["status"] == "timeout" else first["provenance"],
        "decks": decks,
        "stages": stages,
        "cup_census": census,
    }


def diecheck_verdicts(
    out: Path, gds: Path, def_path: Path, rc: dict, budgets: dict, break_pin: str, cup: bool = True
) -> dict:
    """The die check's verdicts, each read back from its own report.

    ``rc`` holds the job's exit code for every name in :data:`RC_NAMES` and
    ``budgets`` the wall budget it gave every stage in :data:`BUDGET_NAMES`
    (0: none). ``pass`` needs all of: the compare matched (exit 0), the open
    control mismatched with at least one entry the clean compare did not
    have, naming the opened pin's net, each of the precheck's three deck
    selections found no violation, the CUP census held, and both reports
    replayed. A pad-free block (``cup`` false, the ``blockcheck`` action) has
    no pads, so the CUP deck and its census are not part of its verdict.

    Exit 124 without a report, or a budgeted SIGKILL (137) before the
    writer finished, is recorded as a timeout. Completed reports keep
    their verdicts. A report missing for any other reason is an error.
    A control or replay that was not run because the compare produced no
    report exits ``SKIPPED_RC``.
    """
    lvs = _read_report(out, "lvs.json", rc["lvs"], budgets["lvs"])
    control = (
        _read_report(out, "lvs-open.json", rc["open"], budgets["lvs"]) if rc["open"] >= 0 else None
    )
    decks = load_json(LAYOUT_DIR / "toolchain.json")["diecheck"]["decks"]
    stages = deck_stages(out, rc, budgets, decks, DRC_STAGES if cup else DRC_STAGES[:-1])
    if cup:
        census = cup_census(out, stages)
    else:
        census = {"pass": None, "skipped": "a pad-free block has no pad cells to census"}
    pins = load_json(out / "pins.json")

    lvs_match = rc["lvs"] == 0 and lvs["status"] == "match" and not lvs["error_count"]
    opened = []
    if control is not None:
        baseline = {_entry_key(m) for m in lvs.get("mismatches") or []}
        opened = [
            m for m in control.get("mismatches") or []
            if _entry_key(m) not in baseline and "OPEN_" in json.dumps(m.get("net"))
        ]
    control_failed = (
        control is not None
        and rc["open"] == 3
        and control["status"] == "mismatch"
        and bool(opened)
    )
    drc_clean = drc_verdict(stages, decks, census)["status"] == "clean"
    replayed = rc["check"] == 0 and (rc["open"] < 0 or rc["check_open"] == 0)
    open_control = {
        "break": break_pin or None,
        "exit_code": rc["open"],
        "status": control["status"] if control else None,
        "mismatch_count": control["mismatch_count"] if control else None,
        "category_error_counts": control["category_error_counts"] if control else None,
        "opened_net_entries": opened,
    }
    if rc["open"] == SKIPPED_RC:
        open_control["skipped"] = "the compare produced no report"
    elif rc["open"] >= 0 and control is None:
        open_control.update(status="timeout", budget_s=budgets["lvs"])
    return {
        "pass": lvs_match and control_failed and drc_clean and replayed and (not cup or census.get("pass") is True),
        "check": {
            "exit_code": rc["check"],
            "open_exit_code": rc["check_open"],
            "status": _check_status(out / "lvs.check.json"),
            "layout_scope": (lvs.get("layout") or {}).get("scope") if lvs else None,
        },
        "lvs": (
            {"status": "timeout", "exit_code": rc["lvs"], "budget_s": budgets["lvs"]}
            if lvs is None
            else {
                "status": lvs["status"],
                "exit_code": rc["lvs"],
                "budget_s": budgets["lvs"],
                "mismatch_count": lvs["mismatch_count"],
                "error_count": lvs["error_count"],
                "category_error_counts": lvs["category_error_counts"],
                "counts": lvs["counts"],
                "abstracted_cells": lvs.get("abstracted_cells"),
                "provenance": prov(lvs),
            }
        ),
        "open_control": open_control,
        "drc": drc_verdict(stages, decks, census),
        "input": {"gds": gds_descriptor(gds), "def": gds_descriptor(def_path)},
        "pins": {
            "gds_sha256": pins["gds_sha256"],
            "top": pins.get("top"),
            "abstract_cells": pins["abstract_cells"],
            "unlabelled": pins["unlabelled"],
            "terminals": len(pins["terminals"]),
            **({"boundary": len(pins["boundary"]), "joined": pins.get("joined")} if "boundary" in pins else {}),
        },
        "options": {
            "drc": {"decks": decks, "variant": pinned_name(), "workers": 8},
            "netlist": {"label_layers": {"well": None}},
            "budget": budgets,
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


def _flag(flags: list[str], name: str) -> str:
    """The value after ``name`` in ``flags``; empty when ``name`` is absent."""
    return flags[flags.index(name) + 1] if name in flags else ""


def _named(text: str, names: tuple[str, ...], what: str) -> dict[str, int]:
    """``a=1,b=2`` with exactly ``names``, each once, as ``{name: int}``."""
    found = dict(part.split("=", 1) for part in text.split(",") if part)
    if sorted(found) != sorted(names) or not all(v.lstrip("-").isdigit() for v in found.values()):
        raise SystemExit(f"usage: summary.py diecheck OUT GDS DEF --rc {','.join(names + ('...',))} (got {what} {text!r})")
    return {name: int(found[name]) for name in names}


BLOCK_RC_NAMES = tuple(name for name in RC_NAMES if name != "cup")
BLOCK_BUDGET_NAMES = tuple(name for name in BUDGET_NAMES if name != "cup")


def cmd_diecheck(argv: list[str], cup: bool = True) -> None:
    """The die check's summary, or a pad-free block's (``cup`` false).

    A block check fills the stream in the job before the decks run (density
    is judged after fill, and a hard macro carries its own fill): ``--gds``
    is then the filled stream, ``--unfilled`` the one the job was given and
    ``--fill-readback`` the readback of the fill (flow/shuttle-stream/
    check_fill.py). All three go on the record.
    """
    out_arg, gds_arg, def_arg, *flags = argv
    out = Path(out_arg)
    rc = _named(_flag(flags, "--rc"), RC_NAMES if cup else BLOCK_RC_NAMES, "--rc")
    budgets = _named(_flag(flags, "--budget"), BUDGET_NAMES if cup else BLOCK_BUDGET_NAMES, "--budget")
    if not cup:
        rc = {**rc, "cup": SKIPPED_RC}
        budgets = {**budgets, "cup": 0}
    verdicts = diecheck_verdicts(
        out,
        Path(gds_arg),
        Path(def_arg),
        rc,
        budgets,
        _flag(flags, "--break"),
        cup,
    )
    if _flag(flags, "--unfilled"):
        verdicts["input"]["unfilled"] = gds_descriptor(Path(_flag(flags, "--unfilled")))
        verdicts["input"]["fill"] = load_json(Path(_flag(flags, "--fill-readback"))) or {}
    name = "diecheck" if cup else "blockcheck"
    write_summary(out, f"{name}.json", verdicts, f"{name} pass={verdicts['pass']}")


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
    elif action == "diecheck" and len(rest) >= 3:
        cmd_diecheck(rest)
    elif action == "blockcheck" and len(rest) >= 3:
        cmd_diecheck(rest, cup=False)
    elif action == "reroute" and len(rest) == 10:
        cmd_reroute(rest)
    else:
        raise SystemExit(
            f"usage: summary.py {{pin|verify-klt|tools|build|precheck|report-complete|diecheck|blockcheck|reroute}} ... ({argv!r})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
