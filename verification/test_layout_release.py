"""layout/release.py: the tape-out delivery of the die ``layout/die.json``
names (issue #4; decision 0001's T5 row)."""

import contextlib
import gzip
import hashlib
import io
import json
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from layout import records, release, spot_record, toolchain_pin
from verification import test_layout_toolchain
from verification.test_layout_toolchain import LAYOUT

REPO = LAYOUT.parent
GDS = bytes(range(256)) * 61 + b"the die"
TAG = "tapeout-2026-12-16"
STANDING = json.loads((LAYOUT / "die.json").read_text())
STANDING_PRECHECK = json.loads(
    (
        LAYOUT / "precheck" / "records" / STANDING["precheck_record"] / "record.json"
    ).read_text()
)
METRICS = STANDING_PRECHECK["metrics"]
SUMMARIES = {
    "build": release.build_summary,
    "precheck": release.precheck_summary,
    "diecheck": release.diecheck_summary,
}


def _template(sha: str) -> str:
    return (
        "layout/die.json names the empty wafer.space template "
        f"{sha[:12]}: releasing it would publish the upstream example, not the "
        "characterization die. Promote the populated die first (layout/README.md, "
        "Keeping `main` precheck-clean), or pass --allow-empty-template to release "
        "it as it stands"
    )


def _write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.invalid",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


@contextlib.contextmanager
def _quiet():
    with contextlib.redirect_stdout(io.StringIO()):
        yield


def _stored(die, **changes) -> None:
    entry = {
        "sha256": die.sha,
        "size": die.size,
        "kind": "evidence",
        "name": die.entry,
        "uri": f"artifact:evidence/2AMLogic__gf180-cryo-char/{die.sha[:2]}/{die.sha}",
    }
    _write(
        die.layout / "artifacts.json",
        {"schema_version": 1, "entries": [{**entry, **changes}]},
    )


def _drop(die, stage: str) -> None:
    shutil.rmtree(die.bundle(stage))


class Die:
    """A ``layout/`` tree holding one releasable populated die, written the
    way ``spot_record`` writes one: every record through ``layout.records``."""

    def __init__(self, root: Path, *, diecheck: bool = True, git: bool = False) -> None:
        root.mkdir(parents=True)
        self.root, self.layout = root, root / "layout"
        self.layout.mkdir()
        self.gds = root / "chip_top.gds"
        self.gds.write_bytes(GDS)
        self.sha, self.size = hashlib.sha256(GDS).hexdigest(), len(GDS)
        self.info = {"name": "chip_top.gds", "sha256": self.sha, "bytes": self.size}
        shutil.copy2(LAYOUT / "toolchain.json", self.layout / "toolchain.json")
        self.pins = toolchain_pin.load(LAYOUT)
        self.decks = dict(self.pins["diecheck"]["decks"])
        self.census_pin = dict(self.pins["diecheck"]["cup_census"])
        self.drc = {
            "status": "clean",
            "violation_count": 0,
            "engine": "klayout",
            "decks": dict(self.decks),
            "stages": [
                {
                    "stage": stage,
                    "decks": self.decks[stage],
                    "status": "clean_partial",
                    "clean": True,
                    "asserted": True,
                    "violation_count": 0,
                    "categories": 1,
                }
                for stage in ("drc", "density", "antenna")
            ]
            + [
                {
                    "stage": "cup",
                    "decks": self.decks["cup"],
                    "status": "violations",
                    "clean": False,
                    "asserted": True,
                    "violation_count": 696,
                    "categories": 2,
                }
            ],
            "cup_census": {
                "rule": self.census_pin["rule"],
                "pass": True,
                "failures": [],
                "pin": dict(self.census_pin),
            },
            "rule_counts": {},
            "provenance": {"deck": "gf180mcu.drc", "klayout_version": "0.30.12"},
        }
        cloud = {"base_ami": "ami-0123456789abcdef01"}
        tools = {
            "klayout": "KLayout 0.30.12",
            "paths": {"klayout": "/nix/store/x/klayout"},
        }
        self.ids = {
            "build": self._record(
                "build",
                "20261205-000001-0000000-die",
                {
                    "gds": self.info,
                    "make": {"SLOT": "1x1"},
                    "target": "librelane-condensed",
                    "tools": tools,
                    "checks": {"die_matches_pin": True},
                    "image": cloud,
                },
                {
                    "console.log": "built\n",
                    "build.json": "{}\n",
                    "flow/design.json": "{}\n",
                },
            ),
            "precheck": self._record(
                "precheck",
                "20261205-000002-0000000-die",
                {
                    "input": {"name": "die.gds", **self.info},
                    "options": {"slot": "1x1", "top": "chip_top"},
                    "tools": tools,
                    "metrics": dict(METRICS),
                    "run_tag": "RUN_2026-12-05_00-00-00",
                    "wall_seconds": {"precheck": 5096},
                    "image": cloud,
                },
                {
                    "console.log": "precheck\n" * 500,
                    "precheck.json": '{"pass": true}\n',
                    "flow/flow.log": "flow\n",
                },
            ),
        }
        if diecheck:
            self.ids["diecheck"] = self._record(
                "diecheck",
                "20261205-000003-0000000-die",
                {
                    "input": {
                        "gds": self.info,
                        "def": {"name": "routed.def", "sha256": "d" * 64, "bytes": 9},
                    },
                    "lvs": {"status": "match", "error_count": 0, "instances": 1449},
                    "drc": self.drc,
                    "check": {"exit_code": 0, "status": "match"},
                    "open_control": {
                        "break": "ctrl.clk",
                        "mismatch_count": 7,
                        "exit_code": 3,
                        "category_error_counts": {"topology": 3},
                        "opened_net_entries": [
                            {"net": {"reference": "OPEN_CTRL_CLK", "layout": "vsubs"}}
                        ],
                    },
                    "image": cloud,
                },
                {
                    "console.log": "diecheck\n",
                    "diecheck.json": "{}\n",
                    "lvs.json": "{}\n",
                },
            )
        self.entry = f"build/{self.ids['build']}/chip_top.gds"
        _stored(self)
        self.point(
            schema=release.DIE_SCHEMA,
            gds=self.info,
            artifact={"manifest": release.MANIFEST_REF, "name": self.entry},
            build_record=self.ids["build"],
            precheck_record=self.ids["precheck"],
            diecheck_record=self.ids.get("diecheck"),
        )
        self.head = None
        if git:
            _git(root, "init", "-q", "-b", "main")
            self.commit()

    def _record(self, stage: str, rid: str, fields: dict, files: dict) -> str:
        bundle = records.reserve(self.layout / stage / "records", rid)
        for rel, text in files.items():
            path = bundle / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        records.write_record(
            bundle,
            {
                "schema": release.RECORD_SCHEMAS[stage],
                "record_id": rid,
                "created_utc": "2026-12-05T00:00:00+00:00",
                "repo_commit": "0" * 40,
                "pins": self.pins,
                "source_tarball_sha256": "0" * 64,
                "evidence": records.evidence(bundle),
                "status": "pass",
                **fields,
            },
        )
        return rid

    def bundle(self, stage: str, rid: str = "") -> Path:
        return self.layout / stage / "records" / (rid or self.ids[stage])

    def commit(self, message: str = "evidence") -> str:
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-q", "--allow-empty", "-m", message)
        self.head = _git(self.root, "rev-parse", "HEAD")
        return self.head

    def point(self, **changes) -> None:
        pointer = (
            json.loads((self.layout / "die.json").read_text())
            if (self.layout / "die.json").is_file()
            else {}
        )
        _write(self.layout / "die.json", {**pointer, **changes})

    def rewrite(self, stage: str, rid: str = "", **changes) -> None:
        path = self.bundle(stage, rid) / "record.json"
        _write(path, {**json.loads(path.read_text()), **changes})

    def drc_with(self, stage: str = "", **changes) -> dict:
        """The fixture's ``drc`` with ``changes`` laid over the whole of it, or
        over the deck selection named by ``stage``."""
        drc = {**self.drc, "stages": [dict(each) for each in self.drc["stages"]]}
        if stage:
            drc["stages"] = [
                {**each, **changes} if each["stage"] == stage else each
                for each in drc["stages"]
            ]
            return drc
        return {**drc, **changes}


