"""Submit, collect and record the layout/ Spot jobs (issues #4, #91, #123).

Four heavy runs live here. All run on the Spot batch fleet as ``repo-script``
jobs on the heavy image, never on the submitting host:

  build      the pinned wafer.space template -> chip_top.gds  (layout/build.sh)
  precheck   the pinned wafer.space precheck on one GDS        (layout/precheck/run.sh)
  diecheck   die-level LVS and DRC on one GDS and its DEF      (layout/diecheck/run.sh)
  reroute    the readout macro's route and its verification    (layout/reroute/run.sh)

Each is driven in separate steps so no single command outlives a shell:

  <runner> --check             validate the pins and the pinned klt commands
  <runner> submit [...]        stage one tarball and launch it
  <runner> collect <group>     wait for the group and pull its outputs back
  <runner> record <shard dir>  verify what came back, write one append-only record

The tarball is ``git archive`` of a committed HEAD plus the upstream trees at
their pinned commits (``layout/vendor/``) and, for a precheck, the GDS under
test (``layout/precheck/in/``); a die check stages its GDS and the DEF it was
routed from under ``layout/diecheck/in/``; a re-route stages the MIM abstract
the five-macro floorplan reads (``layout/reroute/in/``) and archives the
``flow/`` and ``rtl/`` trees the route replays, not only ``layout/``. Scratch
never enters git: it all lives under ``layout/_work/``.

A group may be submitted from one checkout and collected and recorded from
another (issue #92): the submit record ``record`` reads is then rebuilt from
the collected shard's own ``run.json``, ``status.json`` and job summary, with
the pins read from the pin file as committed at the commit the job ran.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from layout import records, toolchain_pin
from layout.jobs.summary import read_interrupted_report

LAYOUT_DIR = Path(__file__).resolve().parent
REPO_ROOT = LAYOUT_DIR.parent
WORK_DIR = LAYOUT_DIR / "_work"
RUNS_DIR = WORK_DIR / "runs"
REPO_SLUG = "2AMLogic/gf180-cryo-char"
ISSUE = "4"
CAPACITY_WAIT = "600"
HEAVY_TIMEOUT_S = 7200
DIECHECK_KILL_GRACE_S = 60  # timeout -k in layout/jobs/diecheck.sh
SUBMITTER = Path(
    os.environ.get("REPO_SCRIPT_SUBMIT")
    or Path.home() / "GitHub/2am/infra/aws/repo-script-submit.py"
)
VENDOR = "layout/vendor"
ARTIFACTS = LAYOUT_DIR / "artifacts.json"
DIE = LAYOUT_DIR / "die.json"
SHARD_EVIDENCE = ("run.json", "status.json", "harness.log")
STAGES = {
    "build": {
        "script": "layout/jobs/build.sh",
        "output": "build/out",
        "records": LAYOUT_DIR / "build" / "records",
        "schema": records.SCHEMA_BUILD,
        "upstream": "template",
        "evidence": (
            "console.log",
            "build.json",
            "tools.json",
            "phases.txt",
            "metrics.json",
        ),
        "die": "as_die",
    },
    "precheck": {
        "script": "layout/jobs/precheck.sh",
        "output": "precheck/out",
        "records": LAYOUT_DIR / "precheck" / "records",
        "schema": records.SCHEMA_PRECHECK,
        "upstream": "precheck",
        "evidence": (
            "console.log",
            "precheck.json",
            "tools.json",
            "phases.txt",
            "flow",
            "flow-files.txt",
        ),
        "die": "is_die",
    },
    "diecheck": {
        "script": "layout/jobs/diecheck.sh",
        "output": "diecheck/out",
        "records": LAYOUT_DIR / "diecheck" / "records",
        "schema": records.SCHEMA_DIECHECK,
        "upstream": "precheck",
        "label": "diecheck",
        "evidence": (
            "console.log",
            "diecheck.json",
            "pins.json",
            "chip_top.spice",
            "lvs.req.json",
            "lvs.json",
            "chip_top.open.spice",
            "lvs-open.req.json",
            "lvs-open.json",
            "lvs.check.json",
            "lvs-open.check.json",
            "drc.categories.txt",
            "drc.json",
            "tools.json",
            "phases.txt",
        ),
        "die": "is_die",
    },
    "reroute": {
        "script": "layout/jobs/reroute.sh",
        "output": "reroute/out",
        "records": LAYOUT_DIR / "reroute" / "records",
        "schema": records.SCHEMA_REROUTE,
        "upstream": "template",
        "issue": "123",
        "label": "readout",
        "paths": ("flow", "layout", "rtl", "signoff"),
        "clean": ("flow", "layout", "rtl", "signoff"),
        "evidence": (
            "console.log",
            "reroute.json",
            "openroad-version.txt",
            "tools.json",
            "phases.txt",
        ),
        "die": None,
    },
}
ARCHIVE_PATHS = ("layout",)
CLEAN_PATHS = ("layout", "verification")
MIM_LEF = "layout/mim/mim_kelvin.lef"
MIM_LEF_COMMIT = "1275dfcb3f0a96c07dca6ea689ccc814293e0424"


class DriverError(RuntimeError):
    """The driver refuses to proceed; nothing was submitted or written."""


def say(message: str) -> None:
    print(f"[layout] {message}", flush=True)


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(microsecond=0)


def git(*args: str, cwd: Path | None = None) -> str:
    result = subprocess.run(
        ["git", *args], cwd=cwd or REPO_ROOT, capture_output=True, text=True
    )
    if result.returncode != 0:
        raise DriverError(
            f"git {' '.join(args)} in {cwd or REPO_ROOT} failed: {result.stderr.strip()}"
        )
    return result.stdout.strip()


def git_bytes(*args: str, cwd: Path | None = None) -> bytes:
    """``git``'s raw stdout, for a blob that text mode would alter."""
    result = subprocess.run(["git", *args], cwd=cwd or REPO_ROOT, capture_output=True)
    if result.returncode != 0:
        raise DriverError(f"git {' '.join(args)} in {cwd or REPO_ROOT} failed: {result.stderr.decode().strip()}")
    return result.stdout


