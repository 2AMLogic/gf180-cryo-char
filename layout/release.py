"""The tape-out delivery: precheck-clean GDS, SHA-256 and log, tagged (issue #4).

Decision 0001's T5 row reads "Deliver precheck-clean GDS, SHA-256 and log by
December 16 to the slot holder", verified against "the final tagged commit".
This module is both halves, and neither touches the fleet or the forge:

    layout/release.sh check
    layout/release.sh stage --tag TAG -o DIR [--gds FILE] [--allow-empty-template]
    layout/release.sh verify --at REV DIR

``check`` reads the die ``layout/die.json`` names and says whether it may be
released. It holds the die to what CI holds it to (``CommittedLayoutTests`` in
``verification/test_layout_toolchain.py``) and to what a publication adds: a
record it attaches must be intact and of its record schema, the artifact entry
``die.json`` names must hold the die's own bytes, and a passing precheck must
report zero error counts. A die check clears the die as CI's gate needs one:
every deck selection clean and asserted, and the CUP census held under the
deck selections and the census pin ``toolchain.json`` holds now. The empty
wafer.space template is not released unless ``--allow-empty-template`` says so.

``stage`` assembles the delivery for HEAD in a new or empty directory: the
GDS, its SHA-256 file and every record ``die.json`` names as a tarball, with
``release.json`` and ``release.md`` beside them. Everything but the GDS is
derived from the commit and the tag alone, so two stagings of one commit
differ at most in how a record tarball is compressed. It publishes nothing; it
prints the ``gh`` commands that do.

``verify`` re-derives the delivery from a commit and refuses any file in a
directory that differs from it, so it reads a staged directory and a
downloaded release alike.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from layout import records, spot, toolchain_pin

LAYOUT_DIR = Path(__file__).resolve().parent
SCHEMA = "gf180-cryo-char.layout.release/1"
DIE_SCHEMA = "gf180-cryo-char.layout.die/1"
MANIFEST = "artifacts.json"
MANIFEST_REF = f"layout/{MANIFEST}"
RELEASE_JSON = "release.json"
RELEASE_MD = "release.md"
RECORD_SCHEMAS = {
    "build": records.SCHEMA_BUILD,
    "precheck": records.SCHEMA_PRECHECK,
    "diecheck": records.SCHEMA_DIECHECK,
}
# The schemas a committed record of a stage may carry. A die's build record is
# the template build's, or a filled stream's (issue #93): a die the template
# build never produced.
RECORD_SCHEMA_OPTIONS = {
    "build": (records.SCHEMA_BUILD, records.SCHEMA_FILL_BUILD),
    "precheck": (records.SCHEMA_PRECHECK,),
    "diecheck": (records.SCHEMA_DIECHECK,),
}
RESERVED_TAGS = ("layout-latest",)
TAG_RE = re.compile(r"(?!.*\.\.)[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
REV_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/^~:@{}-]*\Z")
FILE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*\Z")
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
ALLOW = "--allow-empty-template"
ALLOW_HELP = (
    "release the empty wafer.space template too, as layout/die.json names it; "
    "the default refuses it because that die is the upstream example core"
)

_METRIC_LABELS = {
    "klayout__drc_error__count": "KLayout DRC errors",
    "klayout__antenna_error__count": "KLayout antenna errors",
    "klayout__density_error__count": "KLayout density errors",
    "klayout__zero_area_polygons__count": "KLayout zero-area polygons",
    "magic__drc_error__count": "Magic DRC errors",
}


class ReleaseError(RuntimeError):
    """The release refuses to proceed; ``problems`` says why, all of it."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


def _mapping(value) -> dict:
    return value if isinstance(value, dict) else {}


def _versions(tools) -> dict:
    """A record's tool versions, without where each tool was installed."""
    return {
        key: value for key, value in sorted(_mapping(tools).items()) if key != "paths"
    }


def _load(path: Path, problems: list[str], what: str):
    """``path`` as JSON, or ``None`` after recording why it could not be read."""
    try:
        return json.loads(path.read_text())
    except OSError as exc:
        problems.append(f"{what} cannot be read: {exc.strerror}")
    except ValueError as exc:
        problems.append(f"{what} is not valid JSON: {exc}")
    return None


def build_summary(record: dict) -> dict:
    """What a build record says about the die, without the job that ran it."""
    return {
        "status": record.get("status"),
        "make": record.get("make"),
        "target": record.get("target"),
        "checks": record.get("checks"),
        "tools": _versions(record.get("tools")),
    }


def precheck_summary(record: dict) -> dict:
    """What a precheck record says about its verdict, without the job or image."""
    return {
        "status": record.get("status"),
        "metrics": _mapping(record.get("metrics")),
        "options": record.get("options"),
        "run_tag": record.get("run_tag"),
        "pins": record.get("pins"),
        "tools": _versions(record.get("tools")),
    }


_STAGE_KEYS = (
    "stage",
    "decks",
    "status",
    "clean",
    "asserted",
    "violation_count",
    "categories",
)


