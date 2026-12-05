"""layout/ pin, evidence-record, shard-recording and die-consistency checks
(issue #4)."""

import contextlib
import datetime as dt
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from layout import records, spot, spot_record, toolchain_pin

REPO = Path(__file__).resolve().parents[1]
LAYOUT = REPO / "layout"

PRECHECK_COMMIT = ("wafer_space", "precheck", "commit")
OPEN_PDKS_COMMIT = ("wafer_space", "pdk", "open_pdks_commit")
# The known empty wafer.space template die (build 20261126-130323-f191663-template),
# whose example counter core has no netlist source in this repository.
TEMPLATE_DIE_SHA256 = (
    "6a97d4cbd25f4feccf44ed9ac0887d6254208b83050c3e8934672e35d3e8a8a8"
)

KLT_HELP = """usage: klt [-h] [--version] <command> ...

Tools for AI agents to work with IC layout.

positional arguments:
  <command>
    stats               report area, density, and polygon/vertex counts of a
                        GDSII/OASIS stream
    drc                 run a headless DRC deck against a GDSII/OASIS stream
    functional-verification
                        run a cocotb regression against Icarus/Verilator
    cells               report the cell hierarchy of a GDSII/OASIS stream
    diff                compare two GDSII/OASIS streams for equal geometry,
                        labels and hierarchy
    artifact            put/get/verify/delete evidence bytes in the fleet
                        artifact store by sha256, with a committed manifest
    gen                 run a named layout generator against a JSON params
                        object and PDK reference
    extract             extract a schematic-equivalent netlist from a
                        GDSII/OASIS stream
    lvs                 compare an extracted/reference netlist pair and
                        report mismatches
    socket-check        check a GDSII/OASIS stream against a socket/template
                        descriptor
    lef-abstract        emit a LEF abstract (MACRO/PIN/OBS) from a layout +
                        socket descriptor

options:
  -h, --help            show this help message and exit
"""