def load_json(path: Path, default=None):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text())
    except ValueError as exc:
        raise DriverError(f"{path} is not valid JSON: {exc}") from exc


def check_pins() -> dict:
    rc, pins = toolchain_pin.report()
    if rc != 0:
        raise DriverError(
            "toolchain check failed (see the errors above); nothing was submitted"
        )
    return pins


def head_and_clean(paths: tuple[str, ...] = CLEAN_PATHS) -> str:
    """HEAD's sha, after refusing a tree with uncommitted changes under the
    paths the job replays."""
    if git("status", "--porcelain", "--", *paths).strip():
        raise DriverError(
            f"{' or '.join(paths)} has uncommitted changes: the job runs the "
            "committed tree, so commit first"
        )
    return git("rev-parse", "HEAD")


def upstream(key: str, pins: dict) -> tuple[Path, str]:
    """A checkout holding the pinned commit of ``wafer_space.<key>``."""
    spec = pins["wafer_space"][key]
    clone = WORK_DIR / "upstream" / spec["repo"].rsplit("/", 1)[-1]
    if not (clone / ".git").exists():
        clone.mkdir(parents=True, exist_ok=True)
        git("init", "-q", cwd=clone)
        git("remote", "add", "origin", spec["repo"], cwd=clone)
    present = ["git", "cat-file", "-e", spec["commit"] + "^{commit}"]
    if subprocess.run(present, cwd=clone, capture_output=True).returncode != 0:
        say(f"fetching {spec['repo']} @ {spec['commit'][:7]}")
        shallow = ["git", "fetch", "-q", "--depth", "1", "origin", spec["commit"]]
        if subprocess.run(shallow, cwd=clone, capture_output=True).returncode != 0:
            git("fetch", "-q", "origin", cwd=clone)
    git("cat-file", "-e", spec["commit"] + "^{commit}", cwd=clone)
    return clone, spec["commit"]