def diecheck_summary(record: dict) -> dict:
    """What a die-check record says about its verdicts, without the job or image."""
    drc = _mapping(record.get("drc"))
    census = drc.get("cup_census")
    return {
        "status": record.get("status"),
        "def": _mapping(record.get("input")).get("def"),
        "lvs": {
            key: _mapping(record.get("lvs")).get(key)
            for key in ("status", "error_count")
        },
        "drc": {
            key: drc.get(key)
            for key in ("status", "violation_count", "engine", "provenance", "decks")
        },
        "stages": [
            {key: stage.get(key) for key in _STAGE_KEYS}
            for stage in drc.get("stages") or []
            if isinstance(stage, dict)
        ],
        "cup_census": None
        if census is None
        else {
            key: _mapping(census).get(key)
            for key in ("rule", "pass", "failures", "pin")
        },
        "check": {
            key: _mapping(record.get("check")).get(key)
            for key in ("status", "exit_code")
        },
        "open_control": {
            key: _mapping(record.get("open_control")).get(key)
            for key in ("break", "mismatch_count", "category_error_counts")
        },
    }


def _record(layout: Path, stage: str, named, problems: list[str]):
    """The committed ``stage`` record ``named``: its bundle and its record, or
    ``(None, None)`` after recording why not."""
    if not isinstance(named, str) or not named:
        problems.append(f"layout/die.json names no {stage} record")
        return None, None
    bundle = layout / stage / "records" / named
    what = f"{stage} record {named}"
    if not (bundle / records.RECORD_JSON).is_file():
        problems.append(f"layout/die.json names {what}, which is not committed")
        return None, None
    record = _load(bundle / records.RECORD_JSON, problems, what)
    if not isinstance(record, dict):
        if record is not None:
            problems.append(f"{what} is not a JSON object")
        return None, None
    problems.extend(
        f"{what} is not intact: {why}" for why in records.check_intact(bundle)
    )
    if record.get("schema") not in RECORD_SCHEMA_OPTIONS[stage]:
        problems.append(
            f"{what} has schema {record.get('schema')!r}, not one of "
            f"{RECORD_SCHEMA_OPTIONS[stage]}"
        )
    return bundle, record


def _diechecks_of(layout: Path, sha: str) -> list[tuple[str, dict]]:
    """Every committed die-check record whose GDS is ``sha``, as ``(record
    id, record)``, oldest first."""
    found = []
    for path in sorted((layout / "diecheck" / "records").glob("*/record.json")):
        try:
            record = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        checked = _mapping(_mapping(record.get("input")).get("gds")).get("sha256")
        if checked == sha:
            found.append((path.parent.name, record))
    return found


def _census_problems(pins, rid: str, drc: dict) -> list[str]:
    """Why the CUP census of die-check record ``rid`` does not carry its deck
    the way CI's gate needs: held, under the deck selections and the census
    pin ``layout/toolchain.json`` holds now. ``pins`` is that pin file, or
    ``None`` when it could not be read, which ``assess`` says itself."""
    census = _mapping(drc.get("cup_census"))
    problems = []
    if not census.get("pass"):
        failures = "; ".join(str(why) for why in census.get("failures") or [])
        problems.append(
            f"die-check record {rid}: the CUP census did not hold: {failures}"
        )
    if pins is None:
        return problems
    held = _mapping(pins.get("diecheck"))
    if not held:
        problems.append(
            f"die-check record {rid} ran a CUP census, but layout/toolchain.json holds "
            "no diecheck pins to compare it with"
        )
        return problems
    if census.get("pin") != held.get("cup_census"):
        problems.append(
            f"die-check record {rid} ran under a CUP census pin that has since moved"
        )
    if drc.get("decks") != held.get("decks"):
        problems.append(
            f"die-check record {rid} ran other deck selections than the pin file holds"
        )
    return problems


def _stage_problems(rid: str, drc: dict) -> list[str]:
    """Why the deck selections of die-check record ``rid`` are not each a
    clean, asserted selection with nothing found: the three the CUP census is
    not about."""
    stages = drc.get("stages") or []
    if not isinstance(stages, list):
        return [f"die-check record {rid}: its deck selections are not a list"]
    problems = []
    for index, stage in enumerate(stages[:3]):
        if not isinstance(stage, dict):
            problems.append(
                f"die-check record {rid}: deck selection {index + 1} is not a JSON object"
            )
            continue
        name = f"deck selection {stage.get('stage')}"
        if not (stage.get("clean") is True and stage.get("asserted") is True):
            problems.append(
                f"die-check record {rid}: {name} is not a clean, asserted selection"
            )
        if stage.get("violation_count") != 0:
            problems.append(
                f"die-check record {rid}: {name} reports "
                f"{stage.get('violation_count')} violations"
            )
    return problems


