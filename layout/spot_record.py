"""Shard recording, ``klt`` wrappers and ``layout/die.json`` pointer updates
for ``layout.spot`` (issues #4, #91, #92, #123).

Sibling to ``layout/spot.py`` (staging, submission and collection): this module
verifies collected Spot shards, writes append-only evidence records via
``layout.records``, recovers submit records for groups submitted from another
checkout, and updates ``layout/die.json`` on ``--as-die`` / ``--is-die``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

from layout import records, spot, toolchain_pin
from layout.jobs.summary import DRC_STAGES, drc_report, read_interrupted_report

ARTIFACTS = spot.LAYOUT_DIR / "artifacts.json"
DIE = spot.LAYOUT_DIR / "die.json"
SHARD_EVIDENCE = ("run.json", "status.json", "harness.log")


def shard_result(shard: Path) -> dict:
    run = spot.load_json(shard / "run.json", {}) or {}
    status = spot.load_json(shard / "status.json", {}) or {}
    outputs = run.get("outputs") or {}
    found = outputs.get("found") or []
    present = bool(found) and all((shard / "files" / name).exists() for name in found)
    state = status.get("state") or "unknown"
    return {
        "state": state,
        "ok": state == "done"
        and run.get("exit_code") == 0
        and not outputs.get("missing")
        and present,
        "exit_code": run.get("exit_code"),
        "failure_reason": status.get("failure_reason"),
        "wall_seconds": run.get("wall_seconds"),
        "instance_type": run.get("instance_type"),
        "image_id": run.get("image_id"),
        "retry_count": run.get("retry_count"),
        "started_at": run.get("started_at"),
        "outputs": outputs,
    }


def copy_evidence(bundle: Path, sources: dict) -> None:
    for name, path in sources.items():
        if path is None or not path.exists():
            continue
        target = bundle / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if path.is_dir():
            shutil.copytree(path, target)
        else:
            shutil.copy2(path, target)


def klt(*args: str) -> dict:
    result = subprocess.run(["klt", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise spot.DriverError(
            f"klt {' '.join(args)} exited {result.returncode}: {result.stderr.strip()}"
        )
    return json.loads(result.stdout)


def die_check(gds: Path, pins: dict) -> dict:
    """Read the built die back with klt and compare it to the pinned slot."""
    die = pins["die"]
    cells = klt("cells", "--format", "json", str(gds))
    stats = klt("stats", "--format", "json", "--geometry-digest", str(gds))
    box = stats["bbox_um"]
    checks = {
        "single_top_cell": cells["top_cell_count"] == 1,
        "top_cell_is_pinned": stats["top_cell"] == die["top"],
        "origin_at_zero": box["left"] == 0 and box["bottom"] == 0,
        "size_matches_slot": box["width"] == die["width_um"]
        and box["height"] == die["height_um"],
        "dbu_matches": stats["dbu_um"] == die["dbu_um"],
    }
    return {
        **checks,
        "die_matches_pin": all(checks.values()),
        "top_cell": stats["top_cell"],
        "dbu_um": stats["dbu_um"],
        "bbox_um": box,
        "geometry_digest": stats["geometry_digest"],
    }


def artifact_put(gds: Path, name: str, tool: str) -> dict:
    """Store ``gds`` in the artifact manifest under ``name``; its entry."""
    return klt(
        "artifact",
        "put",
        "--format",
        "json",
        "--manifest",
        str(ARTIFACTS),
        "--name",
        name,
        "--producer-tool",
        tool,
        str(gds),
    )["entries"][0]


def _build_fields(out: Path, staged: dict, result: dict, bundle: Path, args) -> dict:
    """The build record beyond the shared header, ``status`` included."""
    job = spot.load_json(out / "build.json", {}) or {}
    gds = out / "chip_top.gds"
    fields = {key: job.get(key) for key in ("make", "target", "tools", "metrics")}
    if "pad_plan" in staged:
        fields["pad_plan"] = staged["pad_plan"]
        fields["pad_plan_patch_sha256"] = job.get("north_analog_patch_sha256")
    if not (result["ok"] and gds.is_file()):
        fields["status"] = "fail" if result["state"] == "done" else "error"
        return fields
    fields["gds"] = {
        "name": "chip_top.gds",
        "sha256": records.sha256_file(gds),
        "bytes": gds.stat().st_size,
    }
    fields["checks"] = die_check(gds, staged["pins"])
    passed = fields["checks"]["die_matches_pin"] and job.get("pass") is True
    if "pad_plan" in staged:
        matches = False
        if staged["pad_plan"] == "north-analog":
            patch = subprocess.check_output(
                [
                    "git",
                    "cat-file",
                    "blob",
                    staged["commit"] + ":layout/padframe/north-analog.patch",
                ],
                cwd=spot.REPO_ROOT,
            )
            matches = (
                fields["pad_plan_patch_sha256"] == hashlib.sha256(patch).hexdigest()
            )
        fields["checks"]["pad_plan_matches_pin"] = matches
        passed = passed and matches
    fields["status"] = "pass" if passed else "fail"
    if passed and not args.no_artifact:
        fields["artifact"] = artifact_put(
            gds, f"build/{bundle.name}/chip_top.gds", "librelane"
        )
    return fields


def _precheck_fields(out: Path, staged: dict, result: dict, bundle: Path, args) -> dict:
    """The precheck record beyond the shared header, ``status`` included."""
    job = spot.load_json(out / "precheck.json")
    if job is None:
        return {"status": "error"}
    if job["input"]["sha256"] != staged["input"]["sha256"]:
        raise spot.DriverError("the job prechecked a different GDS than the one staged")
    fields = {"status": "pass" if result["ok"] and job.get("pass") is True else "fail"}
    for key in (
        "input",
        "options",
        "tools",
        "pdk_open_pdks_observed",
        "metrics",
        "wall_seconds",
        "image",
        "run_tag",
    ):
        fields[key] = job.get(key)
    return fields


TIMEOUT_RC = 124
SKIPPED_RC = -2
# Every report a die-check summary describes, with the verdict it must agree
# with: the path into diecheck.json, the budgeted call it belongs to, the file
# and the fields compared. The deck reports follow summary.DRC_STAGES.
DRC_REPORTS = tuple((stage, drc_report(stage)) for stage in DRC_STAGES)


def _at(node, path: str):
    """What ``node`` holds at a dotted ``path``; ``None`` when nothing does."""
    for key in path.split("."):
        if isinstance(node, list):
            node = node[int(key)]
        elif isinstance(node, dict) and key in node:
            node = node[key]
        else:
            return None
    return node


def _census_agrees(out: Path, staged: dict, census: dict) -> None:
    """Refuse a census that passed under another pin than the one staged, or
    that describes another CUP deck report than the one beside it. A census
    that failed is evidence and needs no corroboration."""
    if census.get("pass") is not True:
        return
    pin = ((staged.get("pins") or {}).get("diecheck") or {}).get("cup_census")
    if pin is None or census.get("pin") != pin:
        raise spot.DriverError(
            "the CUP census passed under a pin the staged tree does not hold: "
            f"diecheck.json names {json.dumps(census.get('pin'), sort_keys=True)}, "
            f"the pins name {json.dumps(pin, sort_keys=True)}"
        )
    report = spot.load_json(out / drc_report("cup")) or {}
    counted = Counter(v["rule"] for v in report.get("violations") or [])
    said = census.get("report") or {}
    if said.get("items") != sum(counted.values()) or said.get("rule_counts") != dict(sorted(counted.items())):
        raise spot.DriverError("cup-census.json disagrees with the CUP deck report beside it")


def _diecheck_fields(out: Path, staged: dict, result: dict, bundle: Path, args) -> dict:
    """The die-check record beyond the shared header, ``status`` included.

    The job's summary is trusted only as far as the reports beside it: each
    verdict is read back from ``lvs.json``, ``lvs-open.json`` and the four
    deck reports and must agree with ``diecheck.json``. A verdict killed
    before its report was complete can use its recorded timeout. The job may
    also skip the control when the compare has no usable report, and a
    passing CUP census must have run under the staged pin and describe the
    CUP deck's own report. Either case records a ``fail`` regardless of the
    harness state. ``error`` is a job that left no summary (reclaimed or
    killed at the cap before writing it), or one whose report is missing
    without a recorded timeout or skip.
    """
    job = spot.load_json(out / "diecheck.json")
    reports = [
        ("lvs", "lvs", "lvs.json", ("status", "mismatch_count")),
        ("open_control", "lvs", "lvs-open.json", ("status",)),
        *[
            (f"drc.stages.{index}", stage, filename, ("status", "violation_count"))
            for index, (stage, filename) in enumerate(DRC_REPORTS)
        ],
    ]
    keys = ("lvs", "open_control", "drc")
    # Error records archive the available reports too. Verify each commit
    # before returning for a missing summary or required report.
    raw = {}
    budgets = staged.get("input", {}).get("budget", {})
    for key, call, filename, _ in reports:
        verdict = _at(job, key) if job is not None else {}
        budget = budgets.get(call, 0)
        forced_timeout = (
            verdict.get("exit_code") == 137
            and verdict.get("status") == "timeout"
            and budget > 0
            and verdict.get("budget_s") == budget
        )
        path = out / filename
        if job is None:
            report = _optional_shard_object(path)
        else:
            report = (
                read_interrupted_report(path)
                if forced_timeout
                else spot.load_json(path)
            )
        commit = ((report or {}).get("provenance") or {}).get("klt_git_commit")
        if commit and commit != staged["pins"]["klt_last_verified_commit"]:
            raise spot.DriverError(
                f"{call} report used klt {commit}, which differs from the staged pin"
            )
        raw[key] = report, forced_timeout

    if job is None:
        return {
            "status": "error",
            **({"input": staged["input"]} if staged.get("input") else {}),
        }
    if job["input"]["gds"]["sha256"] != staged["input"]["gds"]["sha256"]:
        raise spot.DriverError("the job checked a different GDS than the one staged")
    if job["input"]["def"]["sha256"] != staged["input"]["def"]["sha256"]:
        raise spot.DriverError("the job read a different DEF than the one staged")
    for key, _, _, fields in reports:
        verdict = _at(job, key)
        report, forced_timeout = raw[key]
        if report is not None:
            if any(f not in verdict or report.get(f) != verdict[f] for f in fields):
                raise spot.DriverError(
                    "diecheck.json disagrees with the reports beside it"
                )
        elif key != "open_control" or staged["input"].get("break"):
            if not forced_timeout and verdict["exit_code"] not in (
                TIMEOUT_RC,
                SKIPPED_RC,
            ):
                return {"status": "error", **{k: job[k] for k in keys if k in job}}
    _census_agrees(out, staged, (job.get("drc") or {}).get("cup_census") or {})

    passed = job.get("pass") is True and result["ok"]
    return {
        "status": "pass" if passed else "fail",
        "input": job["input"],
        "pins": job["pins"],
        "options": job["options"],
        "check": job["check"],
        "lvs": job["lvs"],
        "open_control": job["open_control"],
        "drc": job["drc"],
        "wall_seconds": job.get("wall_seconds"),
        "image": job.get("image"),
    }


def _reroute_fields(out: Path, staged: dict, result: dict, bundle: Path, args) -> dict:
    """The re-route record beyond the shared header, ``status`` included.

    The job's summary is trusted only as far as the artifacts beside it: the
    route record it shipped must bind the netlist this checkout staged, every
    artifact must still hash to what the summary says, and the OpenROAD that
    routed must be the pinned one, or no passing record is written.
    """
    job = spot.load_json(out / "reroute.json")
    if job is None:
        return {"status": "error"}
    artifacts = out / "artifacts"
    named = {entry["path"]: entry for entry in job.get("artifacts") or []}
    if (
        "flow/readout/route.json" not in named
        or "flow/readout/pnr.report.json" not in named
    ):
        return {
            "status": "fail" if result["state"] == "done" else "error",
            **{k: job.get(k) for k in ("route", "exit_codes")},
        }
    record = spot.load_json(artifacts / "flow/readout/route.json") or {}
    shipped = {path: records.sha256_file(artifacts / path) for path in named}
    agreed = (
        all(shipped[path] == entry["sha256"] for path, entry in named.items())
        and record.get("sha256", {}).get("rtl/cryo_char_ctrl.gl.v")
        == staged["input"]["netlist"]["sha256"]
        and record.get("sha256", {}).get("flow/request-par.json")
        == staged["input"]["request"]["sha256"]
        and {
            k: record.get("sha256", {}).get(k)
            for k in (
                "flow/readout/cryo_char_ctrl.gds",
                "flow/readout/cryo_char_ctrl.def",
                "flow/readout/cryo_char_ctrl.asbuilt.v",
            )
        }
        == {
            k: named.get(k, {}).get("sha256")
            for k in (
                "flow/readout/cryo_char_ctrl.gds",
                "flow/readout/cryo_char_ctrl.def",
                "flow/readout/cryo_char_ctrl.asbuilt.v",
            )
        }
        and (job.get("controller_integration") or {}).get("openroad_binary") is not None
        and job["route"]["openroad_matches_pin"]
    )
    if not agreed:
        raise spot.DriverError(
            "reroute.json disagrees with the artifacts beside it, or routed another netlist or OpenROAD"
        )
    passed = job.get("pass") is True and result["ok"]
    return {
        "status": "pass"
        if passed
        else ("fail" if result["state"] == "done" else "error"),
        "input": staged["input"],
        **{
            key: job.get(key)
            for key in (
                "route",
                "drc",
                "lvs",
                "erc",
                "extraction",
                "timing",
                "controller_integration",
                "exit_codes",
                "artifacts",
            )
        },
        "openroad_version": (out / "openroad-version.txt").read_text().strip()
        if (out / "openroad-version.txt").is_file()
        else None,
        "wall_seconds": job.get("wall_seconds"),
        "image": job.get("image"),
    }


_FIELDS = {
    "build": _build_fields,
    "precheck": _precheck_fields,
    "diecheck": _diecheck_fields,
    "reroute": _reroute_fields,
}


def _die_from_build(record: dict) -> None:
    """``--as-die``: ``die.json`` names the GDS this record built."""
    if record["status"] != "pass":
        return
    if "artifact" not in record:
        raise spot.DriverError(
            "--as-die needs the GDS in the artifact store: drop --no-artifact"
        )
    previous = spot.load_json(DIE, {}) or {}
    same = previous.get("gds", {}).get("sha256") == record["gds"]["sha256"]
    DIE.write_text(
        json.dumps(
            {
                "schema": "gf180-cryo-char.layout.die/1",
                "gds": record["gds"],
                "artifact": {
                    "manifest": "layout/artifacts.json",
                    "name": record["artifact"]["name"],
                },
                "build_record": record["record_id"],
                "precheck_record": previous.get("precheck_record") if same else None,
                "diecheck_record": previous.get("diecheck_record") if same else None,
            },
            indent=2,
        )
        + "\n"
    )
    spot.say(
        f"layout/die.json names build {record['record_id']}"
        + (
            " and its precheck record"
            if same and previous.get("precheck_record")
            else "; it has no precheck record yet"
        )
    )


def _die_prechecked_by(record: dict) -> None:
    """``--is-die``: ``die.json`` names this record as the die's precheck."""
    if record["status"] != "pass":
        return
    die = spot.load_json(DIE)
    if not die:
        raise spot.DriverError("there is no layout/die.json to point at this record")
    if die["gds"]["sha256"] != record["input"]["sha256"]:
        raise spot.DriverError(
            "the die in layout/die.json is not the GDS this record prechecked"
        )
    die["precheck_record"] = record["record_id"]
    DIE.write_text(json.dumps(die, indent=2) + "\n")
    spot.say(f"layout/die.json names precheck {record['record_id']}")