def stage_tarball(
    commit: str, vendors: dict, extra: dict, dest: Path, paths: tuple[str, ...] = ARCHIVE_PATHS
) -> str:
    """HEAD's ``paths`` plus ``vendors`` (prefix -> (clone, sha)) and ``extra``
    (archive name -> path), gzipped to ``dest``; returns its sha256."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        bare = Path(tmp) / "source.tar"
        git("archive", "--format=tar", "-o", str(bare), commit, *paths)
        with tarfile.open(bare, "a") as tar:
            for prefix, (clone, sha) in vendors.items():
                data = subprocess.run(
                    ["git", "-C", str(clone), "archive", "--format=tar", sha],
                    check=True,
                    stdout=subprocess.PIPE,
                ).stdout
                with tarfile.open(fileobj=io.BytesIO(data)) as source:
                    for member in source.getmembers():
                        member.name = f"{prefix}/{member.name}"
                        stream = source.extractfile(member) if member.isfile() else None
                        tar.addfile(member, stream)
            for name, path in extra.items():
                tar.add(path, arcname=name)
        with (
            open(bare, "rb") as source,
            open(dest, "wb") as raw,
            gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=6, mtime=0) as out,
        ):
            shutil.copyfileobj(source, out, 1 << 20)
    return records.sha256_file(dest)


def submitter_command(*args: str) -> list[str]:
    if not SUBMITTER.is_file():
        raise DriverError(
            f"repo-script-submit.py not found at {SUBMITTER}; set REPO_SCRIPT_SUBMIT"
        )
    return [sys.executable, str(SUBMITTER), *args]


def _stage_precheck(args, extra: dict, staged: dict) -> list[str]:
    gds = Path(args.gds).resolve()
    if not gds.is_file():
        raise DriverError(f"no GDS at {gds}")
    if len(args.id) != 8 or any(c not in "0123456789ABCDEF" for c in args.id):
        raise DriverError(
            "--id must be exactly 8 upper-case hex characters (precheck.py's rule)"
        )
    name = f"layout/precheck/in/{args.label}{gds.suffix}"
    extra[name] = gds
    staged["input"] = {
        "label": args.label,
        "sha256": records.sha256_file(gds),
        "bytes": gds.stat().st_size,
    }
    return precheck_job_args(
        name, STAGES["precheck"]["output"], args.id, args.cob, args.threads, args.workers
    )


def parse_budget(spec: str) -> dict[str, int]:
    """``lvs=SECONDS,drc=SECONDS`` as ``{"lvs": ..., "drc": ...}``; empty is
    ``{}`` (no verdict bounded)."""
    budget: dict[str, int] = {}
    for item in filter(None, (part.strip() for part in spec.split(","))):
        stage, _, seconds = item.partition("=")
        if stage not in ("lvs", "drc") or not seconds.isdigit() or int(seconds) < 1:
            raise DriverError(
                f"--budget wants lvs=SECONDS and/or drc=SECONDS, got {item!r}"
            )
        budget[stage] = int(seconds)
    return budget


def _stage_diecheck(args, extra: dict, staged: dict) -> list[str]:
    """Stage the GDS and the DEF it was routed from; the job's args.

    Both go under ``layout/diecheck/in/<label>.*``, named for the label the
    record will carry, so a collected shard says which die it checked. The
    DEF is the wiring source of the reference netlist and is pinned in the
    submit record by its own sha256. Each ``--budget`` bounds one verdict's
    wall time in the job and is pinned the same way.
    """
    gds, routed = Path(args.gds).resolve(), Path(args.def_file).resolve()
    budget = parse_budget(args.budget)
    calls = ("lvs", "lvs", "drc") if args.break_pin else ("lvs", "drc")
    required = sum(
        budget[stage] + DIECHECK_KILL_GRACE_S for stage in calls if stage in budget
    )
    cap = min(args.timeout or HEAVY_TIMEOUT_S, HEAVY_TIMEOUT_S)
    if required > cap:
        raise DriverError(
            f"--budget requires {required}s including kill grace, exceeding the {cap}s job cap"
        )
    for path in (gds, routed):
        if not path.is_file():
            raise DriverError(f"no input at {path}")
    names = {
        "gds": f"layout/diecheck/in/{args.label}{gds.suffix}",
        "def": f"layout/diecheck/in/{args.label}.def",
    }
    extra[names["gds"]] = gds
    extra[names["def"]] = routed
    staged["input"] = {
        "label": args.label,
        **{
            key: {
                "name": Path(name).name,
                "sha256": records.sha256_file(path),
                "bytes": path.stat().st_size,
            }
            for key, name, path in (("gds", names["gds"], gds), ("def", names["def"], routed))
        },
    }
    job_args = [names["gds"], STAGES["diecheck"]["output"], names["def"]]
    for stage in ("lvs", "drc"):
        if stage in budget:
            job_args += ["--budget", f"{stage}={budget[stage]}"]
    staged["input"]["budget"] = budget
    if args.break_pin:
        instance, _, pin = args.break_pin.rpartition(".")
        if not instance or not pin:
            raise DriverError("--break wants INST.PIN")
        job_args += ["--break", args.break_pin]
        staged["input"]["break"] = args.break_pin
    return job_args


def _stage_reroute(args, extra: dict, staged: dict) -> list[str]:
    """Stage the MIM abstract the five-macro floorplan reads; the job's args.

    The abstract is read from the repository's own history at the commit
    flow/controller-integration/README.md names, so it is the file that
    record's ``MIM_LEF_SHA`` pins, and it is pinned again here by sha256.
    The inputs being re-routed are the committed netlist and request.
    """
    mim = RUNS_DIR / "mim_kelvin.lef"
    mim.parent.mkdir(parents=True, exist_ok=True)
    mim.write_bytes(git_bytes("show", f"{MIM_LEF_COMMIT}:{MIM_LEF}"))
    extra["layout/reroute/in/mim_kelvin.lef"] = mim
    netlist, request = "rtl/cryo_char_ctrl.gl.v", "flow/request-par.json"
    staged["input"] = {
        "mim_lef": {"name": mim.name, "sha256": records.sha256_file(mim), "bytes": mim.stat().st_size},
        **{
            key: {
                "name": Path(path).name,
                "sha256": records.sha256_file(REPO_ROOT / path),
                "bytes": (REPO_ROOT / path).stat().st_size,
            }
            for key, path in (("netlist", netlist), ("request", request))
        },
    }
    return [STAGES["reroute"]["output"]]


def precheck_job_args(gds, outdir, chip_id, cob, threads, workers) -> list[str]:
    """The argument list of layout/jobs/precheck.sh: GDS and OUTDIR come first."""
    args = [gds, outdir, "--id", chip_id]
    if cob:
        args.append("--cob")
    for flag, value in (("threads", threads), ("workers", workers)):
        if value:
            args += [f"--{flag}", value]
    return args


def cmd_submit(stage: str, args: argparse.Namespace) -> int:
    pins = check_pins()
    spec = STAGES[stage]
    commit = head_and_clean(spec.get("clean", CLEAN_PATHS))
    group = args.group or f"cryo4-{stage}-{now():%Y%m%dT%H%M%SZ}"
    extra: dict = {}
    job_args: list[str] = []
    staged = {
        "stage": stage,
        "group": group,
        "commit": commit,
        "submitted_utc": now().isoformat(),
        "capacity": "on-demand" if args.on_demand else "spot",
    }
    if stage == "build" and args.north_analog:
        job_args.append("--north-analog")
        staged["pad_plan"] = "north-analog"
    if stage == "precheck":
        job_args = _stage_precheck(args, extra, staged)
    elif stage == "diecheck":
        job_args = _stage_diecheck(args, extra, staged)
    elif stage == "reroute":
        job_args = _stage_reroute(args, extra, staged)
    vendors = {f"{VENDOR}/{spec['upstream']}": upstream(spec["upstream"], pins)}
    tarball = WORK_DIR / "tarballs" / f"{group}.tar.gz"
    staged["tarball_sha256"] = stage_tarball(
        commit, vendors, extra, tarball, paths=spec.get("paths", ARCHIVE_PATHS)
    )
    staged["tarball_bytes"] = tarball.stat().st_size
    staged["pins"] = pins
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    (RUNS_DIR / f"{group}.submit.json").write_text(
        json.dumps(staged, indent=2, sort_keys=True) + "\n"
    )
    say(
        f"staged {tarball} ({staged['tarball_bytes']} bytes, sha256 {staged['tarball_sha256'][:12]})"
    )
    command = submitter_command(
        *submitter_args(
            tarball=tarball,
            commit=commit,
            group=group,
            script=spec["script"],
            output=spec["output"],
            job_args=["--probe"] if stage == "build" and args.probe else job_args,
            timeout=args.timeout,
            dry_run=args.dry_run,
            wait=args.wait,
            on_demand=args.on_demand,
            issue=spec.get("issue", ISSUE),
        )
    )
    return subprocess.run(command, cwd=REPO_ROOT).returncode


def submitter_args(
    *,
    tarball: Path,
    commit: str,
    group: str,
    script: str,
    output: str,
    job_args: list[str],
    timeout: int,
    dry_run: bool,
    wait: int,
    on_demand: bool = False,
    issue: str = ISSUE,
) -> list[str]:
    """The submitter's argv. A shard's argument list is one option value
    (``--shard=...``): a list that starts with ``--`` would otherwise be read
    as the submitter's own flag."""
    argv = [
        "--tarball",
        str(tarball),
        "--commit",
        commit,
        "--repo",
        REPO_SLUG,
        "--issue",
        issue,
        "--script",
        script,
        "--output",
        output,
        "--wait-for-capacity",
        CAPACITY_WAIT,
        "--out",
        str(RUNS_DIR / group),
        "--group",
        group,
        "--requirements",
        "",
    ]
    if on_demand:
        argv += ["--capacity", "on-demand"]
    if job_args:
        argv.append(f"--shard={shlex.join(job_args)}")
    if timeout:
        argv += ["--timeout", str(timeout)]
    argv += ["--dry-run"] if dry_run else []
    argv += ["--wait", str(wait)] if wait else ["--no-wait"]
    return argv


