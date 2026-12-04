"""layout/klt.py: the one klt invocation, native-deck options and evidence hash that every
design/<name>/verify.py replays through (issue #137)."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from layout import klt, records


class NativeOptions(unittest.TestCase):
    def test_without_a_pdk_the_deck_is_resolved_from_the_environment(self):
        self.assertEqual(
            klt.native_options(),
            ["--engine", "klayout", "--pdk", "gf180mcuD", "--deck-var", "variant=D",
             "--deck-var", "decks=all", "--deck-var", "threads=1"],
        )

    def test_a_pdk_pins_its_root_and_the_decks_follow_the_caller(self):
        self.assertEqual(
            klt.native_options(Path("/pdk/gf180mcuD"), decks="all,-density"),
            ["--engine", "klayout", "--pdk", "gf180mcuD", "--pdk-root", "/pdk",
             "--deck-var", "variant=D", "--deck-var", "decks=all,-density",
             "--deck-var", "threads=1"],
        )


class Run(unittest.TestCase):
    def invoke(self, completed, **kwargs):
        with mock.patch.object(klt.subprocess, "run", return_value=completed) as run:
            report = klt.run(["drc", "x.gds"], **kwargs)
        return report, run.call_args

    def test_the_design_directory_and_environment_are_the_callers(self):
        request = {"layout": {"file": "x.gds"}}
        report, call = self.invoke(
            subprocess.CompletedProcess([], 0, stdout='{"status": "clean"}', stderr=""),
            request=request, cwd=Path("/design"), env={"PDK_ROOT": "/pdk"},
        )
        self.assertEqual(report, {"status": "clean"})
        self.assertEqual(
            call,
            mock.call(
                [klt.KLT, "drc", "x.gds", "--format", "json"],
                cwd=Path("/design"), env={"PDK_ROOT": "/pdk"}, input=json.dumps(request),
                capture_output=True, text=True,
            ),
        )

    def test_without_a_request_or_environment_the_child_inherits_the_parent(self):
        _, call = self.invoke(subprocess.CompletedProcess([], 0, stdout="{}", stderr=""))
        self.assertEqual(call.kwargs["input"], None)
        self.assertEqual(call.kwargs["env"], None)
        self.assertEqual(call.kwargs["cwd"], None)

    def test_an_accepted_exit_code_still_returns_its_report(self):
        report, _ = self.invoke(
            subprocess.CompletedProcess([], 3, stdout='{"status": "mismatch"}', stderr=""),
            codes=(0, 3),
        )
        self.assertEqual(report, {"status": "mismatch"})

    def test_an_unexpected_exit_code_raises_with_both_streams(self):
        completed = subprocess.CompletedProcess([], 2, stdout="", stderr="boom")
        with self.assertRaisesRegex(RuntimeError, r"\['drc', 'x\.gds'\]: .*boom"):
            self.invoke(completed)

    def test_a_report_that_is_not_json_raises_the_same_error(self):
        completed = subprocess.CompletedProcess([], 0, stdout="Traceback", stderr="klt died")
        with self.assertRaisesRegex(
            RuntimeError, r"\['drc', 'x\.gds'\]: exit 0 printed no JSON report: klt died"
        ):
            self.invoke(completed)


class Extract(unittest.TestCase):
    def argv(self, *args, **kwargs):
        with mock.patch.object(klt, "run", return_value={"status": "extracted"}) as run:
            report = klt.extract(*args, **kwargs)
        self.assertEqual(report, {"status": "extracted"})
        return run.call_args

    def test_by_default_only_the_top_metal_is_pinned_and_the_pdk_comes_from_the_environment(self):
        self.assertEqual(
            self.argv("x.gds", "top", "x.spice"),
            mock.call(
                ["extract", "x.gds", "--deck", "gf180mcu", "--top", "top", "--pdk", "gf180mcuD",
                 "--deck-option", "metal_top=11K", "-o", "x.spice"],
                cwd=None, env=None,
            ),
        )

    def test_a_pdk_pins_its_root_then_the_pins_and_parasitics_follow_the_deck_option(self):
        self.assertEqual(
            self.argv(
                Path("/design/x.gds"), "top", Path("/scratch/x.spice"),
                pdk=Path("/pdk/gf180mcuD"), pins=["a", "b"], parasitics=True,
                cwd=Path("/design"), env={"PDK_ROOT": "/pdk"},
            ),
            mock.call(
                ["extract", "/design/x.gds", "--deck", "gf180mcu", "--top", "top",
                 "--pdk", "gf180mcuD", "--pdk-root", "/pdk", "--deck-option", "metal_top=11K",
                 "--pins", "a,b", "--parasitics", "-o", "/scratch/x.spice"],
                cwd=Path("/design"), env={"PDK_ROOT": "/pdk"},
            ),
        )

    def test_no_metal_top_leaves_the_deck_option_out(self):
        self.assertEqual(
            self.argv("x.gds", "top", "x.spice", pdk="/pdk/gf180mcuD", metal_top=None).args[0],
            ["extract", "x.gds", "--deck", "gf180mcu", "--top", "top", "--pdk", "gf180mcuD",
             "--pdk-root", "/pdk", "-o", "x.spice"],
        )

    def test_a_relative_stream_and_netlist_are_passed_as_spelled(self):
        """A report names its netlist verbatim, so the bank's relative one must stay relative."""
        self.assertEqual(
            self.argv(Path("here/x.gds"), "top", "bank.extracted.spice"),
            mock.call(
                ["extract", "here/x.gds", "--deck", "gf180mcu", "--top", "top", "--pdk", "gf180mcuD",
                 "--deck-option", "metal_top=11K", "-o", "bank.extracted.spice"],
                cwd=None, env=None,
            ),
        )


class Shared(unittest.TestCase):
    def test_klt_is_the_interpreter_s_sibling(self):
        self.assertEqual(klt.KLT, Path(sys.executable).with_name("klt"))

    def test_sha_is_the_chunked_records_digest(self):
        self.assertIs(klt.sha, records.sha256_file)
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "evidence.gds"
            path.write_bytes(b"\x00\x06\x00\x02" * 100_000)
            self.assertEqual(klt.sha(path), hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
