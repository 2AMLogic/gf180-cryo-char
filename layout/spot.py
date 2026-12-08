"""Submit, collect and record the layout/ Spot jobs (issues #4, #91, #93, #123, #405).

Six heavy runs live here. All run on the Spot batch fleet as ``repo-script``
jobs on the heavy image, never on the submitting host:

  build      the pinned wafer.space template -> chip_top.gds  (layout/build.sh)
  precheck   the pinned wafer.space precheck on one GDS        (layout/precheck/run.sh)
  diecheck   die-level LVS and DRC on one GDS and its DEF      (layout/diecheck/run.sh)
  reroute    the readout macro's route and its verification    (layout/reroute/run.sh)
  fill       the template's GF180D dummy fill on one GDS       (layout/fill.sh)
  blockcheck pad-free block: its fill, then LVS and DRC        (layout/blockcheck/run.sh)

Each is driven in separate steps so no single command outlives a shell:

  <runner> --check             validate the pins and the pinned klt commands
  <runner> submit [...]        stage one tarball and launch it
  <runner> collect <group>     wait for the group and pull its outputs back
  <runner> record <shard dir>  verify what came back, write one append-only record
  <runner> is-die <record id>  point layout/die.json at a record committed earlier

The tarball is ``git archive`` of a committed HEAD plus the upstream trees at
their pinned commits (``layout/vendor/``) and, for a precheck, the GDS under
test (``layout/precheck/in/``); a die check stages its GDS and the DEF it was
routed from under ``layout/diecheck/in/``; a re-route stages the MIM abstract
the five-macro floorplan reads (``layout/reroute/in/``) and archives the
``flow/`` and ``rtl/`` trees the route replays, not only ``layout/``; a fill
stages the GDS it fills under ``layout/fill/in/``. Scratch never enters git:
it all lives under ``layout/_work/``.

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
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from layout import records, toolchain_pin

LAYOUT_DIR = Path(__file__).resolve().parent
REPO_ROOT = LAYOUT_DIR.parent
WORK_DIR = LAYOUT_DIR / "_work"
RUNS_DIR = WORK_DIR / "runs"
REPO_SLUG = "2AMLogic/gf180-cryo-char"
ISSUE = "4"
CAPACITY_WAIT = "600"
HEAVY_TIMEOUT_S = 7200
DIECHECK_KILL_GRACE_S = 60  # timeout -k in layout/jobs/diecheck.sh
# Every budgeted call of a die check: one per LVS compare (a second for the
# open control) and one per deck invocation.
DIECHECK_CALLS = ("lvs", "drc", "density", "antenna", "cup")
# A pad-free block runs no CUP deck: it has no pad cells to census (#405).
BLOCKCHECK_CALLS = ("lvs", "drc", "density", "antenna")
SUBMITTER = Path(
    os.environ.get("REPO_SCRIPT_SUBMIT")
    or Path.home() / "GitHub/2am/infra/aws/repo-script-submit.py"
)
VENDOR = "layout/vendor"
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
            "drc-density.categories.txt",
            "drc-density.json",
            "drc-antenna.categories.txt",
            "drc-antenna.json",
            "drc-cup.categories.txt",
            "drc-cup.json",
            "cup-census.json",
            "tools.json",
            "phases.txt",
        ),
        "die": "is_die",
    },
    "blockcheck": {
        "script": "layout/jobs/diecheck.sh",
        "output": "diecheck/out",
        "records": LAYOUT_DIR / "block" / "records",
        "schema": records.SCHEMA_BLOCKCHECK,
        "upstream": "precheck",
        "label": "blockcheck",
        # The job fills the stream and reads the fill back with the stream
        # builder's own readback, so that one flow script travels too.
        "paths": ("layout", "flow/shuttle-stream/check_fill.py"),
        "clean": ("layout", "verification", "flow/shuttle-stream/check_fill.py"),
        "evidence": (
            "console.log",
            "blockcheck.json",
            "pins.json",
            "cryo_char_block.spice",
            "lvs.req.json",
            "lvs.json",
            "cryo_char_block.open.spice",
            "lvs-open.req.json",
            "lvs-open.json",
            "lvs.check.json",
            "lvs-open.check.json",
            "drc.categories.txt",
            "drc.json",
            "drc-density.categories.txt",
            "drc-density.json",
            "drc-antenna.categories.txt",
            "drc-antenna.json",
            "fill.sha256",
            "fill-readback.json",
            "tools.json",
            "phases.txt",
        ),
        "die": None,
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
    "fill": {
        "script": "layout/jobs/fill.sh",
        "output": "fill/out",
        "records": LAYOUT_DIR / "build" / "records",
        "schema": records.SCHEMA_FILL_BUILD,
        "upstream": "template",
        "issue": "93",
        "label": "fill",
        "evidence": (
            "console.log",
            "tools.json",
            "phases.txt",
            "input.sha256",
            "output.sha256",
            "fill-scripts.sha256",
        ),
        "die": "as_die",
    },
}
# The stages whose record ``record --is-die`` / ``is-die`` points the die at.
IS_DIE_STAGES = tuple(stage for stage, spec in STAGES.items() if spec["die"] == "is_die")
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
    (archive name -> path or bytes), gzipped to ``dest``; returns its sha256."""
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
            for name, source in extra.items():
                if isinstance(source, bytes):
                    member = tarfile.TarInfo(name)
                    member.size = len(source)
                    tar.addfile(member, io.BytesIO(source))
                else:
                    tar.add(source, arcname=name)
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