def cmd_collect(args: argparse.Namespace) -> int:
    command = submitter_command(
        "--collect",
        args.group,
        "--out",
        str(RUNS_DIR / args.group),
        "--wait",
        str(args.wait),
    )
    return subprocess.run(command, cwd=REPO_ROOT).returncode


def shard_result(shard: Path) -> dict:
    run = load_json(shard / "run.json", {}) or {}
    status = load_json(shard / "status.json", {}) or {}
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
        raise DriverError(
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
    job = load_json(out / "build.json", {}) or {}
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
                ["git", "cat-file", "blob", staged["commit"] + ":layout/padframe/north-analog.patch"],
                cwd=REPO_ROOT,
            )
            matches = fields["pad_plan_patch_sha256"] == hashlib.sha256(patch).hexdigest()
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
    job = load_json(out / "precheck.json")
    if job is None:
        return {"status": "error"}
    if job["input"]["sha256"] != staged["input"]["sha256"]:
        raise DriverError("the job prechecked a different GDS than the one staged")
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


def _diecheck_fields(out: Path, staged: dict, result: dict, bundle: Path, args) -> dict:
    """The die-check record beyond the shared header, ``status`` included.

    The job's summary is trusted only as far as the reports beside it: each
    verdict is read back from ``lvs.json``, ``lvs-open.json`` and ``drc.json``
    and must agree with ``diecheck.json``. A verdict killed before its report
    was complete can use its recorded timeout. The job may also skip the
    control when the compare has no usable report. Either case records a
    ``fail`` regardless of the harness state. ``error`` is a job that left
    no summary (reclaimed or killed at the cap before writing it), or one
    whose report is missing without a recorded timeout or skip.
    """
    job = load_json(out / "diecheck.json")
    reports = (
        ("lvs", "lvs.json", ("status", "mismatch_count")),
        ("open_control", "lvs-open.json", ("status",)),
        ("drc", "drc.json", ("status", "violation_count")),
    )
    # Error records archive the available reports too. Verify each commit
    # before returning for a missing summary or required report.
    raw = {}
    budgets = staged.get("input", {}).get("budget", {})
    for key, filename, _ in reports:
        verdict = job[key] if job is not None else {}
        stage = "lvs" if key == "open_control" else key
        budget = budgets.get(stage, 0)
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
            report = read_interrupted_report(path) if forced_timeout else load_json(path)
        commit = ((report or {}).get("provenance") or {}).get("klt_git_commit")
        if commit and commit != staged["pins"]["klt_last_verified_commit"]:
            raise DriverError(f"{key} report used klt {commit}, which differs from the staged pin")
        raw[key] = report, forced_timeout

    if job is None:
        return {
            "status": "error",
            **({"input": staged["input"]} if staged.get("input") else {}),
        }
    if job["input"]["gds"]["sha256"] != staged["input"]["gds"]["sha256"]:
        raise DriverError("the job checked a different GDS than the one staged")
    if job["input"]["def"]["sha256"] != staged["input"]["def"]["sha256"]:
        raise DriverError("the job read a different DEF than the one staged")
    for key, _, fields in reports:
        verdict = job[key]
        report, forced_timeout = raw[key]
        if report is not None:
            if any(f not in verdict or report.get(f) != verdict[f] for f in fields):
                raise DriverError("diecheck.json disagrees with the reports beside it")
        elif key != "open_control" or staged["input"].get("break"):
            if not forced_timeout and verdict["exit_code"] not in (TIMEOUT_RC, SKIPPED_RC):
                return {"status": "error", **{k: job[k] for k in raw}}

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
    job = load_json(out / "reroute.json")
    if job is None:
        return {"status": "error"}
    artifacts = out / "artifacts"
    named = {entry["path"]: entry for entry in job.get("artifacts") or []}
    if "flow/readout/route.json" not in named or "flow/readout/pnr.report.json" not in named:
        return {"status": "fail" if result["state"] == "done" else "error", **{k: job.get(k) for k in ("route", "exit_codes")}}
    record = load_json(artifacts / "flow/readout/route.json") or {}
    shipped = {path: records.sha256_file(artifacts / path) for path in named}
    agreed = (
        all(shipped[path] == entry["sha256"] for path, entry in named.items())
        and record.get("sha256", {}).get("rtl/cryo_char_ctrl.gl.v") == staged["input"]["netlist"]["sha256"]
        and record.get("sha256", {}).get("flow/request-par.json") == staged["input"]["request"]["sha256"]
        and {k: record.get("sha256", {}).get(k) for k in ("flow/readout/cryo_char_ctrl.gds", "flow/readout/cryo_char_ctrl.def", "flow/readout/cryo_char_ctrl.asbuilt.v")}
        == {k: named.get(k, {}).get("sha256") for k in ("flow/readout/cryo_char_ctrl.gds", "flow/readout/cryo_char_ctrl.def", "flow/readout/cryo_char_ctrl.asbuilt.v")}
        and (job.get("controller_integration") or {}).get("openroad_binary") is not None
        and job["route"]["openroad_matches_pin"]
    )
    if not agreed:
        raise DriverError("reroute.json disagrees with the artifacts beside it, or routed another netlist or OpenROAD")
    passed = job.get("pass") is True and result["ok"]
    return {
        "status": "pass" if passed else ("fail" if result["state"] == "done" else "error"),
        "input": staged["input"],
        **{key: job.get(key) for key in ("route", "drc", "lvs", "erc", "extraction", "timing", "controller_integration", "exit_codes", "artifacts")},
        "openroad_version": (out / "openroad-version.txt").read_text().strip() if (out / "openroad-version.txt").is_file() else None,
        "wall_seconds": job.get("wall_seconds"),
        "image": job.get("image"),
    }