class PinFileTests(unittest.TestCase):
    def test_committed_pins_validate(self):
        pins = toolchain_pin.load(LAYOUT)
        self.assertEqual(pins["klt_required_commands"][0], "drc")
        self.assertIn("lvs", pins["klt_required_commands"], "issue #91: the die check runs klt lvs")
        upstream = pins["wafer_space"]
        self.assertEqual(
            upstream["template"]["commit"], "d99f6e1ba14e549e80d5d83e113fbd82ed37ed5c"
        )
        self.assertEqual(
            upstream["precheck"]["commit"], "9b4e7dab6af073d02b81ecc368069540d2f67db9"
        )
        self.assertEqual(pins["die"]["width_um"], 3932)
        self.assertEqual(pins["die"]["height_um"], 5122)

    def test_klt_pin_is_self_consistent(self):
        pins = toolchain_pin.load(LAYOUT)
        self.assertTrue(
            pins["klt_install"].endswith("@" + pins["klt_last_verified_commit"])
        )

    def test_load_drops_the_underscore_commentary(self):
        raw = json.loads((LAYOUT / "toolchain.json").read_text())
        self.assertTrue(any(k.startswith("_") for k in raw), "no _ key to strip")
        self.assertEqual(
            [k for k in toolchain_pin.load(LAYOUT) if k.startswith("_")], []
        )

    def _invalid(self, pins):
        if not isinstance(pins, str):
            pins = json.dumps(pins)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "toolchain.json"
            path.write_text(pins)
            with self.assertRaises(toolchain_pin.PinError) as caught:
                toolchain_pin.load(path.parent)
        return str(caught.exception)

    def _pins(self, **changes):
        return {**toolchain_pin.load(LAYOUT), **changes}

    def test_duplicate_key_is_rejected(self):
        message = self._invalid('{"klt_install": "a", "klt_install": "b"}')
        self.assertIn("duplicate", message)
        self.assertIn("klt_install", message)

    def test_unknown_key_is_rejected(self):
        self.assertIn(
            "klt_required_command", self._invalid({"klt_required_command": ["drc"]})
        )

    def test_missing_key_is_rejected(self):
        self.assertIn("missing required key 'klt_install'", self._invalid({}))

    def test_short_commit_is_rejected(self):
        message = self._invalid(self._pins(klt_last_verified_commit="046ba74"))
        self.assertIn("klt_last_verified_commit", message)

    def test_install_and_verified_commit_must_move_together(self):
        message = self._invalid(self._pins(klt_install="git+https://x/y@" + "0" * 40))
        self.assertIn("update both together", message)

    def test_the_diecheck_pins_mirror_the_precheck_and_pin_the_census(self):
        """The ruling of 2026-12-05: the verdict decks are the precheck's
        selection, CUP among them switched off, and the census pin is the
        stock pad ring's measurement."""
        pins = toolchain_pin.load(LAYOUT)
        decks = pins["diecheck"]["decks"]
        self.assertEqual(decks, {"drc": "all,-antenna,-density,-cup", "density": "density", "antenna": "antenna", "cup": "cup"})
        census = pins["diecheck"]["cup_census"]
        self.assertEqual(census["rule"], "CUP.3")
        self.assertGreaterEqual(census["flat_markers"], census["report_items"])
        self.assertEqual(
            pins["wafer_space"]["precheck"]["commit"], "9b4e7dab6af073d02b81ecc368069540d2f67db9"
        )

    def test_a_pin_file_from_before_the_census_still_validates(self):
        without = {k: v for k, v in toolchain_pin.load(LAYOUT).items() if k != "diecheck"}
        self.assertEqual(toolchain_pin.validate(without), without)

    def test_the_diecheck_pins_are_validated_when_present(self):
        for what, change, message in (
            ("no cup deck", lambda block: block["decks"].pop("cup"), "missing required key 'cup'"),
            ("no census at all", lambda block: block.pop("cup_census"), "missing required key 'cup_census'"),
            ("no digest", lambda block: block["cup_census"].pop("flat_sha256"), "missing required key 'flat_sha256'"),
            ("fewer flat markers than items", lambda block: block["cup_census"].update(flat_markers=3), "a marker is at least itself"),
            ("a negative count", lambda block: block["cup_census"].update(report_items=-1), "a non-negative integer"),
            ("a short digest", lambda block: block["cup_census"].update(flat_sha256="abc"), "a 64-hex sha256"),
            ("a boolean count", lambda block: block["cup_census"].update(report_items=True), "a non-negative integer"),
        ):
            with self.subTest(what=what):
                pins = toolchain_pin.load(LAYOUT)
                change(pins["diecheck"])
                self.assertIn(message, self._invalid(pins))

    def test_missing_klt_command_is_named(self):
        pins = {"klt_required_commands": ["drc", "lvs", "stats", "nope", "report", "cells"]}
        self.assertEqual(
            toolchain_pin.missing_klt_commands(pins, KLT_HELP), ["nope", "report"]
        )
        listed = toolchain_pin.klt_subcommands(KLT_HELP)
        self.assertIn("functional-verification", listed)
        self.assertNotIn("run", listed)

    def test_check_fails_loudly_on_a_missing_pinned_command(self):
        trimmed = KLT_HELP.replace(
            "    artifact            ", "    zrtifact            "
        )
        err = io.StringIO()
        rc = toolchain_pin.main(["--check"], help_text=trimmed, stderr=err)
        self.assertEqual(rc, 1)
        self.assertIn("'artifact'", err.getvalue())
        self.assertIn(
            "uv tool install " + toolchain_pin.load(LAYOUT)["klt_install"],
            err.getvalue(),
        )

    def test_check_passes_when_every_pinned_command_is_listed(self):
        out = io.StringIO()
        self.assertEqual(
            toolchain_pin.main(["--check"], help_text=KLT_HELP, stdout=out), 0
        )
        self.assertIn("toolchain.json: OK", out.getvalue())

    def test_report_returns_the_pins_it_checked(self):
        out = io.StringIO()
        rc, pins = toolchain_pin.report(help_text=KLT_HELP, stdout=out)
        self.assertEqual(rc, 0)
        self.assertEqual(pins, toolchain_pin.load(LAYOUT))
        self.assertIn("toolchain.json: OK", out.getvalue())
        precheck = pins["wafer_space"]["precheck"]["commit"][:7]
        self.assertIn(f"  precheck {precheck}", out.getvalue())

    def test_report_keeps_the_pins_when_a_pinned_command_is_missing(self):
        trimmed = KLT_HELP.replace(
            "    artifact            ", "    zrtifact            "
        )
        err = io.StringIO()
        rc, pins = toolchain_pin.report(help_text=trimmed, stderr=err)
        self.assertEqual(rc, 1)
        self.assertEqual(pins, toolchain_pin.load(LAYOUT))
        self.assertIn("'artifact'", err.getvalue())
        self.assertIn("uv tool install " + pins["klt_install"], err.getvalue())

    def test_report_returns_no_pins_when_the_check_fails(self):
        err = io.StringIO()
        rc, pins = toolchain_pin.report(klt="/nonexistent/klt", stderr=err)
        self.assertEqual(rc, 1)
        self.assertIsNone(pins)
        self.assertIn("error: cannot run `/nonexistent/klt --help`", err.getvalue())

    def test_main_rejects_any_argv_but_check(self):
        out, err = io.StringIO(), io.StringIO()
        rc = toolchain_pin.main(["--check", "extra"], stdout=out, stderr=err)
        self.assertEqual(rc, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("usage: ", err.getvalue())
        self.assertIn("[--check]", err.getvalue())


class RecordTests(unittest.TestCase):
    def test_record_id_rejects_an_unsafe_label(self):
        when = dt.datetime(2026, 11, 26, 9, 30, tzinfo=dt.UTC)
        self.assertEqual(
            records.record_id(when, "ab12cd3", "control"),
            "20261126-093000-ab12cd3-control",
        )
        with self.assertRaises(ValueError):
            records.record_id(when, "ab12cd3", "../control")

    def test_record_is_append_only_and_its_evidence_is_hashed(self):
        with tempfile.TemporaryDirectory() as tmp:
            records_dir = Path(tmp)
            rid = records.record_id(
                dt.datetime(2026, 11, 26, 9, 30, tzinfo=dt.UTC),
                "ab12cd3",
                "control",
            )
            bundle = records.reserve(records_dir, rid)
            self.assertTrue((bundle / "INCOMPLETE").is_file())
            (bundle / "console.log").write_text("Precheck successfully completed.\n")
            record = {
                "schema": records.SCHEMA_PRECHECK,
                "record_id": rid,
                "status": "pass",
            }
            record["evidence"] = records.evidence(bundle)
            path = records.write_record(bundle, record)
            self.assertEqual(path, bundle / "record.md")
            self.assertFalse((bundle / "INCOMPLETE").exists())
            self.assertIn("**Status**: pass", path.read_text())
            with self.assertRaises(records.RecordExists):
                records.write_record(bundle, record)
            self.assertEqual(records.check_intact(bundle), [])
            (bundle / "console.log").write_text("edited after the fact")
            self.assertTrue(records.check_intact(bundle))


def _pin(pins: dict, path: tuple) -> object:
    at = pins
    for key in path:
        at = at[key]
    return at


def _set_pin(pins: dict, path: tuple, value) -> None:
    at = pins
    for key in path[:-1]:
        at = at[key]
    at[path[-1]] = value


class CommittedLayoutTests(unittest.TestCase):
    def test_every_committed_record_is_intact(self):
        found = 0
        for path in sorted(LAYOUT.glob("*/records/*/record.json")):
            found += 1
            with self.subTest(record=str(path.relative_to(REPO))):
                record = json.loads(path.read_text())
                self.assertIn(
                    record["status"], ("pass", "fail", "error"), record["status"]
                )
                self.assertEqual(records.check_intact(path.parent), [])
        self.assertGreater(found, 0, "no layout evidence records committed")

    def test_the_die_on_main_is_precheck_clean(self):
        self._assert_die_is_precheck_clean(LAYOUT)

    def test_the_die_on_main_is_diecheck_clean(self):
        """The die-check gate (issue #91): the GDS ``die.json`` names must have
        a passing die-check record of the same sha256.

        Keyed as the precheck gate is, on the die and never on record
        existence (issue #159): only the known empty template GDS
        (``TEMPLATE_DIE_SHA256``, whose counter core has no netlist source in
        this repo) is exempt when neither ``die.json`` nor any committed
        die-check record names it. Any populated die in ``die.json`` must name
        a passing die-check record of the same sha256; a ``fail`` or ``error``
        record for another GDS is evidence beside the die and leaves the
        template exemption intact.
        """
        self._assert_die_is_diecheck_clean(LAYOUT)

    def test_the_committed_die_is_one_gds_wherever_it_is_named(self):
        """The die is one GDS wherever it is named (#93): ``die.json``, the
        build record, the artifact entry it points at, the precheck record
        and the die-check record agree on the sha256 and on the byte count."""
        die = json.loads((LAYOUT / "die.json").read_text())
        self.assertEqual(die["artifact"]["manifest"], "layout/artifacts.json")
        seen = {"layout/die.json": (die["gds"]["sha256"], die["gds"]["bytes"])}
        build = json.loads(
            (LAYOUT / "build" / "records" / die["build_record"] / "record.json").read_text()
        )
        seen[f"build record {die['build_record']}"] = (
            build["gds"]["sha256"],
            build["gds"]["bytes"],
        )
        seen[f"build record {die['build_record']} artifact"] = (
            build["artifact"]["sha256"],
            build["artifact"]["size"],
        )
        precheck = json.loads(
            (LAYOUT / "precheck" / "records" / die["precheck_record"] / "record.json").read_text()
        )
        seen[f"precheck record {die['precheck_record']}"] = (
            precheck["input"]["sha256"],
            precheck["input"]["bytes"],
        )
        entries = {
            entry["name"]: entry
            for entry in json.loads((LAYOUT / "artifacts.json").read_text())["entries"]
        }
        entry = entries[die["artifact"]["name"]]
        seen[f"layout/artifacts.json {die['artifact']['name']}"] = (
            entry["sha256"],
            entry["size"],
        )
        if die.get("diecheck_record"):
            record = json.loads(
                (
                    LAYOUT / "diecheck" / "records" / die["diecheck_record"] / "record.json"
                ).read_text()
            )
            seen[f"die-check record {die['diecheck_record']}"] = (
                record["input"]["gds"]["sha256"],
                record["input"]["gds"]["bytes"],
            )
        self.assertEqual(
            len(set(seen.values())), 1, f"the die's GDS disagrees between {seen}"
        )

    def _assert_die_is_diecheck_clean(self, layout: Path) -> None:
        pointer = layout / "die.json"
        if not pointer.is_file():
            self.skipTest("no die recorded on this branch yet")
        die = json.loads(pointer.read_text())
        gds_sha = die["gds"]["sha256"]
        named = die.get("diecheck_record")
        own = self._diecheck_records_naming(layout, gds_sha)
        if not named and not own:
            if gds_sha == TEMPLATE_DIE_SHA256:
                self.skipTest(
                    f"no die-check record names the empty template {gds_sha[:12]} and "
                    "layout/die.json names none (issue #91): only the empty "
                    "template is exempt until a populated die is promoted"
                )
            self.fail(
                f"layout/die.json names no die-check record for populated die "
                f"{gds_sha[:12]} and no committed die-check record checks that GDS "
                f"(only the empty template {TEMPLATE_DIE_SHA256[:12]} is exempt). "
                "Run layout/diecheck/run.sh on the die's GDS and commit its "
                "passing record with --is-die, as layout/README.md (Keeping "
                "`main` precheck-clean) prescribes"
            )
        if not named:
            history = "; ".join(f"record {rid} is status {rec['status']}" for rid, rec in own)
            passing = [rid for rid, rec in own if rec["status"] == "pass"]
            if passing:
                self.fail(
                    f"layout/die.json names no die-check record for {gds_sha[:12]}: "
                    + history
                    + ". The die has a passing die check recorded but not pointed at, "
                    "so there is nothing to fix: set \"diecheck_record\" in "
                    f"layout/die.json to {passing[-1]}, the newest passing record for "
                    "this GDS, as layout/README.md (Keeping `main` precheck-clean) "
                    "prescribes"
                )
            self.fail(
                f"layout/die.json names no die-check record for {gds_sha[:12]}: "
                + history
                + ", so the die has no passing die check. Fix the findings, re-run "
                "layout/diecheck/run.sh on the die's GDS and commit its record "
                "with --is-die, as layout/README.md (Keeping `main` "
                "precheck-clean) prescribes"
            )
        path = layout / "diecheck" / "records" / named / "record.json"
        if not path.is_file():
            self.fail(f"layout/die.json names die-check record {named}, which is not committed")
        record = json.loads(path.read_text())
        self.assertEqual(
            record["status"],
            "pass",
            f"layout/die.json names die-check record {named}, which is status "
            f"{record['status']}: a failing die check is recorded, not pointed at",
        )
        self.assertEqual(
            record["input"]["gds"]["sha256"], gds_sha, f"die-check record {named} checked another GDS"
        )
        self.assertEqual(record["lvs"]["status"], "match")
        self.assertEqual(record["lvs"]["error_count"], 0)
        self.assertEqual(record["drc"]["violation_count"], 0)
        self.assertEqual(record["drc"]["status"], "clean", "a native deck needs its coverage asserted to be clean")
        self.assertEqual(record["check"]["exit_code"], 0, "klt lvs --check did not replay")
        opened = record["open_control"]["opened_net_entries"]
        self.assertTrue(opened, "the negative control did not mismatch on the opened pin")
        self._assert_census_held(layout, record, named)
        for stage in record["drc"].get("stages", ())[:3]:
            self.assertTrue(
                stage.get("clean") is True and stage.get("asserted") is True,
                f"die-check record {named}: deck selection {stage['stage']} is not a clean, "
                "asserted selection",
            )
            self.assertEqual(stage["violation_count"], 0)

    def _assert_census_held(self, layout: Path, record: dict, named: str) -> None:
        """The CUP census of a passing die check (operator ruling, 2026-12-05):
        it held, and under the deck selections and census pin the pin file
        holds now. A record from before the census (schema /1) passed with
        every deck clean, CUP included, and needs none."""
        census = record["drc"].get("cup_census")
        if census is None:
            return
        self.assertTrue(
            census["pass"],
            f"die-check record {named}: the CUP census did not hold: "
            + "; ".join(census.get("failures") or []),
        )
        pins = toolchain_pin.load(layout)["diecheck"]
        self.assertEqual(
            census["pin"],
            pins["cup_census"],
            f"die-check record {named} ran under a CUP census pin that has since moved",
        )
        self.assertEqual(
            record["drc"]["decks"],
            pins["decks"],
            f"die-check record {named} ran other deck selections than the pin file holds",
        )

    def test_the_diecheck_gate_needs_a_census_that_held_under_the_current_pin(self):
        """The operator ruling of 2026-12-05 narrows "no rule is waived" to
        the CUP deck on the stock pad cells. A passing die check therefore
        needs a census that held, under the deck selections and the census
        pin the pin file holds now, and every selection clean."""
        populated_sha = "1" * 64
        with tempfile.TemporaryDirectory() as tmp:
            layout = self._layout_with_die(tmp, populated_sha, prechecked=True)
            self._with_diecheck_record(layout, populated_sha)
            named = f"99999999-999999-pass-{populated_sha[:8]}"
            self._rewrite(layout / "die.json", lambda die: die.update(diecheck_record=named))
            self._assert_die_is_diecheck_clean(layout)
            record = layout / "diecheck" / "records" / named / "record.json"
            for what, change, message in (
                ("a census that did not hold", lambda r: r["drc"]["cup_census"].update({"pass": False, "failures": ["1 marker lies outside"]}), "the CUP census did not hold: 1 marker lies outside"),
                ("a census under a digest that moved", lambda r: r["drc"]["cup_census"]["pin"].update(flat_sha256="f" * 64), "ran under a CUP census pin that has since moved"),
                ("other deck selections", lambda r: r["drc"]["decks"].update(drc="all"), "ran other deck selections than the pin file holds"),
                ("a selection that is not clean", lambda r: r["drc"].update(stages=[{"stage": "density", "status": "violations", "violation_count": 1}]), "deck selection density is not a clean, asserted selection"),
                ("a selection whose categories were not asserted", lambda r: r["drc"].update(stages=[{"stage": "density", "clean": True, "asserted": False, "violation_count": 0}]), "deck selection density is not a clean, asserted selection"),
            ):
                with self.subTest(what=what):
                    original = json.loads(record.read_text())
                    self._rewrite(record, change)
                    with self.assertRaises(AssertionError) as caught:
                        self._assert_die_is_diecheck_clean(layout)
                    self.assertIn(message, str(caught.exception))
                    record.write_text(json.dumps(original))
            # A record from before the census passed with every deck clean,
            # CUP included: it needs no census.
            self._rewrite(record, lambda r: r["drc"].pop("cup_census"))
            self._assert_die_is_diecheck_clean(layout)
            self._rewrite(record, lambda r: r["drc"].pop("decks"))
            self._assert_die_is_diecheck_clean(layout)

    def _assert_die_is_precheck_clean(self, layout: Path) -> None:
        pointer = layout / "die.json"
        if not pointer.is_file():
            self.skipTest("no die recorded on this branch yet")
        die = json.loads(pointer.read_text())
        gds_sha = die["gds"]["sha256"]
        named = die.get("precheck_record")
        if not named:
            self.fail(
                f"layout/die.json names no precheck record for {gds_sha[:12]}: "
                "run layout/precheck/run.sh on the die's GDS and commit its "
                "passing record with --is-die, as layout/README.md (Keeping "
                "`main` precheck-clean) prescribes"
            )
        precheck = layout / "precheck" / "records" / named / "record.json"
        if not precheck.is_file():
            self.fail(
                f"layout/die.json names precheck record {named}, which is not committed"
            )
        record = json.loads(precheck.read_text())
        self.assertEqual(record["status"], "pass")
        self.assertEqual(record["input"]["sha256"], gds_sha)
        build_named = die.get("build_record")
        if not build_named:
            self.fail(f"layout/die.json names no build record for {gds_sha[:12]}")
        build_path = layout / "build" / "records" / build_named / "record.json"
        if not build_path.is_file():
            self.fail(
                f"layout/die.json names build record {build_named}, which is not committed"
            )
        build = json.loads(build_path.read_text())
        self.assertEqual(build["status"], "pass")
        self.assertEqual(build["gds"]["sha256"], gds_sha)
        stored = [
            e["sha256"]
            for e in json.loads((layout / "artifacts.json").read_text())["entries"]
        ]
        self.assertIn(
            gds_sha,
            stored,
            "the die's GDS is not retrievable from the artifact manifest",
        )
        moved = toolchain_pin.moved_precheck_pins(
            record.get("pins"), toolchain_pin.load(layout)
        )
        if moved:
            self.fail(
                f"layout/die.json names precheck record {die['precheck_record']}, "
                f"which does not vouch for the die under the pins "
                f"layout/toolchain.json holds now ({'; '.join(moved)}). Re-run the "
                "precheck on the die's GDS and commit the new record together with "
                "the pin bump, as layout/README.md (Keeping `main` precheck-clean) "
                "prescribes"
            )

    def _with_diecheck_record(
        self, layout: Path, sha: str, status: str = "pass", record_id: str = ""
    ) -> None:
        """Commit-shaped die-check record beside the standing copy's die."""
        bundle = layout / "diecheck" / "records" / (
            record_id or f"99999999-999999-{status}-{sha[:8]}"
        )
        bundle.mkdir(parents=True)
        pins = toolchain_pin.load(layout)["diecheck"]
        (bundle / "record.json").write_text(
            json.dumps(
                {
                    "status": status,
                    "input": {"gds": {"sha256": sha}},
                    "lvs": {"status": "match", "error_count": 0},
                    "drc": {
                        "violation_count": 0,
                        "status": "clean",
                        "decks": pins["decks"],
                        "cup_census": {"pass": True, "pin": pins["cup_census"], "failures": []},
                    },
                    "check": {"exit_code": 0},
                    "open_control": {"opened_net_entries": [{"net": {"reference": "OPEN_X_Y"}}]},
                }
            )
        )

    @staticmethod
    def _diecheck_records_naming(layout: Path, gds_sha: str) -> list:
        """Every committed die-check record whose GDS is ``gds_sha``, as
        ``(record_id, record)``, oldest first."""
        found = []
        for path in sorted((layout / "diecheck" / "records").glob("*/record.json")):
            record = json.loads(path.read_text())
            if ((record.get("input") or {}).get("gds") or {}).get("sha256") == gds_sha:
                found.append((path.parent.name, record))
        return found

    def _commit_fixture_record(self, layout: Path, name: str) -> str:
        """Lay a fixture record into ``layout`` the way a commit would."""
        bundle = layout / "diecheck" / "records" / json.loads(
            (FIXTURES / f"{name}.record.json").read_text()
        )["record_id"]
        bundle.mkdir(parents=True)
        for ext in ("json", "md"):
            shutil.copy2(FIXTURES / f"{name}.record.{ext}", bundle / f"record.{ext}")
        return bundle.name

    def test_the_diecheck_gate_keys_on_the_die_not_on_record_existence(self):
        """The empty template stays exempt alongside unrelated evidence.
        Once a record checks it or the pointer names a record, the pointer
        must name a passing check of the template's own GDS."""
        die_sha = TEMPLATE_DIE_SHA256
        other_sha = "f" * 64
        with tempfile.TemporaryDirectory() as tmp:
            layout = self._layout_with_die(tmp, die_sha, prechecked=True)
            with self.assertRaises(unittest.SkipTest):
                self._assert_die_is_diecheck_clean(layout)
            committed = self._commit_fixture_record(layout, "diecheck-fail")
            fixture = json.loads((layout / "diecheck" / "records" / committed / "record.json").read_text())
            self.assertEqual(fixture["status"], "fail")
            self.assertNotEqual(fixture["input"]["gds"]["sha256"], die_sha)
            with self.assertRaises(unittest.SkipTest):
                self._assert_die_is_diecheck_clean(layout)
            self._with_diecheck_record(layout, other_sha, status="fail")
            with self.assertRaises(unittest.SkipTest):
                self._assert_die_is_diecheck_clean(layout)
            self._with_diecheck_record(layout, die_sha, status="fail")
            with self.assertRaises(AssertionError) as caught:
                self._assert_die_is_diecheck_clean(layout)
            self.assertIn("names no die-check record", str(caught.exception))
            self.assertIn(f"record 99999999-999999-fail-{die_sha[:8]} is status fail", str(caught.exception))
            self._rewrite(layout / "die.json", lambda die: die.update(diecheck_record="99999999-999999-pass-absent"))
            with self.assertRaises(AssertionError) as caught:
                self._assert_die_is_diecheck_clean(layout)
            self.assertIn("99999999-999999-pass-absent, which is not committed", str(caught.exception))
            self._with_diecheck_record(layout, other_sha)
            other = f"99999999-999999-pass-{other_sha[:8]}"
            self._rewrite(layout / "die.json", lambda die: die.update(diecheck_record=other))
            with self.assertRaises(AssertionError) as caught:
                self._assert_die_is_diecheck_clean(layout)
            self.assertIn(f"die-check record {other} checked another GDS", str(caught.exception))
            named = f"99999999-999999-fail-{die_sha[:8]}"
            self._rewrite(layout / "die.json", lambda die: die.update(diecheck_record=named))
            with self.assertRaises(AssertionError) as caught:
                self._assert_die_is_diecheck_clean(layout)
            self.assertIn(f"die-check record {named}, which is status fail", str(caught.exception))
            self._rewrite(layout / "diecheck" / "records" / named / "record.json", lambda r: r.update(status="pass"))
            self._assert_die_is_diecheck_clean(layout)
            self._rewrite(layout / "diecheck" / "records" / named / "record.json", lambda r: r["drc"].update(status="coverage_unknown"))
            with self.assertRaises(AssertionError) as caught:
                self._assert_die_is_diecheck_clean(layout)
            self.assertIn("coverage asserted", str(caught.exception))

    def test_the_diecheck_gate_points_at_a_passing_record_die_json_does_not_name(self):
        """Issue #165: with ``die.json`` naming no die-check record the gate
        fails either way, but once a committed record for the die's own sha256
        passed there is nothing to fix, so the failure names that record and
        says to point ``die.json`` at it. Only when no record for the die
        passed does the fix-the-findings wording stand."""
        die_sha = json.loads((LAYOUT / "die.json").read_text())["gds"]["sha256"]
        failed = f"99999999-999999-fail-{die_sha[:8]}"
        passed = f"99999999-999999-pass-{die_sha[:8]}"
        older = f"00000000-000000-pass-{die_sha[:8]}"
        for what, committed, remedy in (
            ("a passing record", ((passed, "pass"),), passed),
            ("a failed then a passing record", ((failed, "fail"), (passed, "pass")), passed),
            ("two passing records", ((older, "pass"), (passed, "pass")), passed),
            ("only a failed record", ((failed, "fail"),), None),
        ):
            with self.subTest(records=what), tempfile.TemporaryDirectory() as tmp:
                layout = self._standing_copy(tmp)
                self._rewrite(layout / "die.json", lambda die: die.update(diecheck_record=None))
                shutil.rmtree(layout / "diecheck" / "records", ignore_errors=True)
                for rid, status in committed:
                    self._with_diecheck_record(layout, die_sha, status=status, record_id=rid)
                with self.assertRaises(AssertionError) as caught:
                    self._assert_die_is_diecheck_clean(layout)
                message = str(caught.exception)
                self.assertIn(f"layout/die.json names no die-check record for {die_sha[:12]}", message)
                for rid, status in committed:
                    self.assertIn(f"record {rid} is status {status}", message)
                if remedy is None:
                    self.assertEqual(
                        message,
                        f"layout/die.json names no die-check record for {die_sha[:12]}: "
                        f"record {failed} is status fail, so the die has no passing die "
                        "check. Fix the findings, re-run layout/diecheck/run.sh on the "
                        "die's GDS and commit its record with --is-die, as "
                        "layout/README.md (Keeping `main` precheck-clean) prescribes",
                    )
                    continue
                self.assertNotIn("no passing die check", message)
                self.assertNotIn("Fix the findings", message)
                self.assertIn(
                    f'set "diecheck_record" in layout/die.json to {remedy}, '
                    "the newest passing record for this GDS",
                    message,
                )
                self._rewrite(layout / "die.json", lambda die: die.update(diecheck_record=remedy))
                self._assert_die_is_diecheck_clean(layout)

    def _layout_with_die(self, tmp: str, sha: str, *, prechecked: bool = False) -> Path:
        """Make a die and matching records independently of the standing die."""
        layout = Path(tmp)
        shutil.copy2(LAYOUT / "toolchain.json", layout / "toolchain.json")
        build_id = f"99999999-999999-build-{sha[:8]}"
        build_bundle = layout / "build" / "records" / build_id
        build_bundle.mkdir(parents=True)
        gds = {"name": "chip_top.gds", "sha256": sha, "bytes": 1}
        (build_bundle / "record.json").write_text(
            json.dumps({"status": "pass", "gds": gds}) + "\n"
        )
        artifact = f"build/{build_id}/chip_top.gds"
        entry = {"sha256": sha, "size": 1, "kind": "evidence", "name": artifact}
        (layout / "artifacts.json").write_text(json.dumps({"entries": [entry]}) + "\n")
        die = {
            "gds": gds,
            "artifact": {"manifest": "layout/artifacts.json", "name": artifact},
            "build_record": build_id,
            "precheck_record": self._with_precheck_record(layout, sha) if prechecked else None,
            "diecheck_record": None,
        }
        (layout / "die.json").write_text(json.dumps(die) + "\n")
        return layout

    def _with_precheck_record(
        self, layout: Path, sha: str, status: str = "pass", record_id: str = ""
    ) -> str:
        rid = record_id or f"99999999-999999-precheck-{status}-{sha[:8]}"
        bundle = layout / "precheck" / "records" / rid
        bundle.mkdir(parents=True, exist_ok=True)
        pins = toolchain_pin.load(layout)
        (bundle / "record.json").write_text(
            json.dumps(
                {
                    "status": status,
                    "input": {"sha256": sha},
                    "pins": {
                        "wafer_space": {
                            "precheck": {"commit": pins["wafer_space"]["precheck"]["commit"]},
                            "pdk": {"open_pdks_commit": pins["wafer_space"]["pdk"]["open_pdks_commit"]},
                        }
                    },
                }
            )
            + "\n"
        )
        return rid

    def test_populated_die_requires_passing_precheck_and_diecheck_records(self):
        """Issue #91: only the known empty template GDS is exempt when neither
        ``die.json`` nor any committed die-check record names it. A populated
        die pointer must supply passing precheck and die-check records for its
        own sha256; unrelated evidence beside the template stays exempt, while
        missing, stale or failing records on a populated die fail."""
        template_sha = TEMPLATE_DIE_SHA256
        populated_sha = "1" * 64
        stale_sha = "2" * 64
        unrelated_sha = "3" * 64

        # 1. Known empty template with unrelated failing and summaryless error
        # evidence beside it: precheck passes, die-check skips.
        with tempfile.TemporaryDirectory() as tmp:
            layout = self._layout_with_die(tmp, template_sha, prechecked=True)
            self._commit_fixture_record(layout, "diecheck-fail")
            self._with_diecheck_record(layout, unrelated_sha, status="fail")
            err_bundle = layout / "diecheck" / "records" / "99999999-999999-err-summaryless"
            err_bundle.mkdir(parents=True)
            (err_bundle / "record.json").write_text(json.dumps({"status": "error"}) + "\n")
            self._assert_die_is_precheck_clean(layout)
            with self.assertRaises(unittest.SkipTest):
                self._assert_die_is_diecheck_clean(layout)

        # 2. New populated GDS with no records (empty record dir and unrelated
        # evidence): both precheck and die-check gates fail instead of skipping.
        for with_unrelated in (False, True):
            with self.subTest(populated_without_records=with_unrelated), tempfile.TemporaryDirectory() as tmp:
                layout = self._layout_with_die(tmp, populated_sha)
                if with_unrelated:
                    self._commit_fixture_record(layout, "diecheck-fail")
                    self._with_diecheck_record(layout, unrelated_sha, status="fail")
                with self.assertRaises(AssertionError) as pre_err:
                    self._assert_die_is_precheck_clean(layout)
                self.assertIn("names no precheck record", str(pre_err.exception))
                with self.assertRaises(AssertionError) as die_err:
                    self._assert_die_is_diecheck_clean(layout)
                self.assertIn(populated_sha[:12], str(die_err.exception))
                self.assertIn(template_sha[:12], str(die_err.exception))

        # 3. Stale, failing and matching records for a populated GDS.
        with tempfile.TemporaryDirectory() as tmp:
            layout = self._layout_with_die(tmp, populated_sha)

            # Uncommitted named records fail cleanly.
            self._rewrite(
                layout / "die.json",
                lambda die: die.update(precheck_record="absent-pre", diecheck_record="absent-die"),
            )
            with self.assertRaises(AssertionError) as pre_err:
                self._assert_die_is_precheck_clean(layout)
            self.assertIn("absent-pre, which is not committed", str(pre_err.exception))
            with self.assertRaises(AssertionError) as die_err:
                self._assert_die_is_diecheck_clean(layout)
            self.assertIn("absent-die, which is not committed", str(die_err.exception))

            # Stale records (passing records for another GDS sha256) fail both gates.
            stale_pre = self._with_precheck_record(layout, stale_sha, status="pass")
            self._with_diecheck_record(layout, stale_sha, status="pass")
            stale_die = f"99999999-999999-pass-{stale_sha[:8]}"
            self._rewrite(
                layout / "die.json",
                lambda die: die.update(precheck_record=stale_pre, diecheck_record=stale_die),
            )
            with self.assertRaises(AssertionError):
                self._assert_die_is_precheck_clean(layout)
            with self.assertRaises(AssertionError) as die_err:
                self._assert_die_is_diecheck_clean(layout)
            self.assertIn("checked another GDS", str(die_err.exception))

            # Failing / error records for the populated GDS fail both gates.
            for bad_status in ("fail", "error"):
                bad_pre = self._with_precheck_record(layout, populated_sha, status=bad_status)
                bad_die = f"99999999-999999-{bad_status}-{populated_sha[:8]}"
                self._with_diecheck_record(layout, populated_sha, status=bad_status, record_id=bad_die)
                self._rewrite(
                    layout / "die.json",
                    lambda die, p=bad_pre, d=bad_die: die.update(
                        precheck_record=p, diecheck_record=d
                    ),
                )
                with self.assertRaises(AssertionError):
                    self._assert_die_is_precheck_clean(layout)
                with self.assertRaises(AssertionError) as die_err:
                    self._assert_die_is_diecheck_clean(layout)
                self.assertIn(f"is status {bad_status}", str(die_err.exception))

            # Matching passing records for the populated GDS satisfy both gates,
            # while a stale pin or drifted LVS replay fails again.
            good_pre = self._with_precheck_record(layout, populated_sha, status="pass")
            good_die = f"99999999-999999-pass-{populated_sha[:8]}"
            self._with_diecheck_record(layout, populated_sha, status="pass", record_id=good_die)
            self._rewrite(
                layout / "die.json",
                lambda die: die.update(precheck_record=good_pre, diecheck_record=good_die),
            )
            self._assert_die_is_precheck_clean(layout)
            self._assert_die_is_diecheck_clean(layout)

            self._rewrite(
                layout / "toolchain.json",
                lambda pins: _set_pin(
                    pins, OPEN_PDKS_COMMIT, self._bumped(_pin(pins, OPEN_PDKS_COMMIT))
                ),
            )
            with self.assertRaises(AssertionError) as pre_err:
                self._assert_die_is_precheck_clean(layout)
            self.assertIn("open_pdks_commit moved", str(pre_err.exception))

            self._rewrite(
                layout / "diecheck" / "records" / good_die / "record.json",
                lambda r: r["check"].update(exit_code=3),
            )
            with self.assertRaises(AssertionError) as die_err:
                self._assert_die_is_diecheck_clean(layout)
            self.assertIn("did not replay", str(die_err.exception))

    def _standing_copy(self, tmp) -> Path:
        """A temp copy of what the die gate reads, its record holding the pin
        file's precheck pins, so that nothing but a test's own change fails.

        A committed record is append-only, so the gate is proven on a copy.
        """
        copy = Path(tmp) / "layout"
        inputs = [
            LAYOUT / name for name in ("die.json", "toolchain.json", "artifacts.json")
        ]
        inputs += sorted(LAYOUT.glob("*/records/*/record.json"))
        for path in inputs:
            target = copy / path.relative_to(LAYOUT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
        pins = toolchain_pin.load(copy)

        def agree(record):
            for path in toolchain_pin.PRECHECK_PINS:
                _set_pin(record["pins"], path, _pin(pins, path))

        self._rewrite(self._die_record(copy), agree)
        return copy

    @staticmethod
    def _rewrite(path: Path, change) -> None:
        data = json.loads(path.read_text())
        change(data)
        path.write_text(json.dumps(data, indent=2) + "\n")

    @staticmethod
    def _bumped(sha: str) -> str:
        return sha[:-1] + ("0" if sha[-1] != "0" else "1")

    def _die_record(self, layout: Path) -> Path:
        die = json.loads((layout / "die.json").read_text())
        return layout / "precheck" / "records" / die["precheck_record"] / "record.json"

    def test_exactly_the_precheck_and_pdk_pins_are_compared(self):
        self.assertEqual(
            toolchain_pin.PRECHECK_PINS, (PRECHECK_COMMIT, OPEN_PDKS_COMMIT)
        )

    def test_the_gate_rejects_a_die_prechecked_under_a_moved_pin(self):
        for path in (PRECHECK_COMMIT, OPEN_PDKS_COMMIT):
            name = ".".join(path)
            other = next(
                ".".join(p) for p in (PRECHECK_COMMIT, OPEN_PDKS_COMMIT) if p != path
            )
            with self.subTest(pin=name), tempfile.TemporaryDirectory() as tmp:
                layout = self._standing_copy(tmp)

                def bump(pins):
                    _set_pin(pins, path, self._bumped(_pin(pins, path)))

                self._rewrite(layout / "toolchain.json", bump)
                with self.assertRaises(AssertionError) as caught:
                    self._assert_die_is_precheck_clean(layout)
                message = str(caught.exception)
                self.assertIn(f"{name} moved", message)
                self.assertIn(_pin(toolchain_pin.load(layout), path), message)
                self.assertNotIn(f"{other} moved", message)
                self.assertIn("Re-run the precheck", message)
                self.assertIn("commit the new record", message)
                self.assertIn("layout/README.md", message)

    def test_the_gate_rejects_a_record_that_does_not_name_its_pins(self):
        cases = {
            "no pins block": (
                lambda record: record.pop("pins"),
                (PRECHECK_COMMIT, OPEN_PDKS_COMMIT),
            ),
            "no pdk commit": (
                lambda record: record["pins"]["wafer_space"]["pdk"].pop(
                    "open_pdks_commit"
                ),
                (OPEN_PDKS_COMMIT,),
            ),
        }
        for what, (remove, unnamed) in cases.items():
            with self.subTest(missing=what), tempfile.TemporaryDirectory() as tmp:
                layout = self._standing_copy(tmp)
                self._rewrite(self._die_record(layout), remove)
                with self.assertRaises(AssertionError) as caught:
                    self._assert_die_is_precheck_clean(layout)
                message = str(caught.exception)
                self.assertIn("Re-run the precheck", message)
                for path in (PRECHECK_COMMIT, OPEN_PDKS_COMMIT):
                    self.assertEqual(
                        f"{'.'.join(path)}: the record does not name it" in message,
                        path in unnamed,
                    )

    def test_a_template_pin_bump_alone_does_not_fail_the_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            layout = self._standing_copy(tmp)
            path = ("wafer_space", "template", "commit")

            def bump(pins):
                _set_pin(pins, path, self._bumped(_pin(pins, path)))

            self._rewrite(layout / "toolchain.json", bump)
            self._assert_die_is_precheck_clean(layout)

    def test_a_pin_bump_lands_with_a_record_prechecked_under_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            layout = self._standing_copy(tmp)
            old = self._die_record(layout)
            new = old.parent.with_name("99999999-999999-fffffff0-die") / old.name

            def bump(pins):
                _set_pin(
                    pins, PRECHECK_COMMIT, self._bumped(_pin(pins, PRECHECK_COMMIT))
                )

            self._rewrite(layout / "toolchain.json", bump)
            with self.assertRaises(AssertionError):
                self._assert_die_is_precheck_clean(layout)

            record = json.loads(old.read_text())
            record["record_id"] = new.parent.name
            _set_pin(
                record["pins"],
                PRECHECK_COMMIT,
                _pin(toolchain_pin.load(layout), PRECHECK_COMMIT),
            )
            new.parent.mkdir()
            new.write_text(json.dumps(record, indent=2) + "\n")

            def repoint(die):
                die["precheck_record"] = new.parent.name

            self._rewrite(layout / "die.json", repoint)
            self._assert_die_is_precheck_clean(layout)


FIXTURES = REPO / "verification" / "fixtures"
SHARD_WHEN = dt.datetime(2026, 11, 26, 9, 30, tzinfo=dt.UTC)
SHARD_COMMIT = "ab12cd3" + "0" * 33
GDS_BYTES = b"stub chip_top.gds bytes\n"
GDS_SHA = hashlib.sha256(GDS_BYTES).hexdigest()
SHARD_PINS = {
    "die": {
        "top": "chip_top",
        "slot": "1x1",
        "width_um": 3932,
        "height_um": 5122,
        "dbu_um": 0.001,
    },
    "klt_install": "git+https://github.com/2AMLogic/klayout-tools@" + "0" * 40,
}
KLT_STATS = {
    "bbox_um": {
        "left": 0.0,
        "bottom": 0.0,
        "right": 3932.0,
        "top": 5122.0,
        "width": 3932.0,
        "height": 5122.0,
    },
    "top_cell": "chip_top",
    "dbu_um": 0.001,
    "geometry_digest": "sha256:" + "1" * 64,
}
RUN_DONE = {
    "exit_code": 0,
    "wall_seconds": 6533,
    "instance_type": "m6i.4xlarge",
    "image_id": "ami-08688417b66e0c74d",
    "retry_count": 0,
    "started_at": "2026-11-26T09:20:01Z",
}
STATUS_DONE = {"state": "done", "failure_reason": None}
STATUS_RECLAIMED = {"state": "interrupted", "failure_reason": "spot reclaim"}
# What a collected shard says about itself when its group was submitted from
# another checkout: run.json names the commit and tarball, status.json the job.
RECOVERED_RUN = {"commit": SHARD_COMMIT, "input_sha256": {"source_tarball": "b" * 64}}
RECOVERED_STATUS = {
    "state": "done",
    "failure_reason": None,
    "job_id": "g-s00",
    "lifecycle": "spot",
    "started_at": "2026-11-26T09:20:01Z",
}
BUILD_JOB = {
    "make": {
        "PAD": "gf180mcu_fd_io",
        "SCL": "gf180mcu_fd_sc_mcu7t5v0",
        "SLOT": "1x1",
        "SRAM": "gf180mcu_fd_ip_sram",
    },
    "target": "librelane-condensed",
    "tools": {"librelane": "3.1.0.dev3", "nix": "nix (Nix) 2.28.4"},
    "metrics": {"design__instance__count": 251807, "design__violations": 0},
    "pass": True,
}
PRECHECK_JOB = {
    "input": {"name": "die.gds", "sha256": GDS_SHA, "bytes": len(GDS_BYTES)},
    "options": {
        "cob": False,
        "id": "FFFFFFFF",
        "slot": "1x1",
        "threads": 2,
        "top": "chip_top",
        "workers": "8",
    },
    "tools": {"klayout": "KLayout 0.30.12", "nix": "nix (Nix) 2.28.4"},
    "pdk_open_pdks_observed": ["open_pdks " + "0" * 40],
    "metrics": {"klayout__drc_error__count": 0, "magic__drc_error__count": 0},
    "wall_seconds": {"precheck die.gds id=FFFFFFFF threads=2 workers=8 cob=0": 5117},
    "image": {"profile": "heavy", "schema": "eda-batch-image/1"},
    "run_tag": "RUN_2026-11-26_13-44-39",
    "pass": True,
}
DEF_BYTES = b"stub routed.def bytes\n"
DEF_SHA = hashlib.sha256(DEF_BYTES).hexdigest()
DECK = {"klt_version": "0.9.2", "klayout_version": "0.30.12", "deck": "gf180mcu", "deck_content_hash": "sha256:" + "c" * 64, "pdk": None}
NATIVE_DECK = {**DECK, "deck": "gf180mcu.drc", "pdk": "open_pdks " + "0" * 40}
DECKS = {"drc": "all,-antenna,-density,-cup", "density": "density", "antenna": "antenna", "cup": "cup"}
CUP_ITEMS = {"Bondpad_5LM": 58, "chip_top": 522, "gf180mcu_fd_io__bi_24t": 116}
CUP_PIN = {"rule": "CUP.3", "report_items": 696, "flat_markers": 6438, "flat_sha256": "a" * 64}
# The pins of a tree that carries the census: the staged shard ran with them.
SHARD_PINS["diecheck"] = {"decks": DECKS, "cup_census": CUP_PIN}
CENSUS = {
    "schema": "gf180-cryo-char.layout.cup-census/1",
    "pass": True,
    "rule": "CUP.3",
    "pad_library": "gf180mcu_fd_io",
    "top": "chip_top",
    "report": {
        "path": "drc-cup.json",
        "dbu_um": 0.001,
        "items": 696,
        "rule_counts": {"CUP.3": 696},
        "by_cell": CUP_ITEMS,
    },
    "pads": {"instances": 1140, "hierarchy_cells": 932},
    "flat": {"markers": 6438, "distinct_geometries": 4292, "sha256": "a" * 64},
    "library": {
        "path": "$PDK_ROOT/gf180mcuD/libs.ref/gf180mcu_fd_io/gds/gf180mcu_fd_io.gds",
        "sha256": "b" * 64,
        "cells": 962,
        "compared": 932,
        "layers": [[37, 0], [167, 5], [34, 0], [36, 0], [42, 0], [46, 0], [81, 0]],
        "modified": {},
    },
    "pin": dict(CUP_PIN),
    "failures": [],
    "outside": [],
    "unattributed": [],
}


# The registry's 177 decks: each selection asserts its own categories and
# lists the decks it leaves out.
SELECTIONS = {
    "drc": (737, 162, 15), "density": (1, 1, 176), "antenna": (24, 13, 164), "cup": (2, 1, 176),
}


def deck_stage(stage, *, status="clean_partial", exit_code=0, rule_counts=None, count=0):
    """One ``klt drc`` invocation as ``diecheck.json`` records it: klt calls
    a selection that found nothing ``clean_partial``, and the summary's
    ``clean`` says whether the die check counts it."""
    categories, selected, omitted = SELECTIONS[stage]
    return {
        "stage": stage,
        "decks": DECKS[stage],
        "report": "drc.json" if stage == "drc" else f"drc-{stage}.json",
        "status": status,
        "exit_code": exit_code,
        "budget_s": 0,
        "engine": "klayout",
        "violation_count": count,
        "rule_counts": rule_counts or {},
        "clean": status in ("clean", "clean_partial") and count == 0,
        "asserted": True,
        "categories": categories,
        "selected_decks": selected,
        "omitted_decks": omitted,
        "provenance": NATIVE_DECK,
    }


def cup_violations():
    """The CUP deck's 696 report items, as klt lists them: a rule, the cell
    whose frame the marker is in, and its box."""
    items = []
    for cell, count in CUP_ITEMS.items():
        items += [
            {"rule": "CUP.3", "cell": cell, "bbox": {"left": 5040 + 2000 * n, "bottom": 2290, "right": 5340 + 2000 * n, "top": 61600}}
            for n in range(count)
        ]
    return items


def drc_block(stages=None, census=None):
    """``diecheck.json``'s ``drc``: the verdict over the precheck's three
    deck selections, every invocation's own verdict, and the census."""
    stages = stages or [deck_stage(stage) for stage in ("drc", "density", "antenna")]
    stages += [deck_stage("cup", status="violations", exit_code=3, rule_counts={"CUP.3": 696}, count=696)]
    timed = [stage for stage in stages[:3] if stage["status"] == "timeout"]
    unclean = [stage for stage in stages[:3] if not stage["clean"]]
    rules = {}
    for stage in stages[:3]:
        for rule, count in stage["rule_counts"].items():
            rules[rule] = rules.get(rule, 0) + count
    return {
        "status": "timeout" if timed else (unclean[0]["status"] if unclean else "clean"),
        "exit_code": next((stage["exit_code"] for stage in stages[:3] if stage["exit_code"] != 0), 0),
        "engine": "klayout",
        "violation_count": None if timed else sum(stage["violation_count"] for stage in stages[:3]),
        "rule_counts": None if timed else dict(sorted(rules.items())),
        "categories": None if timed else sum(stage["categories"] for stage in stages[:3]),
        "provenance": None if stages[0]["status"] == "timeout" else stages[0]["provenance"],
        "decks": DECKS,
        "stages": stages,
        "cup_census": CENSUS if census is None else census,
    }


DIECHECK_JOB = {
    "pass": True,
    "check": {"exit_code": 0, "open_exit_code": 0, "status": "match", "layout_scope": "repo"},
    "lvs": {
        "status": "match",
        "exit_code": 0,
        "mismatch_count": 0,
        "error_count": 0,
        "category_error_counts": {},
        "counts": {"nets": {"layout": 300, "reference": 300, "matched": 300}, "devices": {"layout": 0, "reference": 0, "matched": 0}, "pins": {"layout": 74, "reference": 74, "matched": 1200}},
        "abstracted_cells": [{"cell": "cryo_char_ctrl", "instance_count": 1, "pin_count": 114, "resolution_source": "in_cell_labels", "lef_path": None}],
        "provenance": DECK,
    },
    "open_control": {
        "break": "ctrl.clk",
        "exit_code": 3,
        "status": "mismatch",
        "mismatch_count": 1,
        "category_error_counts": {"net.merged": 1},
        "opened_net_entries": [{"category": "net.merged", "severity": "error", "net": {"layout": None, "reference": "OPEN_CTRL_CLK"}}],
    },
    "drc": drc_block(),
    "input": {"gds": {"name": "die.gds", "sha256": GDS_SHA, "bytes": len(GDS_BYTES)}, "def": {"name": "die.def", "sha256": DEF_SHA, "bytes": len(DEF_BYTES)}},
    "pins": {"gds_sha256": GDS_SHA, "abstract_cells": ["cryo_char_ctrl"], "unlabelled": ["sealring"], "terminals": 74},
    "options": {
        "drc": {"decks": DECKS, "variant": "gf180mcuD", "workers": 8},
        "netlist": {"label_layers": {"well": None}},
        "budget": {"lvs": 0, "drc": 0, "density": 0, "antenna": 0, "cup": 0},
    },
    "wall_seconds": {"klt lvs": 1800, "klt drc (drc)": 1500, "klt drc (density)": 400, "klt drc (antenna)": 500, "klt drc (cup)": 120},
    "image": {"profile": "heavy", "schema": "eda-batch-image/1"},
}
FAILING_DIECHECK_JOB = {
    **DIECHECK_JOB,
    "pass": False,
    "drc": drc_block([
        deck_stage("drc", status="violations", exit_code=3, count=418, rule_counts={"M2.3": 94, "M3.3": 94, "V2.3b": 216, "V4.2b": 8, "M4.2a": 6}),
        deck_stage("density"),
        deck_stage("antenna"),
    ]),
}
COMMON_EVIDENCE = {
    "console.log",
    "tools.json",
    "phases.txt",
    "run.json",
    "status.json",
    "harness.log",
}
# The shard of a fill hands back another stream than the one it was given.
FILLED_BYTES = b"stub filled chip_top.gds bytes\n"
FILLED_SHA = hashlib.sha256(FILLED_BYTES).hexdigest()
FILL_READBACK = {
    "sha256": {"unfilled": GDS_SHA, "filled": FILLED_SHA},
    "fill": {
        "COMP_FILL": {"gds_layer": "22/4", "polygons": 223742},
        "POLY2_FILL": {"gds_layer": "30/4", "polygons": 216581},
        "METAL1_FILL": {"gds_layer": "34/4", "polygons": 1201090},
        "METAL2_FILL": {"gds_layer": "36/4", "polygons": 1218885},
        "METAL3_FILL": {"gds_layer": "42/4", "polygons": 909164},
        "METAL4_FILL": {"gds_layer": "46/4", "polygons": 708246},
        "METAL5_FILL": {"gds_layer": "81/4", "polygons": 455687},
    },
}
DEFAULT = object()


class ShardRecordTests(unittest.TestCase):
    """``layout.spot <stage> record`` on a synthetic collected shard.

    ``record()`` lays a shard out under ``<home>/runs/<group>/s00/`` the way
    ``collect`` does, freezes ``spot.now()``, stubs ``klt`` and points the
    driver's paths at the temporary home. It returns the exit code, the
    bundles written, the record, ``die.json``, the ``say()`` lines, the
    ``klt`` calls and stderr.
    """

    def setUp(self):
        self.cells = {"top_cell_count": 1}
        self.digests: dict = {}
        self.klt_calls: list[tuple] = []
        self.fresh_home()

    def fresh_home(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def _klt(self, *args):
        self.klt_calls.append(args)
        if args[0] == "cells":
            return self.cells
        if args[0] == "stats":
            return {
                **KLT_STATS,
                "geometry_digest": self.digests.get(args[-1], KLT_STATS["geometry_digest"]),
            }
        if args[:2] == ("artifact", "put"):
            gds = Path(args[-1])
            return {
                "entries": [
                    {
                        "sha256": hashlib.sha256(gds.read_bytes()).hexdigest(),
                        "size": gds.stat().st_size,
                        "kind": "evidence",
                        "producer": {
                            "tool": args[args.index("--producer-tool") + 1],
                            "version": "0.9.3.dev5655",
                            "loom.repo": "2AMLogic/gf180-cryo-char",
                            "commit": SHARD_COMMIT,
                        },
                        "uri": (
                            "artifact:evidence/2AMLogic__gf180-cryo-char/"
                            f"{GDS_SHA[:2]}/{GDS_SHA}"
                        ),
                        "name": args[args.index("--name") + 1],
                    }
                ]
            }
        raise AssertionError(f"unexpected klt call: {args}")

    def _readback(self, report: dict | None):
        """A stand-in for the collector's fill readback: it writes the report
        the record keeps, naming the bytes it was given (``report['_sha256']``
        overrides a digest), or refuses the way the real one does (``None``)."""

        def run(unfilled, filled, path):
            if report is None:
                raise spot.DriverError(
                    "the fill readback refused the collected GDS (exit 1): stub: "
                    "Mask, property or placement outside fill cells changed"
                )
            seen = {
                **report,
                "sha256": {
                    "unfilled": hashlib.sha256(Path(unfilled).read_bytes()).hexdigest(),
                    "filled": hashlib.sha256(Path(filled).read_bytes()).hexdigest(),
                    **report.get("_sha256", {}),
                },
            }
            seen.pop("_sha256", None)
            self._json(path, seen)
            return seen

        return run

    def _run(self, argv, **_):
        """No test reaches a real ``klt``: one that ran ``artifact put`` would
        upload to the fleet's artifact store."""
        if argv[0] == "klt":
            return subprocess.CompletedProcess(
                argv, 0, stdout=json.dumps(self._klt(*argv[1:])) + "\n", stderr=""
            )
        raise AssertionError(f"unexpected subprocess: {argv}")

    @staticmethod
    def _json(path: Path, data) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2) + "\n")

    def record(
        self,
        stage: str,
        *,
        group: str = "g",
        named_group: bool = True,
        when: dt.datetime = SHARD_WHEN,
        run: dict | None = None,
        found: bool = True,
        status: dict | None = None,
        job=DEFAULT,
        gds: bool = True,
        die: dict | None = None,
        options: tuple = (),
        submit_record: bool = True,
        stub: dict = {},
        redact: bool = True,
        readback=DEFAULT,
    ) -> types.SimpleNamespace:
        """One ``record`` run on a synthetic shard. ``readback`` is the fill
        readback's report (``None``: the readback refuses), as
        ``flow/shuttle-stream/check_fill.py`` would write it."""
        spec = spot.STAGES[stage]
        runs = self.home / "runs"
        shard = runs / group / "s00"
        out = shard / "files" / spec["output"]
        self.klt_calls = []
        out.mkdir(parents=True, exist_ok=True)
        self._json(
            shard / "run.json",
            {
                **RUN_DONE,
                "outputs": {"found": [spec["output"]] if found else [], "missing": []},
                **(run or {}),
            },
        )
        self._json(shard / "status.json", status or STATUS_DONE)
        (shard / "harness.log").write_text("stub harness log\n")
        (out / "console.log").write_text("stub console log\n")
        self._json(
            out / "tools.json",
            {"nix": "nix (Nix) 2.28.4", "klayout": "KLayout 0.30.12"}
            if stage == "fill"
            else {"nix": "nix (Nix) 2.28.4"},
        )
        (out / "phases.txt").write_text("01 bootstrap\n02 flow\n")
        if stage == "build":
            if job is not None:
                self._json(out / "build.json", BUILD_JOB if job is DEFAULT else job)
            if gds:
                (out / "chip_top.gds").write_bytes(GDS_BYTES)
            self._json(out / "metrics.json", {"design__violations": 0})
        elif stage == "fill":
            if gds:
                (out / "chip_top.gds").write_bytes(FILLED_BYTES)
            digests = {
                "input.sha256": f"{GDS_SHA}  layout/fill/in/die.gds\n",
                "output.sha256": f"{FILLED_SHA}  chip_top.gds\n",
                "fill-scripts.sha256": f"{'c' * 64}  fill_all.rb\n",
            }
            for name, text in {**digests, **stub}.items():
                if name != "staged" and text is not None:
                    (out / name).write_text(text)
        else:
            if job is not None:
                self._json(
                    out / "precheck.json", PRECHECK_JOB if job is DEFAULT else job
                )
            self._json(out / "flow" / "01-klayout-drc" / "config.json", {"step": 1})
            self._json(
                out / "flow" / "01-klayout-drc" / "reports" / "drc.klayout.json",
                {"errors": 0},
            )
            (out / "flow-files.txt").write_text(
                "flow/01-klayout-drc/config.json\n"
                "flow/01-klayout-drc/reports/drc.klayout.json\n"
            )
        staged = {
            "stage": stage,
            "group": group,
            "commit": SHARD_COMMIT,
            "submitted_utc": "2026-11-26T09:00:00+00:00",
            "capacity": "spot",
            "tarball_sha256": "b" * 64,
            "tarball_bytes": 7,
            "pins": SHARD_PINS,
        }
        if stage == "precheck":
            staged["input"] = {
                "label": "die",
                "sha256": GDS_SHA,
                "bytes": len(GDS_BYTES),
            }
        elif stage == "diecheck":
            staged["input"] = {
                "label": "die",
                "gds": {"name": "die.gds", "sha256": GDS_SHA, "bytes": len(GDS_BYTES)},
                "def": {"name": "die.def", "sha256": DEF_SHA, "bytes": len(DEF_BYTES)},
                "break": "ctrl.clk",
            }
            summary = DIECHECK_JOB if job is DEFAULT else job
            reports = {}
            if summary is not None:
                self._json(out / "diecheck.json", summary)
                self._json(out / "pins.json", {"abstract_cells": ["cryo_char_ctrl"]})
                # the reports say what the summary says they say, unless a
                # test hands in reports that disagree (``stub``)
                reports = {
                    "lvs": {"status": summary["lvs"]["status"], "mismatch_count": summary["lvs"]["mismatch_count"]},
                    "lvs-open": {"status": summary["open_control"]["status"]},
                }
                for verdict in summary["drc"]["stages"]:
                    report = {"status": verdict["status"], "violation_count": verdict.get("violation_count")}
                    if verdict["stage"] == "cup":
                        report["violations"] = cup_violations()
                    reports[Path(verdict["report"]).stem] = report
                if "report" in summary["drc"]["cup_census"]:
                    self._json(out / "cup-census.json", summary["drc"]["cup_census"])
                (out / "chip_top.spice").write_text(".subckt chip_top\n.ends\n")
            for name, report in {**reports, **stub}.items():
                if report is not None:
                    self._json(out / f"{name}.json", report)
        elif stage == "fill":
            staged["input"] = {
                "label": "five-macro",
                "name": "five-macro.gds",
                "sha256": GDS_SHA,
                "bytes": len(GDS_BYTES),
                **(stub.get("staged") or {}),
            }
        if submit_record:
            self._json(runs / f"{group}.submit.json", staged)
        die_path = self.home / "layout" / "die.json"
        if die is not None:
            self._json(die_path, die)
        records_dir = self.home / "layout" / ("build" if stage == "fill" else stage) / "records"
        argv = [
            stage,
            "record",
            str(shard),
            *(["--group", group] if named_group else []),
            *options,
        ]
        said: list[str] = []
        err = io.StringIO()
        if readback is DEFAULT:
            reader = self._readback(FILL_READBACK)
        else:
            # a dict (``None``: refusing) is the report; a callable is the readback
            reader = readback if callable(readback) else self._readback(readback)
        with (
            mock.patch.dict(spot.STAGES, {stage: {**spec, "records": records_dir}}),
            mock.patch.object(spot, "RUNS_DIR", runs),
            mock.patch.multiple(
                spot_record,
                DIE=die_path,
                ARTIFACTS=self.home / "layout" / "artifacts.json",
                klt=self._klt,
                fill_readback=reader,
                pins_at=lambda commit: SHARD_PINS,
            ),
            mock.patch.object(spot, "now", return_value=when),
            mock.patch.object(spot, "say", side_effect=said.append),
            mock.patch.object(spot_record.subprocess, "run", self._run),
            contextlib.redirect_stderr(err),
            (
                mock.patch.object(spot_record.Redaction, "text", lambda _, text: text)
                if not redact
                else contextlib.nullcontext()
            ),
        ):
            rc = spot.main(argv)
        bundles = sorted(p for p in records_dir.glob("*") if p.is_dir())
        written = [b for b in bundles if (b / "record.json").is_file()]
        return types.SimpleNamespace(
            rc=rc,
            bundles=bundles,
            record=json.loads((written[0] / "record.json").read_text())
            if written
            else None,
            die=json.loads(die_path.read_text()) if die_path.is_file() else None,
            said=said,
            klt_calls=self.klt_calls,
            err=err.getvalue(),
        )

    def _assert_golden(self, got: types.SimpleNamespace, name: str) -> None:
        """Byte for byte against a fixture, which the caller records with
        ``redact=False``: the fixtures were written before #321 and name the
        shard's AMI, so they prove that a writer whose redaction changes
        nothing still writes the record they pinned. What the redaction
        changes is ``test_the_record_replaces_the_golden_shard_image``."""
        (bundle,) = got.bundles
        for ext in ("json", "md"):
            with self.subTest(file=ext):
                self.assertEqual(
                    (bundle / f"record.{ext}").read_text(),
                    (FIXTURES / f"{name}.record.{ext}").read_text(),
                )
        self.assertEqual(records.check_intact(bundle), [])
        self.assertFalse((bundle / "INCOMPLETE").exists())

    @staticmethod
    def _headings(markdown: str) -> list[str]:
        return [line for line in markdown.splitlines() if line.startswith("## ")]

    def test_a_passing_build_record_is_the_golden_one(self):
        got = self.record("build", redact=False)
        self.assertEqual(got.rc, 0)
        self._assert_golden(got, "build-pass")
        self.assertEqual(
            [c[:2] for c in got.klt_calls],
            [("cells", "--format"), ("stats", "--format"), ("artifact", "put")],
        )
        self.assertEqual(Path(got.klt_calls[0][3]).read_bytes(), GDS_BYTES)

    def test_a_passing_precheck_record_is_the_golden_one(self):
        got = self.record("precheck", redact=False)
        self.assertEqual(got.rc, 0)
        self._assert_golden(got, "precheck-pass")
        self.assertEqual(got.klt_calls, [])

    def test_the_record_replaces_the_golden_shard_image(self):
        """The golden shard, recorded as the writer runs since #321: the AMI
        its ``run.json`` names is ``EC2_IMAGE_1`` in the record and in the
        bundle's copy, and the manifest hashes the copy as written."""
        got = self.record("build")
        (bundle,) = got.bundles
        self.assertEqual(got.record["job"]["image_id"], "EC2_IMAGE_1")
        run = (bundle / "run.json").read_text()
        self.assertNotIn(RUN_DONE["image_id"], run)
        self.assertIn('"image_id": "EC2_IMAGE_1"', run)
        self.assertNotIn(RUN_DONE["image_id"], (bundle / "record.md").read_text())
        self.assertEqual(records.check_intact(bundle), [])

    def _unfilled(self, data: bytes = GDS_BYTES) -> Path:
        path = self.home / "unfilled.gds"
        path.write_bytes(data)
        return path

    def test_a_passing_fill_record_is_a_build_record_and_as_die_points_the_die_at_it(
        self,
    ):
        """Issue #93: a filled shuttle stream is a die the template build
        never produced. Its record is a build record, gated by the stream's
        own fill readback, and ``--as-die`` makes it the die."""
        got = self.record("fill", options=("--unfilled", str(self._unfilled()), "--as-die"))
        self.assertEqual(got.rc, 0)
        record = got.record
        self.assertEqual(
            (record["schema"], record["status"]),
            (records.SCHEMA_FILL_BUILD, "pass"),
        )
        self.assertEqual(
            record["record_id"], f"{SHARD_WHEN:%Y%m%d-%H%M%S}-{SHARD_COMMIT[:7]}-five-macro"
        )
        self.assertEqual(record["target"], "gf180mcuD-dummy-fill")
        self.assertEqual(record["input"]["sha256"], GDS_SHA)
        self.assertEqual(record["tools"]["klayout"], "KLayout 0.30.12")
        self.assertEqual(
            record["metrics"],
            {"fill_polygons": {k: v["polygons"] for k, v in FILL_READBACK["fill"].items()}},
        )
        self.assertEqual(
            record["gds"],
            {"name": "chip_top.gds", "sha256": FILLED_SHA, "bytes": len(FILLED_BYTES)},
        )
        self.assertTrue(record["checks"]["fill_readback"])
        self.assertTrue(record["checks"]["die_matches_pin"])
        self.assertEqual(record["artifact"]["name"], f"build/{record['record_id']}/chip_top.gds")
        self.assertEqual(
            (record["artifact"]["sha256"], record["artifact"]["size"]),
            (FILLED_SHA, len(FILLED_BYTES)),
        )
        self.assertEqual(record["artifact"]["producer"]["tool"], "KLayout 0.30.12")
        self.assertEqual(
            [c[:2] for c in got.klt_calls],
            [("cells", "--format"), ("stats", "--format"), ("artifact", "put")],
        )
        self.assertEqual(Path(got.klt_calls[0][-1]).read_bytes(), FILLED_BYTES)
        (bundle,) = got.bundles
        self.assertEqual(bundle.parent, self.home / "layout" / "build" / "records")
        paths = {entry["path"] for entry in record["evidence"]}
        self.assertLessEqual(
            COMMON_EVIDENCE
            | {"input.sha256", "output.sha256", "fill-scripts.sha256", "readback.json"},
            paths,
        )
        self.assertEqual(json.loads((bundle / "readback.json").read_text()), FILL_READBACK)
        self.assertEqual(records.check_intact(bundle), [])
        self.assertEqual(got.die["build_record"], record["record_id"])
        self.assertEqual(got.die["gds"], record["gds"])
        self.assertEqual(
            got.die["artifact"],
            {"manifest": "layout/artifacts.json", "name": record["artifact"]["name"]},
        )
        self.assertIsNone(got.die["precheck_record"])
        self.assertIsNone(got.die["diecheck_record"])
        self.assertIn(
            f"layout/die.json names build {record['record_id']}; it has no precheck record yet",
            got.said,
        )

    def test_a_fill_record_needs_the_job_s_digests_to_name_both_streams(self):
        for name, text, message in (
            ("output.sha256", f"{GDS_SHA}  chip_top.gds\n", "output.sha256 does not name the GDS it wrote"),
            ("input.sha256", f"{FILLED_SHA}  layout/fill/in/die.gds\n", "input.sha256 does not name the GDS it was given (--unfilled)"),
            ("input.sha256", None, "input.sha256 does not name the GDS it was given (--unfilled)"),
        ):
            with self.subTest(file=name, text=text):
                self.fresh_home()
                got = self.record(
                    "fill", stub={name: text}, options=("--unfilled", str(self._unfilled()))
                )
                self.assertEqual((got.rc, got.bundles, got.said), (1, [], []))
                self.assertIn(message, got.err)

    def test_a_fill_of_another_gds_than_the_one_staged_is_refused(self):
        """The job's digests can agree with ``--unfilled`` and still describe
        a run on another stream than the one the submit record pinned."""
        other = self._unfilled(b"another unfilled stream\n")
        other_sha = hashlib.sha256(other.read_bytes()).hexdigest()
        got = self.record(
            "fill",
            stub={
                "input.sha256": f"{other_sha}  layout/fill/in/five-macro.gds\n",
                "staged": {"sha256": GDS_SHA},
            },
            readback={**FILL_READBACK, "sha256": {"unfilled": other_sha, "filled": FILLED_SHA}},
            options=("--unfilled", str(other)),
        )
        self.assertEqual((got.rc, got.bundles), (1, []))
        self.assertIn("the job filled another GDS than the one staged", got.err)

    def test_a_fill_readback_that_refuses_or_describes_other_bytes_writes_no_record(
        self,
    ):
        for what, readback, message in (
            ("refused", None, "the fill readback refused the collected GDS"),
            (
                "described other bytes",
                {**FILL_READBACK, "_sha256": {"filled": "f" * 64}},
                "describes other bytes than the shard's",
            ),
        ):
            with self.subTest(readback=what):
                got = self.record(
                    "fill", readback=readback, options=("--unfilled", str(self._unfilled()))
                )
                self.assertEqual((got.rc, got.bundles, got.said), (1, [], []))
                self.assertIn(message, got.err)
        self.assertEqual(list((self.home / "layout").glob("build/records/*")), [])

    def test_a_filled_stream_that_is_not_the_pinned_die_fails_without_an_artifact(
        self,
    ):
        self.cells = {"top_cell_count": 2}
        got = self.record("fill", options=("--unfilled", str(self._unfilled()), "--as-die"))
        self.assertEqual(got.rc, 1)
        self.assertEqual(got.record["status"], "fail")
        self.assertFalse(got.record["checks"]["die_matches_pin"])
        self.assertNotIn("artifact", got.record)
        self.assertEqual(
            [c[:2] for c in got.klt_calls], [("cells", "--format"), ("stats", "--format")]
        )
        self.assertFalse((self.home / "layout" / "die.json").exists())

    def test_a_fill_job_that_died_early_is_an_error_no_readback_gates(self):
        got = self.record(
            "fill",
            status=STATUS_RECLAIMED,
            gds=False,
            readback=None,
            options=("--unfilled", str(self._unfilled())),
        )
        self.assertEqual(got.rc, 1)
        self.assertEqual(got.record["status"], "error")
        self.assertEqual(got.record["tools"]["klayout"], "KLayout 0.30.12")
        self.assertNotIn("gds", got.record)
        self.assertEqual(got.klt_calls, [])

    def test_a_fill_submitted_from_another_checkout_recovers_its_input_from_the_job(
        self,
    ):
        got = self.record(
            "fill",
            run=RECOVERED_RUN,
            status=RECOVERED_STATUS,
            submit_record=False,
            options=("--unfilled", str(self._unfilled())),
        )
        self.assertEqual(got.rc, 0)
        self.assertEqual(
            self._recovered()["input"],
            {"label": "die", "name": "die.gds", "sha256": GDS_SHA},
        )
        self.assertEqual(got.record["input"], self._recovered()["input"])
        self.assertTrue(got.record["record_id"].endswith("-die"))

    def test_a_stored_stream_the_job_reproduced_in_geometry_is_the_die_and_the_output_stays_beside_it(
        self,
    ):
        """A fresh fill reproduces a stream's geometry, never its bytes. The
        die is the stored stream the precheck and the die check named, which
        the job's output has to match in geometry digest and in fill readback;
        the job's own output is kept beside it in the record."""
        stored = self.home / "stored.gds"
        stored.write_bytes(b"stored stream: the same geometry, other bytes\n")
        unfilled = str(self._unfilled())
        got = self.record(
            "fill", options=("--unfilled", unfilled, "--stored", str(stored), "--as-die")
        )
        self.assertEqual(got.rc, 0)
        record = got.record
        self.assertEqual(record["gds"]["sha256"], hashlib.sha256(stored.read_bytes()).hexdigest())
        self.assertEqual(record["gds"]["bytes"], stored.stat().st_size)
        self.assertEqual(record["job_gds"], {"sha256": FILLED_SHA, "bytes": len(FILLED_BYTES)})
        self.assertTrue(record["checks"]["job_output_is_the_stored_geometry"])
        self.assertTrue(record["checks"]["fill_readback"])
        self.assertEqual((record["artifact"]["sha256"], record["artifact"]["size"]), (
            record["gds"]["sha256"], record["gds"]["bytes"],
        ))
        self.assertEqual(
            [c[:2] for c in got.klt_calls],
            [
                ("cells", "--format"), ("stats", "--format"),
                ("cells", "--format"), ("stats", "--format"),
                ("artifact", "put"),
            ],
        )
        self.assertEqual(Path(got.klt_calls[1][-1]).read_bytes(), FILLED_BYTES)
        self.assertEqual(Path(got.klt_calls[3][-1]).read_bytes(), stored.read_bytes())
        (bundle,) = got.bundles
        paths = {entry["path"] for entry in record["evidence"]}
        self.assertLessEqual({"readback.json", "readback-stored.json"}, paths)
        self.assertEqual(
            json.loads((bundle / "readback-stored.json").read_text())["sha256"]["filled"],
            record["gds"]["sha256"],
        )
        self.assertEqual(got.die["gds"], record["gds"])
        self.assertEqual(got.die["build_record"], record["record_id"])

    def test_a_stored_stream_of_another_geometry_is_refused(self):
        stored = self.home / "stored.gds"
        stored.write_bytes(b"stored stream: another geometry\n")
        self.digests[str(stored)] = "sha256:" + "e" * 64
        got = self.record(
            "fill",
            options=("--unfilled", str(self._unfilled()), "--stored", str(stored), "--as-die"),
        )
        self.assertEqual((got.rc, got.bundles, got.said), (1, [], []))
        self.assertIn("the stored stream is not the geometry the job filled", got.err)
        self.assertFalse((self.home / "layout" / "die.json").exists())
        self.assertFalse(list((self.home / "layout").glob("build/records/*")))

    def test_a_stored_stream_whose_fill_readback_differs_is_refused(self):
        stored = self.home / "stored.gds"
        stored.write_bytes(b"stored stream: the same geometry, other bytes\n")
        plain = self._readback(FILL_READBACK)

        def differing(unfilled, filled, path):
            seen = plain(unfilled, filled, path)
            if Path(filled) == stored:
                seen = {
                    **seen,
                    "fill": {
                        **seen["fill"],
                        "METAL5_FILL": {"gds_layer": "81/4", "polygons": 1},
                    },
                }
                self._json(path, seen)
            return seen

        got = self.record(
            "fill",
            readback=differing,
            options=("--unfilled", str(self._unfilled()), "--stored", str(stored), "--as-die"),
        )
        self.assertEqual((got.rc, got.bundles, got.said), (1, [], []))
        self.assertIn("the stored stream's fill readback differs from the job output's", got.err)
        self.assertFalse((self.home / "layout" / "die.json").exists())

    def _committed(self, stage: str, status: str = "pass", name: str = "") -> str:
        """A record of ``stage`` as a commit leaves it under ``layout/``."""
        rid = f"20261204-101055-8eace96-{name or stage}"
        bundle = records.reserve(self.home / "layout" / stage / "records", rid)
        gds = {"name": "die.gds", "sha256": GDS_SHA, "bytes": len(GDS_BYTES)}
        (bundle / "console.log").write_text("stub console log\n")
        record = {
            "schema": spot.STAGES[stage]["schema"],
            "record_id": rid,
            "status": status,
            "input": {"gds": gds} if stage == "diecheck" else gds,
            "evidence": records.evidence(bundle),
        }
        records.write_record(bundle, record)
        return rid

    def is_die(self, stage: str, record_id: str, die: dict) -> types.SimpleNamespace:
        die_path = self.home / "layout" / "die.json"
        self._json(die_path, die)
        said: list[str] = []
        err = io.StringIO()
        with (
            mock.patch.dict(
                spot.STAGES,
                {stage: {**spot.STAGES[stage], "records": self.home / "layout" / stage / "records"}},
            ),
            mock.patch.multiple(spot_record, DIE=die_path),
            mock.patch.object(spot, "say", side_effect=said.append),
            contextlib.redirect_stderr(err),
        ):
            rc = spot.main([stage, "is-die", record_id])
        return types.SimpleNamespace(
            rc=rc, die=json.loads(die_path.read_text()), said=said, err=err.getvalue()
        )

    def test_is_die_points_the_die_at_records_committed_earlier(self):
        """Issue #93: a die promoted after its precheck and its die check were
        recorded names them through ``is-die``: each record is checked intact
        and passing first, and has to be for the die's own GDS."""
        die = {
            "schema": "gf180-cryo-char.layout.die/1",
            "gds": {"name": "chip_top.gds", "sha256": GDS_SHA, "bytes": len(GDS_BYTES)},
            "build_record": "20261205-090000-aaaaaaa-five-macro-repaired",
            "precheck_record": None,
            "diecheck_record": None,
        }
        precheck = self._committed("precheck")
        got = self.is_die("precheck", precheck, die)
        self.assertEqual((got.rc, got.die["precheck_record"], got.die["diecheck_record"]), (0, precheck, None))
        self.assertEqual(got.said, [f"layout/die.json names precheck {precheck}"])
        diecheck = self._committed("diecheck")
        got = self.is_die("diecheck", diecheck, got.die)
        self.assertEqual((got.rc, got.die["precheck_record"], got.die["diecheck_record"]), (0, precheck, diecheck))
        for stage, rid in (
            ("precheck", "20261204-101055-8eace96-absent"),
            ("precheck", "20261204-101055-8eace96-Fail"),
            ("precheck", "../../die.json"),
        ):
            with self.subTest(record_id=rid):
                got = self.is_die(stage, rid, die)
                self.assertEqual(got.rc, 1)
                self.assertEqual(got.die, die)
        failed = self._committed("precheck", status="fail", name="failed")
        got = self.is_die("precheck", failed, die)
        self.assertEqual(got.rc, 1)
        self.assertIn(f"is-die needs a passing precheck record, and {failed} is status fail", got.err)
        self.assertEqual(got.die, die)
        other = {**die, "gds": {"name": "chip_top.gds", "sha256": "f" * 64, "bytes": 1}}
        got = self.is_die("precheck", precheck, other)
        self.assertEqual(got.rc, 1)
        self.assertIn("is not the GDS this record prechecked", got.err)
        self.assertEqual(got.die, other)
        bundle = self.home / "layout" / "precheck" / "records" / precheck
        (bundle / "console.log").write_text("edited after the fact\n")
        got = self.is_die("precheck", precheck, die)
        self.assertEqual(got.rc, 1)
        self.assertIn(
            "is not intact: evidence file changed after the record was written: console.log",
            got.err,
        )
        self.assertEqual(got.die, die)
        self.assertEqual(spot.IS_DIE_STAGES, ("precheck", "diecheck"))
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            spot.build_parser().parse_args(["build", "is-die", precheck])

    def _recovered(self) -> dict:
        return json.loads((self.home / "runs" / "g.submit.json").read_text())

    def test_a_passing_diecheck_record_is_the_golden_one(self):
        got = self.record("diecheck", redact=False)
        self.assertEqual(got.rc, 0)
        self._assert_golden(got, "diecheck-pass")
        self.assertEqual(got.record["schema"], records.SCHEMA_DIECHECK)
        self.assertEqual(got.record["input"]["def"]["sha256"], DEF_SHA)
        self.assertEqual(got.record["open_control"]["opened_net_entries"][0]["net"]["reference"], "OPEN_CTRL_CLK")
        paths = {entry["path"] for entry in got.record["evidence"]}
        self.assertLessEqual(
            COMMON_EVIDENCE
            | {
                "lvs.json", "lvs-open.json", "drc.json", "drc-density.json", "drc-antenna.json",
                "drc-cup.json", "cup-census.json", "chip_top.spice", "pins.json", "diecheck.json",
            },
            paths,
        )
        self.assertTrue(got.record["drc"]["cup_census"]["pass"])
        self.assertEqual(got.klt_calls, [])

    def test_a_failing_diecheck_record_is_the_golden_one(self):
        """``diecheck-fail`` is what the writer produces for a deck that found
        violations: the committed shape of a die check that is recorded, not
        pointed at (issue #159), and the gate test's stand-in for one."""
        got = self.record("diecheck", job=FAILING_DIECHECK_JOB, redact=False)
        self.assertEqual(got.rc, 1)
        self.assertEqual(got.record["status"], "fail")
        drc = got.record["drc"]
        self.assertEqual(drc["violation_count"], 418)
        self.assertNotEqual(drc["status"], "clean")
        self.assertNotEqual(drc["exit_code"], 0)
        self.assertEqual(sum(drc["rule_counts"].values()), drc["violation_count"])
        self._assert_golden(got, "diecheck-fail")

    def test_diecheck_exit_code_follows_the_three_verdicts_and_the_replay(self):
        cases = [
            ("the compare matched and the deck was clean", {}, 0, "pass"),
            ("the compare mismatched", {"job": {**DIECHECK_JOB, "pass": False, "lvs": {**DIECHECK_JOB["lvs"], "status": "mismatch", "mismatch_count": 22}, "open_control": {**DIECHECK_JOB["open_control"], "status": "mismatch"}}}, 1, "fail"),
            ("the deck found a violation", {"job": FAILING_DIECHECK_JOB}, 1, "fail"),
            # Superseded (#188): a reclaimed harness state that still left a
            # summary is a job that reached its own end, so it records ``fail``
            # as the precheck does; ``error`` is a job with no summary at all.
            ("Spot reclaimed the job after it wrote its summary", {"status": STATUS_RECLAIMED}, 1, "fail"),
            ("Spot reclaimed the job before any summary", {"status": STATUS_RECLAIMED, "job": None}, 1, "error"),
            ("no diecheck.json came back", {"job": None}, 1, "error"),
        ]
        for what, changes, rc, status in cases:
            with self.subTest(case=what):
                self.fresh_home()
                got = self.record("diecheck", **changes)
                self.assertEqual(got.rc, rc)
                self.assertEqual(got.record["status"], status)
                self.assertEqual(records.check_intact(got.bundles[0]), [])

    def test_diecheck_refuses_a_summary_that_disagrees_with_its_reports(self):
        got = self.record("diecheck", stub={"lvs": {"status": "mismatch", "mismatch_count": 5}})
        self.assertEqual(got.bundles, [])
        self.assertIn("diecheck.json disagrees with the reports beside it", got.err)

    def test_partial_diecheck_checks_the_commit_before_archiving_reports(self):
        pin = "0" * 40
        other = "1" * 40
        for missing in ("diecheck", "lvs", "lvs-open"):
            for commit in (other, pin, None):
                with self.subTest(missing=missing, commit=commit):
                    self.fresh_home()
                    drc = {"status": "clean", "violation_count": 0}
                    if commit is not None:
                        drc["provenance"] = {"klt_git_commit": commit}
                    stub = {"drc": drc}
                    if missing != "diecheck":
                        stub[missing] = None
                    with mock.patch.dict(SHARD_PINS, klt_last_verified_commit=pin):
                        got = self.record(
                            "diecheck", job=None if missing == "diecheck" else DIECHECK_JOB, stub=stub
                        )
                    self.assertEqual(got.rc, 1)
                    if commit == other:
                        self.assertIn(f"drc report used klt {other}", got.err)
                        self.assertEqual(got.bundles, [])
                    else:
                        self.assertEqual(got.record["status"], "error")
                        (bundle,) = got.bundles
                        self.assertEqual(json.loads((bundle / "drc.json").read_text()), drc)

    def test_diecheck_refuses_a_job_that_checked_another_gds_or_def(self):
        other = {**DIECHECK_JOB, "input": {**DIECHECK_JOB["input"], "def": {**DIECHECK_JOB["input"]["def"], "sha256": "e" * 64}}}
        got = self.record("diecheck", job=other)
        self.assertEqual(got.bundles, [])
        self.assertIn("a different DEF than the one staged", got.err)

    def test_is_die_points_die_json_at_the_die_check(self):
        die = {"gds": {"sha256": GDS_SHA}, "build_record": "b", "precheck_record": "p"}
        got = self.record("diecheck", die=die, options=("--is-die",))
        self.assertEqual(got.rc, 0)
        self.assertEqual(got.die["diecheck_record"], got.record["record_id"])
        self.assertEqual(got.die["precheck_record"], "p")
        self.assertIn(f"layout/die.json names die check {got.record['record_id']}", got.said[-1])
        other = self.record("diecheck", die={"gds": {"sha256": "f" * 64}}, options=("--is-die",), when=SHARD_WHEN + dt.timedelta(seconds=1))
        self.assertEqual(other.rc, 1)
        self.assertIn("is not the GDS this record checked", other.err)

    def test_is_die_refuses_a_die_check_that_did_not_pass(self):
        """Issue #159: a failing die check is recorded, not pointed at, and
        ``--is-die`` says so at the driver instead of leaving it to CI."""
        die = {"gds": {"sha256": GDS_SHA}, "build_record": "b", "precheck_record": "p"}
        for status, changes in (
            ("fail", {"job": FAILING_DIECHECK_JOB}),
            ("error", {"status": STATUS_RECLAIMED, "job": None}),
        ):
            with self.subTest(status=status):
                self.fresh_home()
                got = self.record("diecheck", die=die, options=("--is-die",), **changes)
                self.assertEqual(got.rc, 1)
                self.assertEqual(got.record["status"], status)
                self.assertEqual(got.die, die)
                self.assertEqual(len(got.said), 1)
                self.assertIn("--is-die", got.err)
                self.assertIn(f"{got.record['record_id']} is status {status}", got.err)

    def test_a_new_build_drops_the_die_check_of_the_previous_die(self):
        same = {"gds": {"name": "chip_top.gds", "sha256": GDS_SHA, "bytes": 1}, "precheck_record": "p", "diecheck_record": "d"}
        kept = self.record("build", die=same, options=("--as-die",))
        self.assertEqual((kept.die["precheck_record"], kept.die["diecheck_record"]), ("p", "d"))
        moved = self.record("build", die={**same, "gds": {**same["gds"], "sha256": "f" * 64}}, options=("--as-die",), when=SHARD_WHEN + dt.timedelta(seconds=1))
        self.assertIsNone(moved.die["diecheck_record"])

    def test_a_diecheck_group_submitted_elsewhere_recovers_its_inputs(self):
        got = self.record("diecheck", run=RECOVERED_RUN, status=RECOVERED_STATUS, submit_record=False)
        self.assertEqual(got.rc, 0)
        self.assertEqual(self._recovered()["input"]["gds"]["sha256"], GDS_SHA)
        self.assertEqual(self._recovered()["input"]["break"], "ctrl.clk")
        self.assertTrue(got.record["record_id"].endswith("-die"))

    def test_a_group_submitted_elsewhere_is_recorded_from_its_own_shard(self):
        """No ``<group>.submit.json`` on this host (issue #92): ``record``
        rebuilds it from the shard's ``run.json``, ``status.json`` and job
        summary, and writes the record the same-host path would have."""
        same_host = self.record(
            "precheck", run=RECOVERED_RUN, status=RECOVERED_STATUS
        )
        self.fresh_home()
        got = self.record(
            "precheck",
            run=RECOVERED_RUN,
            status=RECOVERED_STATUS,
            submit_record=False,
        )
        self.assertEqual(got.rc, 0)
        self.assertEqual(got.record, same_host.record)
        self.assertEqual(
            (got.bundles[0] / "record.md").read_text(),
            (same_host.bundles[0] / "record.md").read_text(),
        )
        self.assertEqual(records.check_intact(got.bundles[0]), [])
        self.assertEqual(
            self._recovered(),
            {
                "stage": "precheck",
                "group": "g",
                "commit": SHARD_COMMIT,
                "capacity": "spot",
                "tarball_sha256": "b" * 64,
                "pins": SHARD_PINS,
                "input": {"label": "die", "sha256": GDS_SHA, "bytes": len(GDS_BYTES)},
                "recovered_from": {
                    "shard": "s00",
                    "job_id": "g-s00",
                    "started_at": "2026-11-26T09:20:01Z",
                },
            },
        )
        self.assertIn(
            "recovered g.submit.json from s00: group g was submitted from "
            "another checkout",
            got.said,
        )

    def test_a_recovered_submit_record_takes_its_capacity_and_label_from_the_job(
        self,
    ):
        named = {"name": "five-macro.gds", "sha256": GDS_SHA, "bytes": 9}
        got = self.record(
            "precheck",
            run=RECOVERED_RUN,
            status={**RECOVERED_STATUS, "lifecycle": "on-demand"},
            job={**PRECHECK_JOB, "input": named},
            submit_record=False,
        )
        self.assertEqual(got.rc, 0)
        self.assertEqual(self._recovered()["capacity"], "on-demand")
        self.assertEqual(self._recovered()["input"]["label"], "five-macro")
        self.assertTrue(got.record["record_id"].endswith("-five-macro"))

    def test_a_shard_that_died_before_its_summary_still_recovers_its_record(self):
        got = self.record(
            "precheck", job=None, run=RECOVERED_RUN, submit_record=False
        )
        self.assertEqual(got.rc, 1)
        self.assertEqual(got.record["status"], "error")
        self.assertNotIn("input", self._recovered())
        self.assertTrue(got.record["record_id"].endswith("-precheck"))

    def test_a_diecheck_shard_without_summary_recovers_gds_and_label(self):
        """Issue #91: a die-check shard collected elsewhere that exited before
        writing ``diecheck.json`` still recovers its GDS sha256 and label from
        ``pins.json`` and ``lvs.req.json``, copies ``drc.categories.txt``, and
        falls back to ``-diecheck`` (never ``-precheck``) if neither ran."""
        out = self.home / "runs" / "g" / "s00" / "files" / spot.STAGES["diecheck"]["output"]
        out.mkdir(parents=True, exist_ok=True)
        self._json(out / "pins.json", {"gds_sha256": GDS_SHA})
        self._json(out / "lvs.req.json", {"layout": {"file": "../../layout/diecheck/in/five-macro.gds"}})
        (out / "drc.categories.txt").write_text("A.1\n")
        got = self.record(
            "diecheck",
            job=None,
            run=RECOVERED_RUN,
            status={**RECOVERED_STATUS, "state": "failed"},
            submit_record=False,
        )
        self.assertEqual(got.rc, 1)
        self.assertEqual(got.record["status"], "error")
        self.assertTrue(got.record["record_id"].endswith("-five-macro"), got.record["record_id"])
        self.assertEqual(
            got.record["input"],
            {"label": "five-macro", "gds": {"name": "five-macro.gds", "sha256": GDS_SHA}},
        )
        self.assertIn("drc.categories.txt", {e["path"] for e in got.record["evidence"]})
        self.assertEqual(records.check_intact(got.bundles[0]), [])

        self.fresh_home()
        early = self.record("diecheck", job=None, run=RECOVERED_RUN, submit_record=False)
        self.assertEqual(early.rc, 1)
        self.assertEqual(early.record["status"], "error")
        self.assertTrue(early.record["record_id"].endswith("-diecheck"), early.record["record_id"])

    def test_a_shard_that_names_no_commit_recovers_nothing(self):
        got = self.record("precheck", run={"commit": None}, submit_record=False)
        self.assertEqual(got.rc, 1)
        self.assertEqual(got.bundles, [])
        self.assertIn("nothing to recover a submit record for group g", got.err)
        self.assertFalse((self.home / "runs" / "g.submit.json").exists())

    def test_summaryless_diecheck_preserves_partial_metadata_and_raw_evidence(self):
        pins = json.dumps({"gds_sha256": GDS_SHA})
        req = json.dumps({"layout": {"file": "in/five-macro.gds"}})
        for pins_text, req_text, expected_gds, label in (
            (pins, None, {"sha256": GDS_SHA}, "diecheck"),
            (pins, "{", {"sha256": GDS_SHA}, "diecheck"),
            ("{", req, {"name": "five-macro.gds"}, "five-macro"),
            (None, req, {"name": "five-macro.gds"}, "five-macro"),
            ("{", "{", {}, "diecheck"),
            ("[]", '{"layout": 1}', {}, "diecheck"),
            (pins, '{"layout": {"file": "unusable label.gds"}}',
             {"sha256": GDS_SHA, "name": "unusable label.gds"}, "diecheck"),
        ):
            with self.subTest(pins=pins_text, req=req_text):
                self.fresh_home()
                out = self.home / "runs/g/s00/files/diecheck/out"
                out.mkdir(parents=True)
                files = {"pins.json": pins_text, "lvs.req.json": req_text, "lvs.json": '{"status":'}
                for name, content in files.items():
                    if content is not None:
                        (out / name).write_text(content)
                got = self.record("diecheck", job=None, run=RECOVERED_RUN, submit_record=False)
                self.assertEqual(got.rc, 1)
                self.assertEqual(len(got.bundles), 1, got.err)
                self.assertEqual(got.record["status"], "error")
                self.assertEqual(got.record.get("input", {}).get("gds", {}), expected_gds)
                self.assertTrue(got.record["record_id"].endswith("-" + label))
                bundle = got.bundles[0]
                self.assertEqual(records.check_intact(bundle), [])
                for name, content in files.items():
                    if content is not None:
                        self.assertEqual((bundle / name).read_bytes(), content.encode())

    def test_pins_at_reads_the_pin_file_as_committed(self):
        head = spot.git("rev-parse", "HEAD")
        self.assertEqual(spot_record.pins_at(head), toolchain_pin.load())
        with self.assertRaises(spot.DriverError):
            spot_record.pins_at("0" * 40)
        with self.assertRaisesRegex(spot.DriverError, "full commit SHA"):
            spot_record.pins_at("HEAD")

        # A historical shard supplies only the pin data. Its validator lives
        # in the collecting checkout, so an extra git read fails this test.
        legacy = toolchain_pin.load()
        del legacy["reroute"]
        command = ["git", "cat-file", "blob", f"{head}:layout/toolchain.json"]
        blob = subprocess.CompletedProcess(command, 0, stdout=json.dumps(legacy).encode())
        with mock.patch.object(spot.subprocess, "run", return_value=blob) as read:
            self.assertEqual(spot_record.pins_at(head), legacy)
            read.assert_called_once_with(command, cwd=spot.REPO_ROOT, capture_output=True)
        with self.assertRaisesRegex(toolchain_pin.PinError, "missing required key 'reroute'"):
            toolchain_pin.validate(legacy)
        for invalid in (
            {**legacy, "klt_last_verified_commit": "short"},
            {**legacy, "klt_install": ""},
            {**legacy, "reroute": {}},
        ):
            with self.subTest(invalid_keys=invalid.keys()), mock.patch.object(
                spot, "git_bytes", return_value=json.dumps(invalid).encode()
            ), self.assertRaises(toolchain_pin.PinError):
                spot_record.pins_at(head)

    def test_a_written_record_shares_its_shape_with_the_committed_evidence(self):
        for stage in ("build", "precheck"):
            with self.subTest(stage=stage):
                committed = sorted((LAYOUT / stage / "records").glob("*/record.json"))
                self.assertTrue(committed, f"no {stage} record committed")
                want = json.loads(committed[0].read_text())
                got = self.record(stage, group=stage)
                self.assertEqual(got.rc, 0)
                self.assertEqual(sorted(got.record), sorted(want))
                self.assertEqual(sorted(got.record["job"]), sorted(want["job"]))
                self.assertEqual(
                    self._headings((got.bundles[0] / "record.md").read_text()),
                    self._headings((committed[0].parent / "record.md").read_text()),
                )
                paths = {entry["path"] for entry in got.record["evidence"]}
                self.assertLessEqual(COMMON_EVIDENCE, paths)

    def test_the_exit_code_is_zero_only_for_a_pass(self):
        cases = [
            ("build", "the flow passed", {}, 0, "pass"),
            (
                "build",
                "the flow reported a failure",
                {"job": {**BUILD_JOB, "pass": False}},
                1,
                "fail",
            ),
            ("build", "the job exited non-zero", {"run": {"exit_code": 1}}, 1, "fail"),
            ("build", "no GDS came back", {"gds": False}, 1, "fail"),
            ("build", "an output is missing", {"found": False}, 1, "fail"),
            (
                "build",
                "Spot reclaimed the job",
                {"status": STATUS_RECLAIMED},
                1,
                "error",
            ),
            ("precheck", "the precheck passed", {}, 0, "pass"),
            (
                "precheck",
                "the precheck reported violations",
                {"job": {**PRECHECK_JOB, "pass": False}},
                1,
                "fail",
            ),
            (
                "precheck",
                "Spot reclaimed the job",
                {"status": STATUS_RECLAIMED},
                1,
                "fail",
            ),
            ("precheck", "no precheck.json came back", {"job": None}, 1, "error"),
        ]
        for stage, what, changes, rc, status in cases:
            with self.subTest(stage=stage, case=what):
                self.fresh_home()
                got = self.record(stage, **changes)
                self.assertEqual(got.rc, rc)
                self.assertEqual(got.record["status"], status)
                self.assertEqual(got.record["schema"], spot.STAGES[stage]["schema"])
                self.assertEqual(
                    got.said,
                    [f"wrote {got.bundles[0] / 'record.md'}: status {status}"],
                )
                self.assertEqual(records.check_intact(got.bundles[0]), [])

    def test_a_job_that_died_early_records_what_it_never_reached_as_null(self):
        got = self.record("build", job=None, run={"exit_code": 1})
        self.assertEqual(got.rc, 1)
        for key in ("make", "target", "tools", "metrics"):
            self.assertIn(key, got.record)
            self.assertIsNone(got.record[key])
        for key in ("gds", "checks", "artifact"):
            self.assertNotIn(key, got.record)
        paths = {entry["path"] for entry in got.record["evidence"]}
        self.assertNotIn("build.json", paths)
        self.assertIn("metrics.json", paths)

    def test_a_built_die_that_does_not_match_the_pin_fails_without_an_artifact(self):
        self.cells = {"top_cell_count": 2}
        got = self.record("build")
        self.assertEqual(got.rc, 1)
        self.assertEqual(got.record["status"], "fail")
        self.assertFalse(got.record["checks"]["single_top_cell"])
        self.assertFalse(got.record["checks"]["die_matches_pin"])
        self.assertNotIn("artifact", got.record)
        self.assertEqual(
            [c[:2] for c in got.klt_calls],
            [("cells", "--format"), ("stats", "--format")],
        )

    def test_no_artifact_leaves_the_store_alone(self):
        got = self.record("build", options=("--no-artifact",))
        self.assertEqual(got.rc, 0)
        self.assertNotIn("artifact", got.record)
        self.assertEqual(
            [c[:2] for c in got.klt_calls],
            [("cells", "--format"), ("stats", "--format")],
        )

    def test_a_precheck_of_another_gds_leaves_no_record_behind(self):
        job = {**PRECHECK_JOB, "input": {**PRECHECK_JOB["input"], "sha256": "f" * 64}}
        got = self.record("precheck", job=job)
        self.assertEqual(got.rc, 1)
        self.assertEqual(got.bundles, [])
        self.assertEqual(got.said, [])
        self.assertIn("the job prechecked a different GDS than the one staged", got.err)

    def test_a_record_is_written_once(self):
        first = self.record("build")
        second = self.record("build")
        self.assertEqual((first.rc, second.rc), (0, 1))
        self.assertEqual(second.bundles, first.bundles)
        self.assertIn("File exists", second.err)
        self.assertEqual(second.said, [])
        self.assertEqual(records.check_intact(first.bundles[0]), [])

    def test_the_group_defaults_to_the_shard_s_parent_directory(self):
        got = self.record("build", group="cryo4-build-1", named_group=False)
        self.assertEqual(got.rc, 0)
        self.assertEqual(got.record["job"]["group"], "cryo4-build-1")
        self.assertEqual(got.record["job"]["shard"], "s00")

    def test_a_precheck_record_is_named_after_the_submitted_label(self):
        got = self.record("precheck")
        self.assertEqual(got.bundles[0].name, f"20261126-093000-{SHARD_COMMIT[:7]}-die")
        self.assertEqual(got.record["record_id"], got.bundles[0].name)

    def test_staged_group_refuses_a_missing_or_foreign_submit_record(self):
        runs = self.home / "runs"
        with mock.patch.object(spot, "RUNS_DIR", runs):
            with self.assertRaises(spot.DriverError) as caught:
                spot_record.staged_group("g", "build")
            self.assertEqual(
                str(caught.exception),
                f"no build submit record for group g under {runs}",
            )
            self._json(runs / "g.submit.json", {"stage": "precheck", "group": "g"})
            with self.assertRaises(spot.DriverError):
                spot_record.staged_group("g", "build")

    def test_as_die_points_die_json_at_the_new_build(self):
        got = self.record("build", options=("--as-die",))
        self.assertEqual(got.rc, 0)
        die = got.die
        self.assertEqual(die["schema"], "gf180-cryo-char.layout.die/1")
        self.assertEqual(die["gds"], got.record["gds"])
        self.assertEqual(
            die["artifact"],
            {
                "manifest": "layout/artifacts.json",
                "name": got.record["artifact"]["name"],
            },
        )
        self.assertEqual(die["build_record"], got.record["record_id"])
        self.assertIsNone(die["precheck_record"])
        self.assertEqual(
            got.said[-1],
            f"layout/die.json names build {got.record['record_id']}"
            "; it has no precheck record yet",
        )

    def test_as_die_keeps_the_precheck_record_only_for_the_same_gds(self):
        same = {
            "gds": {"name": "chip_top.gds", "sha256": GDS_SHA, "bytes": 1},
            "precheck_record": "20261126-151012-c937349-die",
        }
        kept = self.record("build", die=same, options=("--as-die",))
        self.assertEqual(kept.die["precheck_record"], "20261126-151012-c937349-die")
        self.assertIn("and its precheck record", kept.said[-1])
        moved = self.record(
            "build",
            die={**same, "gds": {**same["gds"], "sha256": "f" * 64}},
            options=("--as-die",),
            when=SHARD_WHEN + dt.timedelta(seconds=1),
        )
        self.assertIsNone(moved.die["precheck_record"])
        self.assertIn("no precheck record yet", moved.said[-1])

    def test_as_die_without_the_artifact_fails_after_the_record_is_written(self):
        die = {"gds": {"sha256": "f" * 64}, "precheck_record": "old"}
        got = self.record("build", die=die, options=("--no-artifact", "--as-die"))
        self.assertEqual(got.rc, 1)
        self.assertEqual(got.record["status"], "pass")
        self.assertEqual(got.die, die)
        self.assertEqual(
            got.said, [f"wrote {got.bundles[0] / 'record.md'}: status pass"]
        )
        self.assertIn(
            "--as-die needs the GDS in the artifact store: drop --no-artifact", got.err
        )

    def test_as_die_ignores_a_record_that_did_not_pass(self):
        got = self.record(
            "build", job={**BUILD_JOB, "pass": False}, options=("--as-die",)
        )
        self.assertEqual(got.rc, 1)
        self.assertIsNone(got.die)
        self.assertEqual(len(got.said), 1)
        self.assertEqual(got.err, "")

    def test_is_die_needs_a_die_pointing_at_the_same_gds(self):
        absent = self.record("precheck", options=("--is-die",))
        self.assertEqual(absent.rc, 1)
        self.assertEqual(absent.record["status"], "pass")
        self.assertIn("there is no layout/die.json to point at this record", absent.err)

        other = {
            "schema": "gf180-cryo-char.layout.die/1",
            "gds": {"name": "chip_top.gds", "sha256": "f" * 64, "bytes": 1},
            "build_record": "20261126-130323-f191663-template",
            "precheck_record": None,
        }
        self.fresh_home()
        got = self.record("precheck", die=other, options=("--is-die",))
        self.assertEqual(got.rc, 1)
        self.assertEqual(got.die, other)
        self.assertIn(
            "the die in layout/die.json is not the GDS this record prechecked", got.err
        )

    def test_is_die_ignores_a_record_that_did_not_pass(self):
        die = {"gds": {"sha256": GDS_SHA}, "precheck_record": "old"}
        got = self.record(
            "precheck",
            die=die,
            job={**PRECHECK_JOB, "pass": False},
            options=("--is-die",),
        )
        self.assertEqual(got.rc, 1)
        self.assertEqual(got.die, die)
        self.assertEqual(len(got.said), 1)

    def test_build_then_precheck_leave_the_die_precheck_clean(self):
        built = self.record("build", options=("--as-die",))
        cleared = self.record("precheck", options=("--is-die",))
        self.assertEqual((built.rc, cleared.rc), (0, 0))
        die = cleared.die
        self.assertEqual(die["build_record"], built.record["record_id"])
        self.assertEqual(die["precheck_record"], cleared.record["record_id"])
        self.assertEqual(die["gds"], built.record["gds"])
        self.assertEqual(die["gds"]["sha256"], cleared.record["input"]["sha256"])
        self.assertEqual(
            cleared.said[-1],
            f"layout/die.json names precheck {cleared.record['record_id']}",
        )

    def test_spot_record_loads_without_cycle_and_cli_catches_driver_error(self):
        loaded = subprocess.run(
            [sys.executable, "-c", "import layout.spot_record"],
            cwd=REPO,
            capture_output=True,
            text=True,
        )
        self.assertEqual(loaded.returncode, 0, loaded.stderr)
        failed = subprocess.run(
            [
                sys.executable,
                "-m",
                "layout.spot",
                "build",
                "record",
                str(self.home / "missing-shard"),
            ],
            cwd=REPO,
            capture_output=True,
            text=True,
        )
        self.assertEqual(failed.returncode, 1)
        self.assertTrue(failed.stderr.startswith("error: "), failed.stderr)
        self.assertNotIn("Traceback", failed.stderr)


class KltWrapperTests(unittest.TestCase):
    def test_klt_runs_the_command_and_parses_its_json(self):
        done = subprocess.CompletedProcess(
            ["klt", "cells"], 0, stdout='{"top_cell_count": 1}\n', stderr=""
        )
        with mock.patch.object(spot_record.subprocess, "run", return_value=done) as run:
            self.assertEqual(
                spot_record.klt("cells", "--format", "json", "a.gds"),
                {"top_cell_count": 1},
            )
        run.assert_called_once_with(
            ["klt", "cells", "--format", "json", "a.gds"],
            capture_output=True,
            text=True,
        )

    def test_a_failed_klt_call_names_the_command_exit_code_and_stderr(self):
        done = subprocess.CompletedProcess(["klt"], 3, stdout="", stderr="boom\n")
        with (
            mock.patch.object(spot_record.subprocess, "run", return_value=done),
            self.assertRaises(spot.DriverError) as caught,
        ):
            spot_record.klt("artifact", "put", "a.gds")
        self.assertEqual(str(caught.exception), "klt artifact put a.gds exited 3: boom")

    def test_artifact_put_goes_through_klt(self):
        entry = {"sha256": GDS_SHA}
        with (
            mock.patch.object(
                spot_record, "klt", return_value={"entries": [entry]}
            ) as klt,
            mock.patch.object(
                spot_record.subprocess,
                "run",
                side_effect=AssertionError("artifact_put() must go through klt()"),
            ),
        ):
            self.assertEqual(
                spot_record.artifact_put(
                    Path("chip_top.gds"), "build/x/chip_top.gds", "librelane"
                ),
                entry,
            )
        klt.assert_called_once_with(
            "artifact",
            "put",
            "--format",
            "json",
            "--manifest",
            str(spot_record.ARTIFACTS),
            "--name",
            "build/x/chip_top.gds",
            "--producer-tool",
            "librelane",
            "chip_top.gds",
        )


if __name__ == "__main__":
    unittest.main()