def _diecheck_problems(pins, rid: str, record: dict, sha: str, size: int) -> list[str]:
    """Why die-check record ``rid`` does not clear the die's GDS: what CI's
    gate asserts of the die check ``die.json`` names."""
    problems = []
    if record.get("status") != "pass":
        problems.append(
            f"die-check record {rid} is status {record.get('status')}: a failing die "
            "check is recorded, not released"
        )
    checked = _mapping(_mapping(record.get("input")).get("gds"))
    if checked.get("sha256") != sha:
        problems.append(
            f"die-check record {rid} checked {str(checked.get('sha256'))[:12]}, not "
            f"the die's GDS {sha[:12]}"
        )
    elif checked.get("bytes") != size:
        problems.append(
            f"die-check record {rid} checked {checked.get('bytes')} bytes of the die's "
            f"GDS, which is {size}"
        )
    lvs, drc, replay, control = (
        _mapping(record.get(key)) for key in ("lvs", "drc", "check", "open_control")
    )
    if lvs.get("status") != "match" or lvs.get("error_count") != 0:
        problems.append(
            f"die-check record {rid} reports LVS {lvs.get('status')} with "
            f"{lvs.get('error_count')} errors"
        )
    if drc.get("violation_count") != 0 or drc.get("status") != "clean":
        problems.append(
            f"die-check record {rid} reports DRC {drc.get('status')} with "
            f"{drc.get('violation_count')} violations"
        )
    if replay.get("exit_code") != 0:
        problems.append(
            f"die-check record {rid} was not replayed: klt lvs --check exited "
            f"{replay.get('exit_code')}"
        )
    if not control.get("opened_net_entries"):
        problems.append(
            f"die-check record {rid} has no negative control: opening the pin "
            "mismatched nothing"
        )
    problems.extend(_stage_problems(rid, drc))
    if drc.get("cup_census") is not None:
        problems.extend(_census_problems(pins, rid, drc))
    return problems


def assess(layout: Path, *, allow_empty_template: bool = False) -> dict:
    """Everything the delivery states about the die ``layout/die.json`` names,
    or :class:`ReleaseError` with every reason it may not be released.

    ``layout`` holds ``die.json``, ``artifacts.json``, ``toolchain.json`` and
    the ``<stage>/records/`` trees of one checkout.
    """
    problems: list[str] = []
    die = _load(layout / "die.json", problems, "layout/die.json")
    if not isinstance(die, dict):
        if die is not None:
            problems.append("layout/die.json is not a JSON object")
        raise ReleaseError(problems)
    gds = _mapping(die.get("gds"))
    sha, size, name = gds.get("sha256"), gds.get("bytes"), gds.get("name")
    if die.get("schema") != DIE_SCHEMA:
        problems.append(
            f"layout/die.json has schema {die.get('schema')!r}, not {DIE_SCHEMA}"
        )
    if not (isinstance(sha, str) and SHA256_RE.fullmatch(sha)):
        problems.append(f"layout/die.json names no GDS sha256 (gds.sha256 is {sha!r})")
    if not (isinstance(size, int) and not isinstance(size, bool) and size > 0):
        problems.append(f"layout/die.json names no GDS size (gds.bytes is {size!r})")
    if not (isinstance(name, str) and FILE_RE.fullmatch(name)):
        problems.append(
            f"layout/die.json names no GDS file name (gds.name is {name!r})"
        )
    if problems:
        raise ReleaseError(problems)

    artifact = _mapping(die.get("artifact"))
    entry_name, manifest_name = artifact.get("name"), artifact.get("manifest")
    if manifest_name != MANIFEST_REF:
        problems.append(
            f"layout/die.json names artifact manifest {manifest_name!r}, not "
            f"{MANIFEST_REF}"
        )
    manifest = None
    if manifest_name == MANIFEST_REF:
        manifest = _load(layout / MANIFEST, problems, MANIFEST_REF)
    entries = [
        entry
        for entry in _mapping(manifest).get("entries") or []
        if isinstance(entry, dict) and entry.get("sha256") == sha
    ]
    holding = [entry for entry in entries if entry.get("name") == entry_name]
    if not entries:
        problems.append(
            f"the die's GDS {sha[:12]} is not in layout/{MANIFEST}, so its bytes "
            "cannot be fetched"
        )
    elif not holding:
        problems.append(
            f"layout/die.json names artifact entry {entry_name!r}, which does not "
            f"hold the die's GDS {sha[:12]}; the entry that does is "
            f"{entries[0].get('name')!r}"
        )
    if holding and holding[0].get("size") != size:
        problems.append(
            f"artifact entry {entry_name!r} holds {holding[0].get('size')} bytes, but "
            f"layout/die.json names {size} for the die's GDS"
        )

    try:
        pins = toolchain_pin.load(layout)
    except toolchain_pin.PinError as exc:
        problems.append(str(exc))
        pins = None

    facts: dict = {"records": {}, "bundles": {}}
    bundle, record = _record(layout, "build", die.get("build_record"), problems)
    if record is not None:
        rid = bundle.name
        facts["records"]["build"], facts["bundles"]["build"] = rid, bundle
        facts["build"] = build_summary(record)
        if record.get("status") != "pass":
            problems.append(
                f"build record {rid} is status {record.get('status')}: a build that "
                "did not pass is recorded, not released"
            )
        built = _mapping(record.get("gds"))
        if built.get("sha256") != sha or built.get("bytes") != size:
            problems.append(
                f"build record {rid} built {str(built.get('sha256'))[:12]} of "
                f"{built.get('bytes')} bytes, not the die's GDS {sha[:12]} of "
                f"{size} bytes"
            )

    bundle, record = _record(layout, "precheck", die.get("precheck_record"), problems)
    if record is not None:
        rid = bundle.name
        facts["records"]["precheck"], facts["bundles"]["precheck"] = rid, bundle
        facts["precheck"] = precheck_summary(record)
        if record.get("status") != "pass":
            problems.append(
                f"precheck record {rid} is status {record.get('status')}: a failing "
                "precheck is recorded, not released"
            )
        sent = _mapping(record.get("input"))
        if sent.get("sha256") != sha:
            problems.append(
                f"precheck record {rid} prechecked {str(sent.get('sha256'))[:12]}, "
                f"not the die's GDS {sha[:12]}"
            )
        elif sent.get("bytes") != size:
            problems.append(
                f"precheck record {rid} prechecked {sent.get('bytes')} bytes of the "
                f"die's GDS, which is {size}"
            )
        counts = {
            key: value
            for key, value in _mapping(record.get("metrics")).items()
            if key.endswith("_error__count")
        }
        if not counts:
            problems.append(f"precheck record {rid} reports no error counts")
        for key, value in sorted(counts.items()):
            if value != 0:
                problems.append(f"precheck record {rid} reports {key} = {value}")
        if pins is not None:
            moved = toolchain_pin.moved_precheck_pins(record.get("pins"), pins)
            if moved:
                problems.append(
                    f"precheck record {rid} does not vouch for the die under the pins "
                    f"layout/toolchain.json holds now ({'; '.join(moved)})"
                )

    named = die.get("diecheck_record")
    if named is not None:
        bundle, record = _record(layout, "diecheck", named, problems)
        if record is not None:
            rid = bundle.name
            facts["records"]["diecheck"], facts["bundles"]["diecheck"] = rid, bundle
            facts["diecheck"] = diecheck_summary(record)
            problems.extend(_diecheck_problems(pins, rid, record, sha, size))
    else:
        own = _diechecks_of(layout, sha)
        passing = [rid for rid, rec in own if rec.get("status") == "pass"]
        history = "; ".join(
            f"record {rid} is status {rec.get('status')}" for rid, rec in own
        )
        if passing:
            problems.append(
                f"layout/die.json names no die-check record for {sha[:12]}: {history}. "
                "The die has a passing die check recorded but not pointed at: set "
                f'"diecheck_record" in layout/die.json to {passing[-1]}, the newest '
                "passing record for this GDS"
            )
        elif own:
            problems.append(
                f"layout/die.json names no die-check record for {sha[:12]}: {history}, "
                "so the die has no passing die check"
            )
        elif sha != records.TEMPLATE_DIE_SHA256:
            problems.append(
                f"layout/die.json names no die-check record for populated die "
                f"{sha[:12]} and no committed die-check record checks that GDS (only "
                f"the empty template {records.TEMPLATE_DIE_SHA256[:12]} is exempt)"
            )

    empty = sha == records.TEMPLATE_DIE_SHA256
    if empty and not allow_empty_template:
        problems.append(
            f"layout/die.json names the empty wafer.space template {sha[:12]}: "
            "releasing it would publish the upstream example, not the "
            "characterization die. Promote the populated die first (layout/README.md, "
            f"Keeping `main` precheck-clean), or pass {ALLOW} to release it as it stands"
        )
    if problems:
        raise ReleaseError(problems)
    facts["die"] = {"name": name, "sha256": sha, "bytes": size, "empty_template": empty}
    facts["artifact"] = {"manifest": MANIFEST_REF, "name": entry_name}
    return facts