_FIELDS = {"build": _build_fields, "precheck": _precheck_fields, "diecheck": _diecheck_fields, "reroute": _reroute_fields}


def _die_from_build(record: dict) -> None:
    """``--as-die``: ``die.json`` names the GDS this record built."""
    if record["status"] != "pass":
        return
    if "artifact" not in record:
        raise DriverError(
            "--as-die needs the GDS in the artifact store: drop --no-artifact"
        )
    previous = load_json(DIE, {}) or {}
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
    say(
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
    die = load_json(DIE)
    if not die:
        raise DriverError("there is no layout/die.json to point at this record")
    if die["gds"]["sha256"] != record["input"]["sha256"]:
        raise DriverError(
            "the die in layout/die.json is not the GDS this record prechecked"
        )
    die["precheck_record"] = record["record_id"]
    DIE.write_text(json.dumps(die, indent=2) + "\n")
    say(f"layout/die.json names precheck {record['record_id']}")


def _die_diechecked_by(record: dict) -> None:
    """``--is-die``: ``die.json`` names this record as the die's die check.

    A die check that did not pass is recorded, not pointed at (issue #159):
    the gate reads ``die.json``, so naming failing evidence would only move
    the failure from the driver to CI.
    """
    if record["status"] != "pass":
        raise DriverError(
            f"--is-die needs a passing die check, and {record['record_id']} is "
            f"status {record['status']}: a failing die check is recorded, not "
            "pointed at. Fix the findings and re-run layout/diecheck/run.sh, "
            "then --is-die the record that passes"
        )
    die = load_json(DIE)
    if not die:
        raise DriverError("there is no layout/die.json to point at this record")
    if die["gds"]["sha256"] != record["input"]["gds"]["sha256"]:
        raise DriverError(
            "the die in layout/die.json is not the GDS this record checked"
        )
    die["diecheck_record"] = record["record_id"]
    DIE.write_text(json.dumps(die, indent=2) + "\n")
    say(f"layout/die.json names die check {record['record_id']}")


_POINT_DIE = {
    "build": _die_from_build,
    "precheck": _die_prechecked_by,
    "diecheck": _die_diechecked_by,
}


def pins_at(commit: str) -> dict:
    """Read the job's pin blob and validate it with the collector's schema."""
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise DriverError("the collected job must name a full commit SHA")
    source = f"{commit}:layout/{toolchain_pin.PINS_FILENAME}"
    return toolchain_pin.parse(git_bytes("cat-file", "blob", source), source, historical=True)


def _optional_shard_object(path: Path) -> dict:
    """An interrupted job can leave partial JSON. Its raw bytes are still evidence."""
    try:
        obj = load_json(path)
    except DriverError:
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
    run = load_json(shard / "run.json", {}) or {}
    status = load_json(shard / "status.json", {}) or {}
    commit = run.get("commit")
    tarball = (run.get("input_sha256") or {}).get("source_tarball")
    if not commit or not tarball:
        raise DriverError(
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
        job = load_json(shard / "files" / STAGES[stage]["output"] / "precheck.json")
        if job:
            staged["input"] = {
                "label": Path(job["input"]["name"]).stem,
                "sha256": job["input"]["sha256"],
                "bytes": job["input"]["bytes"],
            }
    elif stage == "diecheck":
        out_dir = shard / "files" / STAGES[stage]["output"]
        job = load_json(out_dir / "diecheck.json")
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
        job = load_json(shard / "files" / STAGES[stage]["output"] / "reroute.json")
        if job:
            route = shard / "files" / STAGES[stage]["output"] / "artifacts/flow/readout/route.json"
            bound = (load_json(route) or {}).get("sha256") or {}
            staged["input"] = {
                "netlist": {"name": "cryo_char_ctrl.gl.v", "sha256": bound.get("rtl/cryo_char_ctrl.gl.v")},
                "request": {"name": "request-par.json", "sha256": bound.get("flow/request-par.json")},
            }
    elif stage == "build":
        job = load_json(shard / "files" / STAGES[stage]["output"] / "build.json")
        if job and "north_analog_patch_sha256" in job:
            staged["pad_plan"] = "north-analog"
    return staged


def staged_group(group: str, stage: str, shard: Path | None = None) -> dict:
    path = RUNS_DIR / f"{group}.submit.json"
    staged = load_json(path)
    if not staged and shard is not None:
        staged = recovered_submit_record(group, stage, shard)
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(staged, indent=2, sort_keys=True) + "\n")
        say(
            f"recovered {path.name} from {shard.name}: group {group} was "
            "submitted from another checkout"
        )
        return staged
    if not staged or staged.get("group") != group or staged.get("stage") != stage:
        raise DriverError(
            f"no {stage} submit record for group {group} under {RUNS_DIR}"
        )
    return staged


def cmd_record(args: argparse.Namespace) -> int:
    """Verify one collected shard and write its record once, driven by
    ``STAGES[stage]``. A fill that fails leaves no half-record behind."""
    stage = args.stage
    spec = STAGES[stage]
    shard = Path(args.shard).resolve()
    group = args.group or shard.parent.name
    staged = staged_group(group, stage, shard)
    result = shard_result(shard)
    out = shard / "files" / spec["output"]

    def fill(bundle: Path) -> dict:
        record = {
            "schema": spec["schema"],
            "record_id": bundle.name,
            "created_utc": now().isoformat(),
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
    rid = records.record_id(now(), staged["commit"][:7], label)
    bundle = records.reserve(spec["records"], rid)
    try:
        record = fill(bundle)
        record["evidence"] = records.evidence(bundle)
        path = records.write_record(bundle, record)
    except BaseException:
        shutil.rmtree(bundle)
        raise
    say(f"wrote {path}: status {record['status']}")
    if spec["die"] and getattr(args, spec["die"]):
        _POINT_DIE[stage](record)
    return 0 if record["status"] == "pass" else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="layout.spot", description=__doc__.split("\n\n")[0]
    )
    sub = parser.add_subparsers(dest="stage", required=True)
    for stage in STAGES:
        stage_p = sub.add_parser(stage)
        stage_sub = stage_p.add_subparsers(dest="action", required=True)
        stage_sub.add_parser(
            "check", help="validate the pins and the pinned klt commands"
        )
        submit_p = stage_sub.add_parser(
            "submit", help="stage one tarball and launch it"
        )
        submit_p.add_argument("--group", default="")
        submit_p.add_argument(
            "--dry-run",
            action="store_true",
            help="stage the tarball only: touch no AWS, launch nothing",
        )
        submit_p.add_argument(
            "--timeout",
            type=int,
            default=0,
            help="per-job cap in seconds (default: the image profile's)",
        )
        submit_p.add_argument(
            "--on-demand",
            action="store_true",
            help="launch on on-demand capacity: for a job Spot reclaimed, or "
            "one that cannot be sharded to fit between reclaims",
        )
        if stage == "build":
            build_variant = submit_p.add_mutually_exclusive_group()
            build_variant.add_argument("--north-analog", action="store_true",
                                       help="replace seven north digital pads with analog pads")
            build_variant.add_argument(
                "--probe", action="store_true", help="stop after the bootstrap"
            )
        submit_p.add_argument(
            "--wait",
            type=int,
            default=0,
            help="poll this many seconds after launch instead of returning",
        )
        if stage == "precheck":
            submit_p.add_argument("--gds", required=True)
            submit_p.add_argument("--label", required=True)
            submit_p.add_argument("--cob", action="store_true")
            submit_p.add_argument("--id", default="FFFFFFFF")
            submit_p.add_argument("--threads", default="")
            submit_p.add_argument("--workers", default="")
        if stage == "diecheck":
            submit_p.add_argument("--gds", required=True)
            submit_p.add_argument("--def", dest="def_file", required=True)
            submit_p.add_argument("--label", required=True)
            submit_p.add_argument(
                "--break",
                dest="break_pin",
                default="",
                metavar="INST.PIN",
                help="open this pin in the netlist copy: the negative control",
            )
            submit_p.add_argument(
                "--budget",
                default="",
                metavar="lvs=SECONDS,drc=SECONDS",
                help="kill a verdict that outlives its wall time and record it as a "
                "timeout, so the job ends with its evidence instead of at the cap",
            )
        collect_p = stage_sub.add_parser(
            "collect", help="wait for the group and collect it"
        )
        collect_p.add_argument("group")
        collect_p.add_argument("--wait", type=int, default=540)
        record_p = stage_sub.add_parser(
            "record", help="verify a collected shard, write one record"
        )
        record_p.add_argument("shard")
        record_p.add_argument("--group", default="")
        if stage == "build":
            record_p.add_argument("--label", help="defaults to the submitted pad plan or template")
            record_p.add_argument("--no-artifact", action="store_true")
            record_p.add_argument("--as-die", action="store_true")
        elif stage in ("precheck", "diecheck"):
            record_p.add_argument("--is-die", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.action == "check":
            return toolchain_pin.main(["--check"])
        if args.action == "submit":
            return cmd_submit(args.stage, args)
        if args.action == "collect":
            return cmd_collect(args)
        if args.action == "record":
            return cmd_record(args)
    except (
        DriverError,
        records.RecordExists,
        toolchain_pin.PinError,
        ValueError,
        OSError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 2


if __name__ == "__main__":
    sys.exit(main())