def _die_diechecked_by(record: dict) -> None:
    """``--is-die``: ``die.json`` names this record as the die's die check.

    A die check that did not pass is recorded, not pointed at (issue #159):
    the gate reads ``die.json``, so naming failing evidence would only move
    the failure from the driver to CI.
    """
    if record["status"] != "pass":
        raise spot.DriverError(
            f"--is-die needs a passing die check, and {record['record_id']} is "
            f"status {record['status']}: a failing die check is recorded, not "
            "pointed at. Fix the findings and re-run layout/diecheck/run.sh, "
            "then --is-die the record that passes"
        )
    die = spot.load_json(DIE)
    if not die:
        raise spot.DriverError("there is no layout/die.json to point at this record")
    if die["gds"]["sha256"] != record["input"]["gds"]["sha256"]:
        raise spot.DriverError(
            "the die in layout/die.json is not the GDS this record checked"
        )
    die["diecheck_record"] = record["record_id"]
    DIE.write_text(json.dumps(die, indent=2) + "\n")
    spot.say(f"layout/die.json names die check {record['record_id']}")


_POINT_DIE = {
    "build": _die_from_build,
    "precheck": _die_prechecked_by,
    "diecheck": _die_diechecked_by,
}


def pins_at(commit: str) -> dict:
    """Read the job's pin blob and validate it with the collector's schema."""
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise spot.DriverError("the collected job must name a full commit SHA")
    source = f"{commit}:layout/{toolchain_pin.PINS_FILENAME}"
    return toolchain_pin.parse(
        spot.git_bytes("cat-file", "blob", source), source, historical=True
    )