def _moved_pin(die) -> dict:
    space = {
        **die.pins["wafer_space"],
        "precheck": {"repo": "https://example.invalid", "commit": "1" * 40},
    }
    return {**die.pins, "wafer_space": space}


GAPS = {
    "no pointer": (
        lambda d: (d.layout / "die.json").unlink(),
        ["cannot be read"],
        True,
    ),
    "pointer not JSON": (
        lambda d: (d.layout / "die.json").write_text("{"),
        ["not valid JSON"],
        False,
    ),
    "pointer of another schema": (
        lambda d: d.point(schema="gf180-cryo-char.layout.die/2"),
        ["schema 'gf180-cryo-char.layout.die/2'"],
        False,
    ),
    "pointer names no GDS": (
        lambda d: d.point(gds={}),
        ["names no GDS sha256", "names no GDS size", "names no GDS file name"],
        False,
    ),
    "GDS not stored": (
        lambda d: _write(
            d.layout / "artifacts.json", {"schema_version": 1, "entries": []}
        ),
        ["cannot be fetched"],
        True,
    ),
    "GDS stored under another size": (
        lambda d: _stored(d, size=d.size + 1),
        ["holds"],
        False,
    ),
    "pointer names the wrong entry": (
        lambda d: d.point(
            artifact={
                "manifest": release.MANIFEST_REF,
                "name": "build/other/chip_top.gds",
            }
        ),
        ["does not hold the die's GDS"],
        False,
    ),
    "build record gone": (
        lambda d: _drop(d, "build"),
        ["which is not committed"],
        True,
    ),
    "build record failing": (
        lambda d: d.rewrite("build", status="fail"),
        ["is status fail"],
        True,
    ),
    "build record built another GDS": (
        lambda d: d.rewrite(
            "build", gds={"name": "chip_top.gds", "sha256": "e" * 64, "bytes": d.size}
        ),
        ["built eeeeeeeeeeee"],
        True,
    ),
    "build record of another schema": (
        lambda d: d.rewrite("build", schema="gf180-cryo-char.layout.build-record/3"),
        ["schema 'gf180-cryo-char.layout.build-record/3'"],
        False,
    ),
    "precheck record gone": (
        lambda d: _drop(d, "precheck"),
        ["which is not committed"],
        True,
    ),
    "precheck record failing": (
        lambda d: d.rewrite("precheck", status="fail"),
        ["is status fail"],
        True,
    ),
    "precheck record prechecked another GDS": (
        lambda d: d.rewrite("precheck", input={"sha256": "e" * 64, "bytes": d.size}),
        ["prechecked eeeeeeeeeeee"],
        True,
    ),
    "precheck record reports errors": (
        lambda d: d.rewrite(
            "precheck", metrics={**METRICS, "klayout__drc_error__count": 418}
        ),
        ["klayout__drc_error__count = 418"],
        False,
    ),
    "precheck record under a moved pin": (
        lambda d: d.rewrite("precheck", pins=_moved_pin(d)),
        ["wafer_space.precheck.commit moved"],
        True,
    ),
    "precheck record evidence changed": (
        lambda d: (d.bundle("precheck") / "console.log").write_text("edited\n"),
        ["not intact", "changed after the record was written"],
        False,
    ),
    "precheck record evidence unlisted": (
        lambda d: (d.bundle("precheck") / "extra.txt").write_text("x\n"),
        ["not intact", "not named by the record"],
        False,
    ),
    "precheck record of another schema": (
        lambda d: d.rewrite(
            "precheck", schema="gf180-cryo-char.layout.precheck-record/2"
        ),
        ["schema 'gf180-cryo-char.layout.precheck-record/2'"],
        False,
    ),
    "die check not named": (
        lambda d: d.point(diecheck_record=None),
        ["names no die-check record for", "recorded but not pointed at"],
        True,
    ),
    "die check named but not committed": (
        lambda d: d.point(diecheck_record="99999999-999999-pass-absent"),
        ["which is not committed"],
        True,
    ),
    "die check failing": (
        lambda d: d.rewrite("diecheck", status="fail"),
        ["is status fail"],
        True,
    ),
    "die check of another GDS": (
        lambda d: d.rewrite(
            "diecheck", input={"gds": {"sha256": "e" * 64, "bytes": d.size}}
        ),
        ["checked eeeeeeeeeeee"],
        True,
    ),
    "die check LVS mismatch": (
        lambda d: d.rewrite("diecheck", lvs={"status": "mismatch", "error_count": 3}),
        ["LVS mismatch with 3 errors"],
        True,
    ),
    "die check DRC violations": (
        lambda d: d.rewrite(
            "diecheck", drc={"status": "violations", "violation_count": 696}
        ),
        ["DRC violations with 696 violations"],
        True,
    ),
    "die check not replayed": (
        lambda d: d.rewrite("diecheck", check={"exit_code": 1}),
        ["was not replayed"],
        True,
    ),
    "die check without a control": (
        lambda d: d.rewrite("diecheck", open_control={"opened_net_entries": []}),
        ["no negative control"],
        True,
    ),
    "die check CUP census not held": (
        lambda d: d.rewrite(
            "diecheck",
            drc=d.drc_with(
                cup_census={
                    **d.drc["cup_census"],
                    "pass": False,
                    "failures": ["1 marker lies outside"],
                }
            ),
        ),
        ["the CUP census did not hold: 1 marker lies outside"],
        True,
    ),
    "die check census under a moved pin": (
        lambda d: d.rewrite(
            "diecheck",
            drc=d.drc_with(
                cup_census={
                    **d.drc["cup_census"],
                    "pin": {**d.census_pin, "flat_sha256": "f" * 64},
                }
            ),
        ),
        ["ran under a CUP census pin that has since moved"],
        True,
    ),
    "die check ran other deck selections": (
        lambda d: d.rewrite(
            "diecheck", drc=d.drc_with(decks={**d.decks, "drc": "all"})
        ),
        ["ran other deck selections than the pin file holds"],
        True,
    ),
    "die check with a selection not clean": (
        lambda d: d.rewrite(
            "diecheck", drc=d.drc_with("density", clean=False, violation_count=1)
        ),
        ["deck selection density is not a clean, asserted selection"],
        True,
    ),
    "die check with a selection not asserted": (
        lambda d: d.rewrite("diecheck", drc=d.drc_with("antenna", asserted=False)),
        ["deck selection antenna is not a clean, asserted selection"],
        True,
    ),
    "die check with a selection counting violations": (
        lambda d: d.rewrite("diecheck", drc=d.drc_with("drc", violation_count=12)),
        ["deck selection drc reports 12 violations"],
        True,
    ),
}