def _stage_fill(args, extra: dict, staged: dict) -> list[str]:
    """Stage the GDS the job fills; the job's args.

    The GDS goes under ``layout/fill/in/<label>.gds``, named for the label
    the record will carry, and is pinned in the submit record by sha256: the
    job's own ``input.sha256`` has to name it back before a record is
    written. The label is checked here, where a bad one costs nothing: at
    ``record`` it would cost the run.
    """
    gds = Path(args.gds).resolve()
    if not gds.is_file():
        raise DriverError(f"no GDS at {gds}")
    if not records.LABEL_RE.fullmatch(args.label):
        raise DriverError(f"--label {args.label!r} must match {records.LABEL_RE.pattern}")
    name = f"layout/fill/in/{args.label}{gds.suffix}"
    extra[name] = gds
    staged["input"] = {
        "label": args.label,
        "name": Path(name).name,
        "sha256": records.sha256_file(gds),
        "bytes": gds.stat().st_size,
    }
    return [name, STAGES["fill"]["output"]]


def parse_budget(spec: str, calls: tuple[str, ...] = DIECHECK_CALLS) -> dict[str, int]:
    """``lvs=SECONDS,drc=SECONDS,...`` as ``{"lvs": ..., "drc": ...}`` for the
    stages named in ``calls``; empty is ``{}`` (no verdict bounded)."""
    budget: dict[str, int] = {}
    for item in filter(None, (part.strip() for part in spec.split(","))):
        stage, _, seconds = item.partition("=")
        if stage not in calls or not seconds.isdigit() or int(seconds) < 1:
            raise DriverError(
                "--budget wants " + "/".join(f"{name}=SECONDS" for name in calls[:-1])
                + f" and/or {calls[-1]}=SECONDS, got {item!r}"
            )
        budget[stage] = int(seconds)
    return budget