def _tarball(bundle: Path) -> bytes:
    """``bundle`` as a gzip tarball of its files under the record id, with
    nothing in it that depends on when or where it was packed."""
    raw = io.BytesIO()
    files = sorted(path for path in bundle.rglob("*") if path.is_file())
    with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as compressed:
        with tarfile.open(
            fileobj=compressed, mode="w", format=tarfile.GNU_FORMAT
        ) as tar:
            for path in files:
                info = tarfile.TarInfo(
                    f"{bundle.name}/{path.relative_to(bundle).as_posix()}"
                )
                info.size = path.stat().st_size
                info.mtime = 0
                info.mode = 0o644
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                with open(path, "rb") as handle:
                    tar.addfile(info, handle)
    return raw.getvalue()


def _members(blob: bytes) -> dict[str, dict]:
    """A record tarball's files as ``{name: {sha256, bytes}}``."""
    members: dict[str, dict] = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
            for member in tar:
                if member.name in members:
                    raise ReleaseError(
                        [f"{member.name} appears twice in a record tarball"]
                    )
                if not member.isfile():
                    raise ReleaseError(
                        [f"{member.name} in a record tarball is not a plain file"]
                    )
                stream = tar.extractfile(member)
                data = stream.read() if stream else b""
                members[member.name] = {
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "bytes": len(data),
                }
    except tarfile.TarError as exc:
        raise ReleaseError([f"a record tarball cannot be read: {exc}"]) from exc
    return members


