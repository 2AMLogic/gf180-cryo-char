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


def _check_status(path: Path):
    """The status klt lvs --check printed, or None if it emitted no JSON."""
    try:
        return (load_json(path) or {}).get("status")
    except (OSError, ValueError):
        return None


# timeout(1)'s exit code: a verdict that outlived its --budget, killed
# before it wrote a report.
TIMEOUT_RC = 124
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

    A verdict that outlived its ``--budget`` was killed before it wrote a
    report and exits ``TIMEOUT_RC``: it is recorded as ``status: timeout``
    and cannot pass. A report missing for any other reason is still an error.
    A control or replay that was not run because the compare produced no
    report exits ``SKIPPED_RC``.
    """
    def read(name: str):
        """A verdict's report, or None when it wrote none (timeout, skipped)."""
        path = out / name
        return load_json(path) if path.is_file() else None

    lvs = read("lvs.json")
    control = read("lvs-open.json") if rc_open >= 0 else None
    drc = read("drc.json")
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

    lvs_timeout = rc_lvs == TIMEOUT_RC and lvs is None
    drc_timeout = rc_drc == TIMEOUT_RC and drc is None
    if (lvs is None and not lvs_timeout) or (drc is None and not drc_timeout):
        raise FileNotFoundError(
            f"a verdict left no report without timing out: lvs exit {rc_lvs}, "
            f"drc exit {rc_drc}"
        )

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
            if lvs_timeout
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
        "open_control": {
            "break": break_pin or None,
            "exit_code": rc_open,
            "status": control["status"] if control else None,
            "mismatch_count": control["mismatch_count"] if control else None,
            "category_error_counts": control["category_error_counts"] if control else None,
            "opened_net_entries": opened,
            **({"skipped": "the compare produced no report"} if rc_open == SKIPPED_RC else {}),
        },
        "drc": (
            {"status": "timeout", "exit_code": rc_drc, "budget_s": budget_drc}
            if drc_timeout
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
    elif action == "tools" and not rest:
        cmd_tools()
    elif action == "build" and len(rest) >= 5:
        cmd_build(rest)
    elif action == "precheck" and len(rest) == 8:
        cmd_precheck(rest)
    elif action == "diecheck" and len(rest) == 11:
        cmd_diecheck(rest)
    else:
        raise SystemExit(
            f"usage: summary.py {{pin|tools|build|precheck|diecheck}} ... ({argv!r})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