def _optional_shard_object(path: Path) -> dict:
    """An interrupted job can leave partial JSON. Its raw bytes are still evidence."""
    try:
        obj = spot.load_json(path)
    except spot.DriverError:
        return {}
    return obj if isinstance(obj, dict) else {}


def _partial_diecheck_input(out: Path) -> dict:
    gds = {}
    recovered = {}
    layout = _optional_shard_object(out / "lvs.req.json").get("layout")
    filename = layout.get("file") if isinstance(layout, dict) else None
    if isinstance(filename, str) and Path(filename).name:
        path = Path(filename)
        gds["name"] = path.name
        if records.LABEL_RE.fullmatch(path.stem):
            recovered["label"] = path.stem
    sha = _optional_shard_object(out / "pins.json").get("gds_sha256")
    if isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha):
        gds["sha256"] = sha
    if gds:
        recovered["gds"] = gds
    return recovered


def recovered_submit_record(group: str, stage: str, shard: Path) -> dict:
    """A group's submit record, rebuilt from what its collected shard says
    about itself: for a group submitted from another checkout, whose
    ``<group>.submit.json`` never existed here.

    ``collect`` on an existing group id brings back ``run.json`` (the commit
    and source tarball the job ran), ``status.json`` (how it was launched)
    and the job's own summary (the GDS it prechecked). The pins are read
    from the pin file as committed at that commit, as ``submit`` read them
    from HEAD. Nothing is re-staged: the record describes the job that ran,
    not the tree on this host.
    """
    run = spot.load_json(shard / "run.json", {}) or {}
    status = spot.load_json(shard / "status.json", {}) or {}
    commit = run.get("commit")
    tarball = (run.get("input_sha256") or {}).get("source_tarball")
    if not commit or not tarball:
        raise spot.DriverError(
            f"{shard / 'run.json'} names neither the commit nor the source "
            f"tarball the job ran: nothing to recover a submit record for "
            f"group {group} from"
        )
    staged = {
        "stage": stage,
        "group": group,
        "commit": commit,
        "capacity": "on-demand" if status.get("lifecycle") == "on-demand" else "spot",
        "tarball_sha256": tarball,
        "pins": pins_at(commit),
        "recovered_from": {
            "shard": shard.name,
            "job_id": status.get("job_id"),
            "started_at": status.get("started_at"),
        },
    }
    if stage == "precheck":
        job = spot.load_json(
            shard / "files" / spot.STAGES[stage]["output"] / "precheck.json"
        )
        if job:
            staged["input"] = {
                "label": Path(job["input"]["name"]).stem,
                "sha256": job["input"]["sha256"],
                "bytes": job["input"]["bytes"],
            }
    elif stage == "diecheck":
        out_dir = shard / "files" / spot.STAGES[stage]["output"]
        job = spot.load_json(out_dir / "diecheck.json")
        if job:
            staged["input"] = {
                "label": Path(job["input"]["gds"]["name"]).stem,
                "gds": job["input"]["gds"],
                "def": job["input"]["def"],
                "break": (job.get("open_control") or {}).get("break"),
                "budget": (job.get("options") or {}).get("budget", {}),
            }
        else:
            partial = _partial_diecheck_input(out_dir)
            if partial:
                staged["input"] = partial
    elif stage == "reroute":
        job = spot.load_json(
            shard / "files" / spot.STAGES[stage]["output"] / "reroute.json"
        )
        if job:
            route = (
                shard
                / "files"
                / spot.STAGES[stage]["output"]
                / "artifacts/flow/readout/route.json"
            )
            bound = (spot.load_json(route) or {}).get("sha256") or {}
            staged["input"] = {
                "netlist": {
                    "name": "cryo_char_ctrl.gl.v",
                    "sha256": bound.get("rtl/cryo_char_ctrl.gl.v"),
                },
                "request": {
                    "name": "request-par.json",
                    "sha256": bound.get("flow/request-par.json"),
                },
            }
    elif stage == "build":
        job = spot.load_json(
            shard / "files" / spot.STAGES[stage]["output"] / "build.json"
        )
        if job and "north_analog_patch_sha256" in job:
            staged["pad_plan"] = "north-analog"
    return staged