def _refused(layout: Path, **options) -> list[str]:
    with _quiet():
        try:
            release.assess(layout, **options)
        except release.ReleaseError as exc:
            return exc.problems
    return []


def _ci_gate(layout: Path) -> str:
    """What CI's die gate makes of ``layout``: ``accept``, ``skip`` or ``refuse``."""
    gate = test_layout_toolchain.CommittedLayoutTests()
    verdicts = []
    for check in (
        gate._assert_die_is_precheck_clean,
        gate._assert_die_is_diecheck_clean,
    ):
        try:
            check(layout)
        except unittest.SkipTest:
            verdicts.append("skip")
        except AssertionError:
            verdicts.append("refuse")
        else:
            verdicts.append("accept")
    return (
        "refuse"
        if "refuse" in verdicts
        else ("skip" if "skip" in verdicts else "accept")
    )


def _pack(path: Path, edit, level: int = 9) -> None:
    """Rewrite a record tarball with ``edit`` applied to its ``{name: bytes}``."""
    with tarfile.open(path) as tar:
        files = {
            member.name: tar.extractfile(member).read()
            for member in tar
            if member.isfile()
        }
    files = edit(files)
    raw = io.BytesIO()
    with (
        gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, compresslevel=level) as zipped,
        tarfile.open(fileobj=zipped, mode="w") as tar,
    ):
        for name in sorted(files):
            info = tarfile.TarInfo(name)
            info.size = len(files[name])
            tar.addfile(info, io.BytesIO(files[name]))
    path.write_bytes(raw.getvalue())


def _klt(payload: bytes, code: int = 0):
    """A ``subprocess.run`` stand-in that answers ``klt artifact get`` itself
    and leaves every other command to the real one."""
    real = subprocess.run

    def run(command, **kwargs):
        if list(command[:3]) != ["klt", "artifact", "get"]:
            return real(command, **kwargs)
        if code == 0:
            Path(command[command.index("-o") + 1]).write_bytes(payload)
        error = "" if code == 0 else "no such artifact"
        return subprocess.CompletedProcess(command, code, "", error)

    return mock.Mock(side_effect=run)


def _main(*argv: str) -> tuple[int, str]:
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        code = release.main(list(argv))
    return code, said.getvalue()