def _stage_diecheck(args, extra: dict, staged: dict, stage: str = "diecheck") -> list[str]:
    """Stage the GDS and the DEF it was routed from; the job's args.

    Both go under ``layout/<stage>/in/<label>.*``, named for the label the
    record will carry, so a collected shard says which die or block it
    checked. The DEF is the wiring source of the reference netlist and is
    pinned in the submit record by its own sha256. Each ``--budget`` bounds
    one call's wall time in the job (``lvs``: each compare) and is pinned the
    same way. A block check (``blockcheck``) also names the block's top cell
    and the pin groups the reference joins, both read from the archived tree.
    """
    block = stage == "blockcheck"
    calls_allowed = BLOCKCHECK_CALLS if block else DIECHECK_CALLS
    gds, routed = Path(args.gds).resolve(), Path(args.def_file).resolve()
    budget = parse_budget(args.budget, calls_allowed)
    calls = ("lvs", *calls_allowed) if args.break_pin else calls_allowed
    required = sum(
        budget[stage_] + DIECHECK_KILL_GRACE_S for stage_ in calls if stage_ in budget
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
        "gds": f"layout/{stage}/in/{args.label}{gds.suffix}",
        "def": f"layout/{stage}/in/{args.label}.def",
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
    job_args = [names["gds"], STAGES[stage]["output"], names["def"]]
    for stage_ in calls_allowed:
        if stage_ in budget:
            job_args += ["--budget", f"{stage_}={budget[stage_]}"]
    staged["input"]["budget"] = budget
    if args.break_pin:
        instance, _, pin = args.break_pin.rpartition(".")
        if not instance or not pin:
            raise DriverError("--break wants INST.PIN")
        job_args += ["--break", args.break_pin]
        staged["input"]["break"] = args.break_pin
    if block:
        hierarchy = subprocess.run(
            ["klt", "cells", "--top", "--format", "json", str(gds)], capture_output=True, text=True
        )
        if hierarchy.returncode:
            raise DriverError(f"cannot read the block GDS: {hierarchy.stderr.strip()}")
        tops = [cell["name"] for cell in json.loads(hierarchy.stdout)["cells"]]
        if tops != [args.top]:
            raise DriverError(f"expected {args.top} as the only GDS top cell, found {tops}")
        join = (REPO_ROOT / args.join).resolve()
        if not join.is_relative_to(REPO_ROOT) or not join.is_file():
            raise DriverError("--join must name a committed file in this repository")
        relative = join.relative_to(REPO_ROOT).as_posix()
        groups = git_bytes("cat-file", "blob", f"{staged['commit']}:{relative}")
        if groups != join.read_bytes():
            raise DriverError(f"uncommitted pin groups at {relative}")
        archive_name = "layout/blockcheck/in/pin-groups.json"
        extra[archive_name] = groups
        job_args += ["--top", args.top, "--join", archive_name]
        staged["input"]["top"] = args.top
        staged["input"]["join"] = {"name": relative, "sha256": hashlib.sha256(groups).hexdigest()}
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
    elif stage in ("diecheck", "blockcheck"):
        job_args = _stage_diecheck(args, extra, staged, stage)
    elif stage == "fill":
        job_args = _stage_fill(args, extra, staged)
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
        if stage in ("diecheck", "blockcheck"):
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
                metavar="STAGE=SECONDS",
                help="kill a call that outlives its wall time (lvs, drc, density, "
                "antenna, cup) and record it as a timeout, so the job ends with "
                "its evidence instead of at the cap",
            )
        if stage == "blockcheck":
            submit_p.add_argument("--top", required=True, choices=("cryo_char_block",), help="the block's top cell")
            submit_p.add_argument(
                "--join",
                default="layout/block/pin-groups.json",
                help="the committed pin groups the reference joins (relative to the root)",
            )
        if stage == "fill":
            submit_p.add_argument("--gds", required=True, help="the unfilled stream")
            submit_p.add_argument("--label", required=True)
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
        elif stage == "fill":
            record_p.add_argument("--label", help="defaults to the submitted label")
            record_p.add_argument("--no-artifact", action="store_true")
            record_p.add_argument("--as-die", action="store_true")
            record_p.add_argument(
                "--unfilled",
                required=True,
                help="the GDS the job filled, for the fill readback",
            )
            record_p.add_argument(
                "--stored",
                default="",
                help="a stored stream the job reproduced in geometry (its precheck "
                "and die check name its bytes): it becomes the record's GDS",
            )
        elif stage in IS_DIE_STAGES:
            record_p.add_argument("--is-die", action="store_true")
            is_die_p = stage_sub.add_parser(
                "is-die",
                help="point layout/die.json at a record committed earlier",
            )
            is_die_p.add_argument("record_id")
        elif stage == "blockcheck":
            record_p.add_argument("--no-artifact", action="store_true")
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
            from layout import spot_record

            return spot_record.cmd_record(args)
        if args.action == "is-die":
            from layout import spot_record

            return spot_record.cmd_is_die(args)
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
    # Register __main__ as layout.spot so lazy `from layout import spot_record`
    # shares DriverError and module globals when run via `python3 -m layout.spot`.
    sys.modules.setdefault("layout.spot", sys.modules[__name__])
    sys.exit(main())