def render(layout: Path, facts: dict, *, tag: str, commit: str) -> dict[str, bytes]:
    """Every file of the delivery except the GDS, as ``{name: bytes}``, from
    the records under ``layout`` that ``facts`` names."""
    die = facts["die"]
    files = {f"{die['name']}.sha256": f"{die['sha256']}  {die['name']}\n".encode()}
    assets = [
        {
            "name": die["name"],
            "kind": "gds",
            "sha256": die["sha256"],
            "bytes": die["bytes"],
        }
    ]
    packed = set()
    for stage, bundle in sorted(facts["bundles"].items()):
        name = f"{stage}-{bundle.name}.tar.gz"
        files[name] = _tarball(bundle)
        packed.add(name)
        members = _members(files[name])
        assets.append(
            {
                "name": name,
                "kind": "record",
                "record": bundle.name,
                "member_bytes": sum(m["bytes"] for m in members.values()),
                "members": [
                    {"path": path, **digest} for path, digest in sorted(members.items())
                ],
            }
        )
    assets += [
        {
            "name": path,
            "kind": "sha256",
            "sha256": hashlib.sha256(blob).hexdigest(),
            "bytes": len(blob),
        }
        for path, blob in sorted(files.items())
        if path not in packed
    ]
    manifest = {
        "schema": SCHEMA,
        "tag": tag,
        "commit": commit,
        "die": die,
        "artifact": facts["artifact"],
        "records": {stage: facts["records"].get(stage) for stage in RECORD_SCHEMAS},
        "build": facts["build"],
        "precheck": facts["precheck"],
        "diecheck": facts.get("diecheck"),
        "assets": assets,
    }
    files[RELEASE_JSON] = (
        json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    ).encode()
    files[RELEASE_MD] = _notes(manifest).encode()
    return files


def _and(names: list[str]) -> str:
    """``a, b and c``: the way prose lists them."""
    return (
        ", ".join(names[:-1]) + " and " + names[-1]
        if len(names) > 1
        else "".join(names)
    )


def _drc_verdict(checked: dict) -> str:
    """The DRC verdict of a die check and what carries it: its deck
    selections, then the CUP census that stands in for the fourth."""
    drc = _mapping(checked.get("drc"))
    said = [f"{drc.get('status')}, {drc.get('violation_count')} violations"]
    stages = checked.get("stages") or []
    if stages:
        said.append(
            _and([str(stage.get("stage")) for stage in stages[:3]])
            + " clean and asserted"
        )
    census = _mapping(checked.get("cup_census"))
    if census:
        held = "held" if census.get("pass") else "did not hold"
        said.append(f"CUP census {held} ({census.get('rule')})")
    return "; ".join(said)


def _notes(manifest: dict) -> str:
    """``release.md``: what the delivery holds and how to verify it."""
    die, ids, precheck = manifest["die"], manifest["records"], manifest["precheck"]
    space = _mapping(_mapping(precheck.get("pins")).get("wafer_space"))

    def pinned(name: str) -> str:
        at = _mapping(space.get(name))
        return f"{at.get('repo')}@{at.get('commit')}"

    pdk = _mapping(space.get("pdk"))
    metrics = _mapping(precheck.get("metrics"))
    tools = _mapping(precheck.get("tools"))
    checked = _mapping(manifest.get("diecheck"))
    lines = [
        f"# {manifest['tag']}",
        "",
        f"The die `layout/die.json` names at commit `{manifest['commit']}`: decision "
        "0001's T5 delivery of a precheck-clean GDS, its SHA-256 and its log (issue "
        "#4) for the gf180mcuD wafer.space slot. This repository does not submit it; "
        "the slot holder does.",
        "",
        f"**GDS**: `{die['name']}`, {die['bytes']:,} bytes, SHA-256 `{die['sha256']}`.",
        "",
    ]
    if die["empty_template"]:
        lines += [
            "> [!WARNING]",
            "> `layout/die.json` names the empty wafer.space template, released on "
            f"`{ALLOW}`: the upstream example core, with no characterization "
            "structure on it.",
            "",
        ]
    lines += ["## Verdicts", "", "| Check | Record | Result |", "|---|---|---|"]
    lines.append(
        f"| wafer.space precheck | `{ids['precheck']}` | {precheck.get('status')}: "
        + ", ".join(
            f"{_METRIC_LABELS.get(key, key)} {value}"
            for key, value in sorted(metrics.items())
        )
        + " |"
    )
    if checked:
        lvs, control = (_mapping(checked.get(key)) for key in ("lvs", "open_control"))
        lines.append(
            f"| die-level LVS | `{ids['diecheck']}` | {lvs.get('status')}, "
            f"{lvs.get('error_count')} errors; opening `{control.get('break')}` "
            f"mismatched {control.get('mismatch_count')} entries |"
        )
        lines.append(f"| native DRC | `{ids['diecheck']}` | {_drc_verdict(checked)} |")
    else:
        lines.append(
            "| die check | none | the empty template is the one die released without "
            "a die check |"
        )
    lines += [
        "",
        "## The toolchain the precheck ran under",
        "",
        f"- precheck {pinned('precheck')}",
        f"- PDK {pdk.get('name')}, open_pdks `{pdk.get('open_pdks_commit')}`",
        f"- template {pinned('template')}",
        *(f"- {tool}: {version}" for tool, version in sorted(tools.items())),
        "",
        "## Files",
        "",
        "| File | Kind | Bytes | SHA-256, or files |",
        "|---|---|---:|---|",
    ]
    for asset in manifest["assets"]:
        digest = (
            f"`{asset['sha256']}`"
            if "sha256" in asset
            else f"{len(asset['members'])} files"
        )
        size = (
            f"{asset['member_bytes']:,} unpacked"
            if asset["kind"] == "record"
            else f"{asset['bytes']:,}"
        )
        lines.append(f"| `{asset['name']}` | {asset['kind']} | {size} | {digest} |")
    lines += [
        "",
        "`release.json` lists every record tarball's files by SHA-256, and "
        "`release.md` is rendered from it.",
        "",
        "## Verify this delivery",
        "",
        "```",
        f"sha256sum -c {die['name']}.sha256",
        f"layout/release.sh verify --at {manifest['tag']} <downloaded directory>",
        "```",
        "",
        "`verify` re-derives every file from the tagged commit and refuses any "
        "that differ.",
        "",
    ]
    return "\n".join(lines)