class StandingDieTests(unittest.TestCase):
    def test_the_standing_die_is_held_to_what_ci_holds_it_and_no_more(self):
        """The die ``main`` holds is the repaired five-macro die since #93:
        its build, precheck and die-check records pass, so the release and
        CI's gate both clear it."""
        facts = release.assess(LAYOUT)
        self.assertEqual(facts["die"]["sha256"], STANDING["gds"]["sha256"])
        self.assertFalse(facts["die"]["empty_template"])
        self.assertEqual(
            facts["records"],
            {
                "build": STANDING["build_record"],
                "precheck": STANDING["precheck_record"],
                "diecheck": STANDING["diecheck_record"],
            },
        )
        self.assertEqual(facts["artifact"], STANDING["artifact"])
        self.assertEqual(_refused(LAYOUT), [])
        self.assertEqual(_ci_gate(LAYOUT), "accept")

    def test_the_exempt_template_is_the_template_build_record_gds(self):
        built = json.loads(
            (
                LAYOUT / "build" / "records" / "20261126-130323-f191663-template"
                / "record.json"
            ).read_text()
        )
        self.assertEqual(records.TEMPLATE_DIE_SHA256, built["gds"]["sha256"])
        self.assertEqual(
            test_layout_toolchain.TEMPLATE_DIE_SHA256, records.TEMPLATE_DIE_SHA256
        )
        self.assertNotEqual(STANDING["gds"]["sha256"], records.TEMPLATE_DIE_SHA256)

    def test_the_signoff_die_check_record_clears_the_die_it_checked(self):
        """The passing die check on record (the repaired five-macro die) is
        accepted as CI's gate accepts it, under the deck selections and census
        pin it ran under, held here as literals so that a later bump of the
        pin file does not age the record inside this test; the run before it,
        recorded as it ran, is refused."""
        pins = {
            "diecheck": {
                "decks": {
                    "drc": "all,-antenna,-density,-cup",
                    "density": "density",
                    "antenna": "antenna",
                    "cup": "cup",
                },
                "cup_census": {
                    "rule": "CUP.3",
                    "report_items": 696,
                    "flat_markers": 6438,
                    "flat_sha256": "803c831b32bf0bc1ceb02767f942ec900f17f42022569f286c55a5ba02de5417",
                },
            }
        }
        signoff = "20261205-073811-f5aba51-five-macro-repaired"
        record = json.loads(
            (LAYOUT / "diecheck" / "records" / signoff / "record.json").read_text()
        )
        gds = record["input"]["gds"]
        self.assertEqual(record["status"], "pass")
        self.assertEqual(
            release._diecheck_problems(
                pins, signoff, record, gds["sha256"], gds["bytes"]
            ),
            [],
        )
        said = release.diecheck_summary(record)
        self.assertEqual(
            [stage["stage"] for stage in said["stages"]],
            ["drc", "density", "antenna", "cup"],
        )
        self.assertTrue(said["cup_census"]["pass"])
        self.assertEqual(said["cup_census"]["pin"], pins["diecheck"]["cup_census"])
        self.assertEqual(said["drc"]["decks"], pins["diecheck"]["decks"])
        self.assertEqual(
            release._drc_verdict(said),
            "clean, 0 violations; drc, density and antenna clean and asserted; "
            "CUP census held (CUP.3)",
        )
        earlier = "20261205-073810-62eaddb-five-macro-repaired"
        record = json.loads(
            (LAYOUT / "diecheck" / "records" / earlier / "record.json").read_text()
        )
        gds = record["input"]["gds"]
        problems = release._diecheck_problems(
            pins, earlier, record, gds["sha256"], gds["bytes"]
        )
        self.assertEqual(
            problems[0],
            f"die-check record {earlier} is status fail: a failing die check is "
            "recorded, not released",
        )
        self.assertIn(
            f"die-check record {earlier}: deck selection drc is not a clean, asserted "
            "selection",
            problems,
        )
        self.assertEqual([why for why in problems if "CUP census" in why], [])


class AssessTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.made = 0

    def die(self, **options) -> Die:
        self.made += 1
        return Die(self.tmp / f"die-{self.made}", **options)

    def test_a_populated_die_with_its_three_records_passing_may_be_released(self):
        die = self.die()
        facts = release.assess(die.layout)
        self.assertEqual(_refused(die.layout), [])
        self.assertEqual(facts["records"], die.ids)
        self.assertEqual(
            facts["die"],
            {
                "name": "chip_top.gds",
                "sha256": die.sha,
                "bytes": die.size,
                "empty_template": False,
            },
        )
        self.assertEqual(facts["precheck"]["metrics"], METRICS)
        self.assertEqual(
            facts["diecheck"]["lvs"], {"status": "match", "error_count": 0}
        )
        self.assertEqual(facts["diecheck"]["drc"]["decks"], die.decks)
        self.assertEqual(
            [stage["stage"] for stage in facts["diecheck"]["stages"]],
            ["drc", "density", "antenna", "cup"],
        )
        self.assertEqual(
            facts["diecheck"]["cup_census"],
            {
                "rule": die.census_pin["rule"],
                "pass": True,
                "failures": [],
                "pin": die.census_pin,
            },
        )
        self.assertEqual(facts["build"]["checks"], {"die_matches_pin": True})

    def test_a_filled_stream_s_build_record_is_the_die_s_build_record(self):
        """Issue #93: a die the template build never produced carries a fill
        record (build-record/2) as its build record, and the release reads it
        as one."""
        die = self.die()
        die.rewrite("build", schema=records.SCHEMA_FILL_BUILD)
        self.assertEqual(_refused(die.layout), [])
        self.assertEqual(release.assess(die.layout)["records"], die.ids)
        self.assertEqual(
            release.RECORD_SCHEMA_OPTIONS["build"],
            (records.SCHEMA_BUILD, records.SCHEMA_FILL_BUILD),
        )

    def test_every_gap_is_refused_and_named(self):
        for name, (break_it, expected, _) in GAPS.items():
            with self.subTest(gap=name):
                die = self.die()
                break_it(die)
                problems = _refused(die.layout)
                self.assertTrue(problems)
                said = "\n".join(problems)
                for text in expected:
                    self.assertIn(text, said)

    def test_the_gate_the_release_applies_agrees_with_the_ci_die_gate(self):
        verdicts = set()
        for name, (break_it, _, gate_sees) in GAPS.items():
            if not gate_sees:
                continue
            with self.subTest(gap=name):
                die = self.die()
                break_it(die)
                verdicts.add(_ci_gate(die.layout))
                self.assertTrue(_refused(die.layout, allow_empty_template=True))
        self.assertEqual(verdicts, {"refuse", "skip"})
        die = self.die()
        self.assertEqual(_ci_gate(die.layout), "accept")
        self.assertEqual(_refused(die.layout, allow_empty_template=True), [])

    def test_all_problems_are_reported_at_once(self):
        die = self.die()
        die.rewrite("build", status="fail")
        die.rewrite("precheck", status="fail")
        problems = _refused(die.layout)
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("build record", problems[0])
        self.assertIn("precheck record", problems[1])

    def test_the_empty_template_is_released_only_when_allowed(self):
        die = self.die(diecheck=False)
        with (
            mock.patch.object(records, "TEMPLATE_DIE_SHA256", die.sha),
            mock.patch.object(test_layout_toolchain, "TEMPLATE_DIE_SHA256", die.sha),
        ):
            self.assertEqual(_ci_gate(die.layout), "skip")
            self.assertEqual(_refused(die.layout), [_template(die.sha)])
            self.assertEqual(_refused(die.layout, allow_empty_template=True), [])
            facts = release.assess(die.layout, allow_empty_template=True)
            self.assertTrue(facts["die"]["empty_template"])
            self.assertNotIn("diecheck", facts["records"])

            failing = "20261205-000004-0000000-fail"
            die._record(
                "diecheck",
                failing,
                {"input": {"gds": die.info}, "status": "fail"},
                {"console.log": "diecheck\n"},
            )
            self.assertEqual(_ci_gate(die.layout), "refuse")
            problems = _refused(die.layout, allow_empty_template=True)
            self.assertEqual(len(problems), 1)
            self.assertIn(f"record {failing} is status fail", problems[0])
            self.assertNotIn("empty wafer.space template", problems[0])

    def test_a_passing_die_check_on_record_is_named_as_the_remedy(self):
        die = self.die()
        passing = "20261205-000004-0000000-passing"
        die._record(
            "diecheck",
            passing,
            {
                "input": {"gds": die.info, "def": {"name": "routed.def"}},
                "lvs": {"status": "match", "error_count": 0},
                "drc": {"status": "clean", "violation_count": 0},
                "check": {"exit_code": 0},
                "open_control": {"opened_net_entries": [{"net": {}}]},
            },
            {"console.log": "diecheck\n"},
        )
        self.assertEqual(_ci_gate(die.layout), "accept")
        self.assertEqual(_refused(die.layout), [])
        die.point(diecheck_record=passing)
        self.assertEqual(_ci_gate(die.layout), "accept")
        self.assertEqual(_refused(die.layout), [])
        summarised = release.assess(die.layout)["diecheck"]
        self.assertEqual((summarised["stages"], summarised["cup_census"]), ([], None))
        die.point(diecheck_record=None)
        self.assertEqual(_ci_gate(die.layout), "refuse")
        problems = _refused(die.layout)
        self.assertEqual(len(problems), 1)
        self.assertIn("recorded but not pointed at", problems[0])
        self.assertIn(f'"diecheck_record" in layout/die.json to {passing}', problems[0])

    def test_a_census_the_pin_file_cannot_answer_for_is_refused(self):
        """A pin file from before the census holds no ``diecheck`` pins, so
        there is nothing to compare a record's census and decks with."""
        die = self.die()
        _write(
            die.layout / "toolchain.json",
            {k: v for k, v in die.pins.items() if k != "diecheck"},
        )
        problems = _refused(die.layout)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("holds no diecheck pins to compare it with", problems[0])
        (die.layout / "toolchain.json").unlink()
        problems = _refused(die.layout)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("toolchain.json cannot be read", problems[0])

    def test_the_release_text_names_no_cloud_identifier(self):
        found = 0
        for path in sorted(LAYOUT.glob("*/records/*/record.json")):
            summarize = SUMMARIES.get(path.parents[2].name)
            if summarize is None:
                continue
            found += 1
            summary = summarize(json.loads(path.read_text()))
            redaction = spot_record.Redaction()
            redaction.learn(summary)
            self.assertEqual(redaction.value(summary), summary, str(path))
        self.assertGreater(found, 0)
        die = self.die()
        for stage, summarize in SUMMARIES.items():
            said = json.dumps(
                summarize(json.loads((die.bundle(stage) / "record.json").read_text()))
            )
            self.assertNotIn("ami-", said)
            self.assertNotIn("/nix/store", said)


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.die = Die(self.tmp / "repo", git=True)
        self.out = self.tmp / "delivery"
        self.staged = self._stage()

    def _stage(self, out: Path | None = None, **options) -> dict:
        options.setdefault("gds", self.die.gds)
        options.setdefault("tag", TAG)
        with _quiet():
            return release.stage(self.die.layout, out or self.out, **options)

    def _refused_by_stage(self, out: Path | None = None, **options) -> list[str]:
        with _quiet(), self.assertRaises(release.ReleaseError) as caught:
            self._stage(out, **options)
        return caught.exception.problems

    def _verify(
        self, at: str = "HEAD", directory: Path | None = None
    ) -> dict | list[str]:
        with _quiet():
            try:
                return release.verify(self.die.layout, directory or self.out, at=at)
            except release.ReleaseError as exc:
                return exc.problems

    def test_stage_assembles_the_delivery_and_verify_reads_it_back(self):
        out, die = self.out, self.die
        manifest = json.loads((out / "release.json").read_text())
        self.assertEqual(
            sorted(path.name for path in out.iterdir()),
            sorted(
                ["chip_top.gds", "chip_top.gds.sha256", "release.json", "release.md"]
                + [f"{stage}-{rid}.tar.gz" for stage, rid in die.ids.items()]
            ),
        )
        self.assertEqual((out / "chip_top.gds").read_bytes(), GDS)
        self.assertEqual(
            (out / "chip_top.gds.sha256").read_text(), f"{die.sha}  chip_top.gds\n"
        )
        self.assertEqual(
            (manifest["schema"], manifest["tag"], manifest["commit"]),
            (release.SCHEMA, TAG, die.head),
        )
        self.assertEqual(
            manifest["die"],
            {
                "name": "chip_top.gds",
                "sha256": die.sha,
                "bytes": die.size,
                "empty_template": False,
            },
        )
        self.assertEqual(manifest["records"], die.ids)
        self.assertEqual(
            manifest["artifact"], {"manifest": release.MANIFEST_REF, "name": die.entry}
        )
        self.assertEqual(manifest["precheck"]["metrics"], METRICS)
        self.assertNotIn("paths", manifest["precheck"]["tools"])
        assets = {asset["name"]: asset for asset in manifest["assets"]}
        self.assertEqual(
            assets["chip_top.gds"],
            {
                "name": "chip_top.gds",
                "kind": "gds",
                "sha256": die.sha,
                "bytes": die.size,
            },
        )
        self.assertEqual(assets["chip_top.gds.sha256"]["kind"], "sha256")
        for stage, rid in die.ids.items():
            path = out / f"{stage}-{rid}.tar.gz"
            with tarfile.open(path) as tar:
                members = tar.getmembers()
                held = {
                    member.name: tar.extractfile(member).read() for member in members
                }
            bundle = die.bundle(stage)
            self.assertEqual(
                sorted(held),
                sorted(
                    f"{rid}/{p.relative_to(bundle).as_posix()}"
                    for p in bundle.rglob("*")
                    if p.is_file()
                ),
            )
            self.assertEqual(
                held[f"{rid}/console.log"], (bundle / "console.log").read_bytes()
            )
            self.assertEqual(
                {(m.mtime, m.uid, m.gid, m.uname, m.gname) for m in members},
                {(0, 0, 0, "", "")},
            )
            asset = assets[path.name]
            self.assertEqual((asset["kind"], asset["record"]), ("record", rid))
            self.assertEqual([m["path"] for m in asset["members"]], sorted(held))
            self.assertTrue(all(len(m["sha256"]) == 64 for m in asset["members"]))
        notes = (out / "release.md").read_text()
        self.assertIn(f"# {TAG}", notes)
        self.assertIn(f"SHA-256 `{die.sha}`", notes)
        self.assertIn(
            "| wafer.space precheck | `20261205-000002-0000000-die` | pass: KLayout antenna errors 0",
            notes,
        )
        self.assertIn("opening `ctrl.clk` mismatched 7 entries", notes)
        self.assertIn(
            "| native DRC | `20261205-000003-0000000-die` | clean, 0 violations; drc, "
            "density and antenna clean and asserted; CUP census held (CUP.3) |",
            notes,
        )
        self.assertNotIn("ami-", notes + json.dumps(manifest))
        self.assertNotIn("[!WARNING]", notes)
        if shutil.which("sha256sum"):
            subprocess.run(
                ["sha256sum", "-c", "chip_top.gds.sha256"],
                cwd=out,
                check=True,
                capture_output=True,
            )
        self.assertEqual(
            self._verify(),
            {"tag": TAG, "commit": die.head, "gds_sha256": die.sha, "files": 7},
        )

    def test_two_stagings_of_one_commit_differ_in_nothing(self):
        second = self._stage(self.tmp / "again")
        for path in sorted(self.out.iterdir()):
            self.assertEqual(
                path.read_bytes(),
                (self.tmp / "again" / path.name).read_bytes(),
                path.name,
            )
        self.assertEqual(second, json.loads((self.out / "release.json").read_text()))

    def test_the_commands_say_what_to_publish_and_how_to_read_it_back(self):
        code, said = _main("--layout", str(self.die.layout), "check")
        self.assertEqual(code, 0, said)
        self.assertIn("releasable", said)
        self.assertIn(
            "clean, 0 violations; drc, density and antenna clean and asserted; "
            "CUP census held (CUP.3)",
            said,
        )
        cli = self.tmp / "staged delivery"
        code, said = _main(
            "--layout",
            str(self.die.layout),
            "stage",
            "--tag",
            TAG,
            "-o",
            str(cli),
            "--gds",
            str(self.die.gds),
        )
        self.assertEqual(code, 0, said)
        self.assertIn(f"gh release create {TAG} --target {self.die.head} ", said)
        self.assertIn(f"--notes-file '{cli / 'release.md'}' ", said)
        publish = said.split("publish with:")[1].split("then read")[0]
        staged = sorted(cli.iterdir())
        self.assertEqual(len(staged), 7)
        self.assertTrue(any(path.name.startswith("diecheck-") for path in staged))
        for path in staged:
            self.assertIn(shlex.quote(str(path)), publish)
        self.assertIn(
            f"gh release download {TAG} -D NEW_DIR && layout/release.sh verify --at {TAG} NEW_DIR",
            said,
        )
        code, said = _main(
            "--layout", str(self.die.layout), "verify", "--at", "HEAD", str(cli)
        )
        self.assertEqual(code, 0, said)
        self.assertIn(f"GDS {self.die.sha}", said)

    def test_the_wrapper_keeps_relative_paths_and_needs_no_checkout(self):
        away = self.tmp / "away"
        away.mkdir()
        shutil.copytree(self.out, away / "delivery")
        wrapper = ["bash", str(REPO / "layout" / "release.sh")]
        done = subprocess.run(
            [
                *wrapper,
                "--layout",
                str(self.die.layout),
                "verify",
                "--at",
                "HEAD",
                "delivery",
            ],
            cwd=away,
            capture_output=True,
            text=True,
        )
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        self.assertIn("verified 7 files", done.stdout)
        checked = subprocess.run(
            [*wrapper, "check"], cwd=away, capture_output=True, text=True
        )
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertIn(STANDING["gds"]["sha256"], checked.stdout)
        self.assertIn("releasable", checked.stdout)

    def test_stage_refuses_bytes_that_are_not_the_die(self):
        for name, payload in (
            ("other", GDS[:-1] + bytes([GDS[-1] ^ 0xFF])),
            ("longer", GDS + b"\0"),
        ):
            with self.subTest(bytes=name):
                path = self.tmp / f"{name}.gds"
                path.write_bytes(payload)
                problems = self._refused_by_stage(self.tmp / name, gds=path)
                self.assertEqual(len(problems), 1, problems)
                self.assertIn("is not the die's GDS", problems[0])
                self.assertIn("nothing was staged", problems[0])
                self.assertFalse((self.tmp / name).exists())
        problems = self._refused_by_stage(
            self.tmp / "absent", gds=self.tmp / "absent.gds"
        )
        self.assertIn("is not a file", problems[0])
        self.assertFalse((self.tmp / "absent").exists())

    def test_stage_refuses_a_tag_it_cannot_publish_under(self):
        for index, (tag, expected) in enumerate(
            (
                ("layout-latest", "layout-preview"),
                ("-draft", "is not a tag name"),
                ("a b", "is not a tag name"),
                ("a..b", "is not a tag name"),
            )
        ):
            with self.subTest(tag=tag):
                target = self.tmp / f"tag-{index}"
                problems = self._refused_by_stage(target, tag=tag)
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(expected, problems[0])
                self.assertFalse(target.exists())
        _git(self.die.root, "tag", TAG)
        problems = self._refused_by_stage(self.tmp / "taken")
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("already exists", problems[0])
        self.assertFalse((self.tmp / "taken").exists())

    def test_stage_names_the_committed_evidence(self):
        (self.die.layout / "notes.txt").write_text("uncommitted\n")
        problems = self._refused_by_stage(self.tmp / "dirty")
        self.assertEqual(
            problems,
            [
                "layout/ has uncommitted changes: the delivery names the committed "
                "evidence, so commit first"
            ],
        )
        self.assertFalse((self.tmp / "dirty").exists())
        head = self.die.commit("notes")
        manifest = self._stage(self.tmp / "clean")
        self.assertEqual(manifest["commit"], head)
        plain = Die(self.tmp / "plain")
        with _quiet(), self.assertRaises(release.ReleaseError) as caught:
            release.stage(plain.layout, self.tmp / "plain-out", tag=TAG, gds=plain.gds)
        problems = caught.exception.problems
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("is not a git checkout", problems[0])

    def test_stage_leaves_the_directory_as_it_found_it(self):
        occupied = self.tmp / "occupied"
        occupied.mkdir()
        (occupied / "earlier.txt").write_text("keep\n")
        problems = self._refused_by_stage(occupied)
        self.assertIn("already holds something", problems[0])
        self.assertEqual([path.name for path in occupied.iterdir()], ["earlier.txt"])
        empty = self.tmp / "empty"
        empty.mkdir()
        with mock.patch.object(release.subprocess, "run", _klt(GDS, code=1)):
            problems = self._refused_by_stage(empty, gds=None)
        self.assertIn("klt artifact get layout/artifacts.json#", problems[0])
        self.assertIn("exited 1 and wrote nothing", problems[0])
        self.assertTrue(empty.is_dir())
        self.assertEqual(list(empty.iterdir()), [])
        with mock.patch.object(release.subprocess, "run", _klt(GDS, code=1)):
            self._refused_by_stage(self.tmp / "a" / "b" / "c", gds=None)
        self.assertFalse((self.tmp / "a").exists())

    def test_stage_fetches_the_gds_through_the_artifact_store(self):
        out = self.tmp / "fetched"
        with mock.patch.object(release.subprocess, "run", _klt(GDS)) as run:
            self._stage(out, gds=None)
        self.assertEqual((out / "chip_top.gds").read_bytes(), GDS)
        calls = [
            call
            for call in run.call_args_list
            if list(call.args[0][:3]) == ["klt", "artifact", "get"]
        ]
        self.assertEqual(len(calls), 1)
        self.assertEqual(
            calls[0].args[0],
            [
                "klt",
                "artifact",
                "get",
                f"{release.MANIFEST_REF}#{self.die.entry}",
                "-o",
                str(out / "chip_top.gds"),
            ],
        )
        self.assertEqual(calls[0].kwargs["cwd"], self.die.root)
        for name, stand_in, expected in (
            ("store refuses", _klt(GDS, code=1), "exited 1 and wrote nothing"),
            (
                "store writes other bytes",
                _klt(b"not the die"),
                "what was fetched into chip_top.gds is not the die's GDS",
            ),
        ):
            with (
                self.subTest(case=name),
                mock.patch.object(release.subprocess, "run", stand_in),
            ):
                target = self.tmp / name.replace(" ", "-")
                problems = self._refused_by_stage(target, gds=None)
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(expected, problems[0])
                self.assertFalse(target.exists())

    def test_the_empty_template_is_staged_only_when_allowed_and_says_so(self):
        die = Die(self.tmp / "template", diecheck=False, git=True)
        out = self.tmp / "template-out"
        with (
            mock.patch.object(records, "TEMPLATE_DIE_SHA256", die.sha),
            mock.patch.object(test_layout_toolchain, "TEMPLATE_DIE_SHA256", die.sha),
        ):
            self.assertEqual(self._refused_by_template(die, out), [_template(die.sha)])
            with _quiet():
                manifest = release.stage(
                    die.layout, out, tag=TAG, gds=die.gds, allow_empty_template=True
                )
            self.assertTrue(manifest["die"]["empty_template"])
            self.assertEqual(
                manifest["records"],
                {
                    "build": die.ids["build"],
                    "precheck": die.ids["precheck"],
                    "diecheck": None,
                },
            )
            notes = (out / "release.md").read_text()
            self.assertIn("[!WARNING]", notes)
            self.assertIn("| die check | none |", notes)
            with _quiet():
                done = release.verify(die.layout, out, at="HEAD")
            self.assertEqual(done["files"], 6)

    def _refused_by_template(self, die: Die, out: Path) -> list[str]:
        with _quiet(), self.assertRaises(release.ReleaseError) as caught:
            release.stage(die.layout, out, tag=TAG, gds=die.gds)
        return caught.exception.problems

    def test_verify_refuses_a_delivery_that_is_not_what_the_commit_holds(self):
        precheck = f"precheck-{self.die.ids['precheck']}.tar.gz"
        manifest = json.loads((self.out / "release.json").read_text())

        def edit_member(files):
            files = dict(files)
            key = f"{self.die.ids['precheck']}/console.log"
            files[key] = files[key] + b"edited\n"
            return files

        def drop_member(files):
            return {
                name: blob
                for name, blob in files.items()
                if not name.endswith("flow.log")
            }

        def edit_metrics(path):
            document = json.loads(path.read_text())
            document["precheck"]["metrics"]["klayout__drc_error__count"] = 418
            path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")

        self.assertEqual(manifest["precheck"]["metrics"], METRICS)
        cases = {
            "gds byte flipped": (
                lambda d: (d / "chip_top.gds").write_bytes(GDS[:-1] + b"x"),
                "chip_top.gds hashes to",
            ),
            "sha256 file edited": (
                lambda d: (d / "chip_top.gds.sha256").write_text(
                    f"{'0' * 64}  chip_top.gds\n"
                ),
                "chip_top.gds.sha256 differs from the one",
            ),
            "release.json edited": (
                lambda d: edit_metrics(d / "release.json"),
                "release.json differs from the one",
            ),
            "release.md edited": (
                lambda d: (d / "release.md").write_text("# something else\n"),
                "release.md differs from the one",
            ),
            "extra file": (
                lambda d: (d / "README.txt").write_text("x\n"),
                "README.txt is not part of the delivery",
            ),
            "asset missing": (
                lambda d: (d / "chip_top.gds.sha256").unlink(),
                "chip_top.gds.sha256 is missing",
            ),
            "record member edited": (
                lambda d: _pack(d / precheck, edit_member),
                "does not hold the files",
            ),
            "record member dropped": (
                lambda d: _pack(d / precheck, drop_member),
                "does not hold the files",
            ),
            "record tarball not a tarball": (
                lambda d: (d / precheck).write_bytes(b"not gzip"),
                "cannot be read",
            ),
            "release.json gone": (
                lambda d: (d / "release.json").unlink(),
                "release.json cannot be read",
            ),
        }
        for index, (name, (tamper, expected)) in enumerate(cases.items()):
            with self.subTest(tamper=name):
                copy = self.tmp / f"copy-{index}"
                shutil.copytree(self.out, copy)
                tamper(copy)
                problems = self._verify(directory=copy)
                self.assertTrue(problems, name)
                self.assertIn(expected, "\n".join(problems))
        self.assertEqual(self._verify()["files"], 7)

    def test_verify_reads_a_recompressed_record_tarball(self):
        copy = self.tmp / "recompressed"
        shutil.copytree(self.out, copy)
        before = {path.name: path.read_bytes() for path in copy.glob("*.tar.gz")}
        for path in copy.glob("*.tar.gz"):
            _pack(path, lambda files: files, level=1)
        after = {path.name: path.read_bytes() for path in copy.glob("*.tar.gz")}
        self.assertNotEqual(before, after)
        self.assertEqual(self._verify(directory=copy)["files"], 7)

    def test_verify_does_not_depend_on_the_gzip_stream_length(self):
        """release.json and release.md hold nothing a deflate implementation
        can change: a verifier whose gzip output differs in length still
        accepts the untouched delivery."""
        real = gzip.GzipFile

        def other_level(*args, **kwargs):
            if kwargs.get("mode") == "wb":
                kwargs["compresslevel"] = 1
            return real(*args, **kwargs)

        with mock.patch.object(release.gzip, "GzipFile", other_level):
            result = self._verify()
        self.assertEqual(result["files"], 7)
        manifest = json.loads((self.out / "release.json").read_text())
        for asset in manifest["assets"]:
            if asset["kind"] == "record":
                self.assertNotIn("bytes", asset)
                self.assertIn("member_bytes", asset)

    def test_verify_names_the_commit_and_the_tag_the_delivery_is_for(self):
        first = self.die.head
        later = self.die.commit("later")
        self.assertIn(
            f"release.json is for commit {first}, but HEAD is {later}",
            self._verify(at="HEAD"),
        )
        self.assertEqual(self._verify(at="HEAD~1")["commit"], first)
        _git(self.die.root, "tag", TAG, later)
        problems = self._verify(at=first)
        self.assertIn(
            f"tag {TAG} points at commit {later}, but this delivery is for {first}",
            problems,
        )
        _git(self.die.root, "tag", "-d", TAG)
        again = self.tmp / "at-later"
        self.assertEqual(self._stage(again)["commit"], later)
        self.assertEqual(self._verify(at="main", directory=again)["commit"], later)
        _git(self.die.root, "tag", TAG, later)
        self.assertEqual(
            self._verify(at=TAG, directory=again),
            {"tag": TAG, "commit": later, "gds_sha256": self.die.sha, "files": 7},
        )
        renamed = self.tmp / "renamed"
        shutil.copytree(again, renamed)
        document = json.loads((renamed / "release.json").read_text())
        document["tag"] = "a..b"
        _write(renamed / "release.json", document)
        problems = self._refused_by_verify(renamed)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("release.json names no valid tag", problems[0])
        for rev, expected in (
            ("no-such-rev", "is not a commit in"),
            ("-x", "is not a commit, tag or branch"),
        ):
            with self.subTest(rev=rev):
                problems = self._refused_by_verify(self.out, at=rev)
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(expected, problems[0])

    def _refused_by_verify(self, directory: Path, at: str = "HEAD") -> list[str]:
        with _quiet(), self.assertRaises(release.ReleaseError) as caught:
            release.verify(self.die.layout, directory, at=at)
        return caught.exception.problems

    def test_usage_errors_exit_two_and_a_check_on_main_clears_the_standing_die(self):
        with (
            contextlib.redirect_stdout(io.StringIO()) as sink,
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as raised,
        ):
            release.main(["--layout", str(self.die.layout)])
        self.assertEqual(raised.exception.code, 2)
        self.assertEqual(sink.getvalue(), "")
        code, said = _main("--layout", str(LAYOUT), "check")
        self.assertEqual(code, 0, said)
        self.assertIn(STANDING["gds"]["sha256"], said)
        self.assertIn("releasable", said)


if __name__ == "__main__":
    unittest.main()