def staged_group(group: str, stage: str, shard: Path | None = None) -> dict:
    path = spot.RUNS_DIR / f"{group}.submit.json"
    staged = spot.load_json(path)
    if not staged and shard is not None:
        staged = recovered_submit_record(group, stage, shard)
        spot.RUNS_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(staged, indent=2, sort_keys=True) + "\n")
        spot.say(
            f"recovered {path.name} from {shard.name}: group {group} was "
            "submitted from another checkout"
        )
        return staged
    if not staged or staged.get("group") != group or staged.get("stage") != stage:
        raise spot.DriverError(
            f"no {stage} submit record for group {group} under {spot.RUNS_DIR}"
        )
    return staged


def cmd_record(args: argparse.Namespace) -> int:
    """Verify one collected shard and write its record once, driven by
    ``STAGES[stage]``. A fill that fails leaves no half-record behind."""
    stage = args.stage
    spec = spot.STAGES[stage]
    shard = Path(args.shard).resolve()
    group = args.group or shard.parent.name
    staged = staged_group(group, stage, shard)
    result = shard_result(shard)
    out = shard / "files" / spec["output"]

    def fill(bundle: Path) -> dict:
        record = {
            "schema": spec["schema"],
            "record_id": bundle.name,
            "created_utc": spot.now().isoformat(),
            "repo_commit": staged["commit"],
            "pins": staged["pins"],
            "source_tarball_sha256": staged["tarball_sha256"],
            "job": {"group": group, "shard": shard.name, **result},
            **_FIELDS[stage](out, staged, result, bundle, args),
        }
        copy_evidence(
            bundle,
            {name: out / name for name in spec["evidence"]}
            | {name: shard / name for name in SHARD_EVIDENCE},
        )
        return record

    label = (
        (args.label or staged.get("pad_plan", "template"))
        if stage == "build"
        else staged.get("input", {}).get("label", spec.get("label", "precheck"))
    )
    rid = records.record_id(spot.now(), staged["commit"][:7], label)
    bundle = records.reserve(spec["records"], rid)
    try:
        record = fill(bundle)
        record["evidence"] = records.evidence(bundle)
        path = records.write_record(bundle, record)
    except BaseException:
        shutil.rmtree(bundle)
        raise
    spot.say(f"wrote {path}: status {record['status']}")
    if spec["die"] and getattr(args, spec["die"]):
        _POINT_DIE[stage](record)
    return 0 if record["status"] == "pass" else 1