def describe(facts: dict) -> list[str]:
    """``check``'s account of a releasable die, one line per record."""
    die, ids = facts["die"], facts["records"]
    counts = _mapping(facts["precheck"].get("metrics"))
    lines = [
        f"die {die['name']} {die['sha256']} ({die['bytes']:,} bytes)"
        + (", the empty wafer.space template" if die["empty_template"] else ""),
        f"build {ids['build']}: {facts['build']['status']}",
        f"precheck {ids['precheck']}: {facts['precheck']['status']}, "
        + ", ".join(
            f"{_METRIC_LABELS.get(key, key)} {value}"
            for key, value in sorted(counts.items())
        ),
    ]
    if ids.get("diecheck"):
        checked = facts["diecheck"]
        lines.append(
            f"die check {ids['diecheck']}: {checked['status']}, LVS "
            f"{checked['lvs']['status']} with {checked['lvs']['error_count']} errors, "
            f"{_drc_verdict(checked)}"
        )
    else:
        lines.append(
            "die check: none named; the empty template is the one die released "
            "without one"
        )
    return lines


def committed_head(repo_root: Path) -> str:
    """HEAD's full sha, after refusing a tree with uncommitted ``layout/`` changes."""
    if not (repo_root / ".git").exists():
        raise ReleaseError(
            [
                f"{repo_root} is not a git checkout: a delivery is staged for a tagged commit"
            ]
        )
    try:
        dirty = spot.git("status", "--porcelain", "--", "layout", cwd=repo_root)
        head = spot.git("rev-parse", "HEAD", cwd=repo_root)
    except spot.DriverError as exc:
        raise ReleaseError([str(exc)]) from exc
    if dirty.strip():
        raise ReleaseError(
            [
                "layout/ has uncommitted changes: the delivery names the committed "
                "evidence, so commit first"
            ]
        )
    return head


def _tag_problems(tag: str, repo_root: Path) -> list[str]:
    """Why ``tag`` cannot be the tag of a delivery staged from ``repo_root``."""
    if not (isinstance(tag, str) and TAG_RE.fullmatch(tag)):
        return [
            f"{tag!r} is not a tag name: letters, digits, '.', '_' and '-', starting "
            "with a letter or a digit"
        ]
    problems = []
    if tag in RESERVED_TAGS:
        problems.append(
            f"{tag} is the rolling layout-preview release's tag "
            "(.github/workflows/layout-preview.yml); a tape-out delivery takes its own"
        )
    if not (repo_root / ".git").exists():
        return problems
    try:
        if spot.git("tag", "--list", tag, cwd=repo_root).strip():
            problems.append(
                f"tag {tag} already exists: gh releases at an existing tag's commit "
                "whatever --target says, so a delivery is staged for a new tag"
            )
    except spot.DriverError as exc:
        problems.append(str(exc))
    return problems


def _artifact_get(repo_root: Path, ref: str, dest: Path) -> None:
    """``klt artifact get REF -o dest``: the store writes only bytes that
    re-hash to the manifest's digest."""
    try:
        result = subprocess.run(
            ["klt", "artifact", "get", ref, "-o", str(dest)],
            cwd=repo_root,
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        raise ReleaseError(
            [f"klt cannot be run ({exc}): fetch the GDS yourself and pass --gds FILE"]
        ) from exc
    if result.returncode != 0 or not dest.is_file():
        raise ReleaseError(
            [
                f"klt artifact get {ref} exited {result.returncode} and wrote "
                f"{dest.name if dest.is_file() else 'nothing'}: "
                f"{(result.stderr or result.stdout).strip() or 'no output'}"
            ]
        )


def stage(
    layout: Path,
    out: Path,
    *,
    tag: str,
    gds: Path | None = None,
    allow_empty_template: bool = False,
) -> dict:
    """Assemble in ``out``, new or empty, the delivery of HEAD's die for
    ``tag`` and return the ``release.json`` written. ``gds`` is the die's
    bytes already fetched; without it they come from the artifact store
    through ``klt``. A refused stage leaves ``out`` as it found it."""
    layout, out = Path(layout).resolve(), Path(out).absolute()
    problems = _tag_problems(tag, layout.parent)
    if problems:
        raise ReleaseError(problems)
    facts = assess(layout, allow_empty_template=allow_empty_template)
    die = facts["die"]
    if gds is not None:
        gds = Path(gds)
        if not gds.is_file():
            raise ReleaseError([f"{gds} is not a file; nothing was staged"])
        digest, size = records.sha256_file(gds), gds.stat().st_size
        if digest != die["sha256"] or size != die["bytes"]:
            raise ReleaseError(
                [
                    f"{gds} is not the die's GDS {die['sha256'][:12]} of "
                    f"{die['bytes']} bytes: it holds {digest[:12]} in {size} bytes; "
                    "nothing was staged"
                ]
            )
    commit = committed_head(layout.parent)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ReleaseError(
            [
                f"{out} already holds something: a delivery is staged into a new or "
                "an empty directory, never over an earlier one"
            ]
        )
    fresh = None if out.exists() else out
    while fresh is not None and not fresh.parent.exists():
        fresh = fresh.parent
    out.mkdir(parents=True, exist_ok=True)
    try:
        dest = out / die["name"]
        if gds is None:
            _artifact_get(
                layout.parent,
                f"{facts['artifact']['manifest']}#{facts['artifact']['name']}",
                dest,
            )
        else:
            shutil.copyfile(gds, dest)
        digest, size = records.sha256_file(dest), dest.stat().st_size
        if digest != die["sha256"] or size != die["bytes"]:
            raise ReleaseError(
                [
                    f"what was fetched into {dest.name} is not the die's GDS "
                    f"{die['sha256'][:12]} of {die['bytes']} bytes: it holds "
                    f"{digest[:12]} in {size} bytes; nothing was staged"
                ]
            )
        files = render(layout, facts, tag=tag, commit=commit)
        for name, blob in sorted(files.items()):
            (out / name).write_bytes(blob)
        verify(layout, out, at=commit)
    except BaseException:
        if fresh is None:
            for path in out.iterdir():
                path.unlink()
        else:
            shutil.rmtree(fresh, ignore_errors=True)
        raise
    return json.loads((out / RELEASE_JSON).read_text())


def _tagged_layout(repo_root: Path, commit: str, into: Path) -> Path:
    """Materialise from ``commit`` the ``layout/`` files a delivery is derived
    from: the pointer, the artifact manifest, the pins, the records the
    pointer names and every die-check record."""
    try:
        die = json.loads(
            spot.git_bytes("show", f"{commit}:layout/die.json", cwd=repo_root)
        )
        listed = set(
            spot.git(
                "ls-tree", "-r", "--name-only", commit, "--", "layout", cwd=repo_root
            ).splitlines()
        )
    except (spot.DriverError, ValueError) as exc:
        raise ReleaseError(
            [f"commit {commit} holds no readable layout/die.json: {exc}"]
        ) from exc
    named = [
        f"layout/{stage}/records/{_mapping(die).get(stage + '_record')}"
        for stage in RECORD_SCHEMAS
        if isinstance(_mapping(die).get(stage + "_record"), str)
    ]
    paths = [
        path
        for path in ("layout/die.json", MANIFEST_REF, "layout/toolchain.json")
        if path in listed
    ]
    paths += [
        path for path in named if any(entry.startswith(path + "/") for entry in listed)
    ]
    paths += [
        path
        for path in listed
        if path.startswith("layout/diecheck/records/") and path.endswith("/record.json")
    ]
    try:
        blob = spot.git_bytes("archive", commit, *sorted(paths), cwd=repo_root)
    except spot.DriverError as exc:
        raise ReleaseError([f"commit {commit} cannot be archived: {exc}"]) from exc
    root = into.resolve()
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar:
        for member in tar:
            target = into / member.name
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile() or not target.resolve().is_relative_to(root):
                raise ReleaseError(
                    [
                        f"git archive of {commit} holds {member.name}, which is not "
                        "a plain file"
                    ]
                )
            target.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(member) as source, open(target, "wb") as sink:
                shutil.copyfileobj(source, sink)
    return into / "layout"


def verify(layout: Path, directory: Path, *, at: str) -> dict:
    """Refuse any file in ``directory`` that is not what ``at``'s delivery of
    its die holds; otherwise say what was verified."""
    layout, directory = Path(layout).resolve(), Path(directory).absolute()
    if not (isinstance(at, str) and REV_RE.fullmatch(at)):
        raise ReleaseError([f"{at!r} is not a commit, tag or branch"])
    if not directory.is_dir():
        raise ReleaseError([f"{directory} is not a directory"])
    repo_root = layout.parent
    try:
        commit = spot.git("rev-parse", "--verify", f"{at}^{{commit}}", cwd=repo_root)
    except spot.DriverError as exc:
        raise ReleaseError([f"{at!r} is not a commit in {repo_root}: {exc}"]) from exc
    problems: list[str] = []
    delivered = _load(directory / RELEASE_JSON, problems, RELEASE_JSON)
    if not isinstance(delivered, dict):
        if delivered is not None:
            problems.append(f"{RELEASE_JSON} is not a JSON object")
        raise ReleaseError(problems)
    tag = delivered.get("tag")
    if not (isinstance(tag, str) and TAG_RE.fullmatch(tag)):
        raise ReleaseError([f"{RELEASE_JSON} names no valid tag (tag is {tag!r})"])
    if delivered.get("schema") != SCHEMA:
        problems.append(
            f"{RELEASE_JSON} has schema {delivered.get('schema')!r}, not {SCHEMA}"
        )
    if delivered.get("commit") != commit:
        problems.append(
            f"{RELEASE_JSON} is for commit {delivered.get('commit')}, but {at} is "
            f"{commit}"
        )
    with tempfile.TemporaryDirectory() as tmp:
        tagged = _tagged_layout(repo_root, commit, Path(tmp))
        try:
            facts = assess(tagged, allow_empty_template=True)
        except ReleaseError as exc:
            raise ReleaseError(
                [f"{at} holds no releasable die: {why}" for why in exc.problems]
            ) from exc
        expected = render(tagged, facts, tag=tag, commit=commit)
    die = facts["die"]
    present = {
        path.relative_to(directory).as_posix()
        for path in directory.rglob("*")
        if path.is_file()
    }
    wanted = {die["name"], *expected}
    problems += [
        f"{name} is not part of the delivery {at} holds"
        for name in sorted(present - wanted)
    ]
    problems += [f"{name} is missing" for name in sorted(wanted - present)]
    gds = directory / die["name"]
    if gds.is_file():
        digest, size = records.sha256_file(gds), gds.stat().st_size
        if digest != die["sha256"] or size != die["bytes"]:
            problems.append(
                f"{die['name']} hashes to {digest[:12]} in {size:,} bytes, but the "
                f"die at {at} is {die['sha256'][:12]} in {die['bytes']:,} bytes"
            )
    for name, blob in sorted(expected.items()):
        if name not in present:
            continue
        staged = (directory / name).read_bytes()
        if not name.endswith(".tar.gz"):
            if staged != blob:
                problems.append(f"{name} differs from the one {at} holds")
            continue
        try:
            same = _members(staged) == _members(blob)
        except ReleaseError as exc:
            problems.extend(f"{name}: {why}" for why in exc.problems)
            continue
        if not same:
            problems.append(f"{name} does not hold the files {at} committed")
    try:
        pointed = spot.git(
            "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}", cwd=repo_root
        )
    except spot.DriverError:
        pointed = None
    if pointed is not None and pointed != commit:
        problems.append(
            f"tag {tag} points at commit {pointed}, but this delivery is for {commit}"
        )
    if problems:
        raise ReleaseError(problems)
    return {
        "tag": tag,
        "commit": commit,
        "gds_sha256": die["sha256"],
        "files": len(wanted),
    }


def _check(layout: Path, allow_empty_template: bool) -> int:
    facts = assess(layout, allow_empty_template=allow_empty_template)
    for line in describe(facts):
        spot.say(line)
    spot.say("releasable: layout/release.sh stage --tag TAG -o DIR")
    return 0


def _stage(layout: Path, args: argparse.Namespace) -> int:
    manifest = stage(
        layout,
        args.out,
        tag=args.tag,
        gds=args.gds,
        allow_empty_template=args.allow_empty_template,
    )
    out = Path(args.out).absolute()
    tag, commit = manifest["tag"], manifest["commit"]
    spot.say(
        f"staged {len(list(out.iterdir()))} files in {out} and verified them against "
        f"commit {commit}"
    )
    spot.say("publish with:")
    spot.say(
        f'    gh release create {tag} --target {commit} --title "{tag}" '
        f"--notes-file {shlex.quote(str(out / RELEASE_MD))} "
        + " ".join(shlex.quote(str(path)) for path in sorted(out.iterdir()))
    )
    spot.say("then read the published bytes back (decision 0001, T5):")
    spot.say(
        f"    gh release download {tag} -D NEW_DIR && "
        f"layout/release.sh verify --at {tag} NEW_DIR"
    )
    return 0


def _verify(layout: Path, args: argparse.Namespace) -> int:
    done = verify(layout, args.directory, at=args.at)
    spot.say(
        f"verified {done['files']} files in {Path(args.directory).absolute()} against "
        f"commit {done['commit']}: GDS {done['gds_sha256']}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="layout.release", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument(
        "--layout",
        type=Path,
        default=LAYOUT_DIR,
        help="the layout/ directory to read (default: the one beside this module)",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    check_p = sub.add_parser(
        "check", help="say whether the die layout/die.json names may be released"
    )
    check_p.add_argument(ALLOW, action="store_true", help=ALLOW_HELP)
    stage_p = sub.add_parser(
        "stage", help="assemble the delivery of HEAD's die in a new or empty directory"
    )
    stage_p.add_argument(
        "--tag",
        required=True,
        help="the tag the delivery is for; gh creates it at HEAD when it publishes",
    )
    stage_p.add_argument(
        "-o", "--out", required=True, type=Path, help="the directory to stage into"
    )
    stage_p.add_argument(
        "--gds",
        type=Path,
        help="the die's GDS, already fetched (default: klt artifact get on the entry "
        "die.json names)",
    )
    stage_p.add_argument(ALLOW, action="store_true", help=ALLOW_HELP)
    verify_p = sub.add_parser(
        "verify", help="refuse any file that is not what a commit's delivery holds"
    )
    verify_p.add_argument(
        "--at",
        required=True,
        metavar="REV",
        help="the commit, tag or branch the delivery was staged for",
    )
    verify_p.add_argument(
        "directory", type=Path, help="a staged or a downloaded delivery"
    )
    args = parser.parse_args(argv)
    layout = args.layout.resolve()
    try:
        if args.command == "check":
            return _check(layout, args.allow_empty_template)
        if args.command == "stage":
            return _stage(layout, args)
        return _verify(layout, args)
    except ReleaseError as exc:
        spot.say("refused:")
        for problem in exc.problems:
            spot.say(f"  - {problem}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
