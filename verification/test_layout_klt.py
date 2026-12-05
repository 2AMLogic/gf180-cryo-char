"""layout/klt.py: the one klt invocation, native-deck options and evidence hash that every
design/<name>/verify.py replays through (issue #137)."""

import hashlib
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from layout import klt, records

try:  # the selection generators import the binding; their check skips without it
    import klayout.db as db
except ImportError:
    db = None

ROOT = Path(__file__).resolve().parents[1]
MIM_VERIFIER = ROOT / "layout" / "mim" / "verify.py"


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


class SocketDescriptor(unittest.TestCase):
    """The one `klt.socket/1` envelope (issue #213): every generator hands nm and gets the bytes
    the seven hand-copied builders wrote."""

    PINS = [
        {"name": "vss", "layer": [36, 10], "x": 1500, "y": -2500},
        {"name": "en_482", "layer": [36, 10], "x": 12345, "y": 67890, "direction": "INPUT", "use": "SIGNAL"},
    ]
    WRITTEN = """{
  "schema": "klt.socket/1",
  "name": "m",
  "outline": {
    "x0": 0.0,
    "y0": 0.0,
    "x1": 2.0,
    "y1": 3.0
  },
  "pins": [
    {
      "name": "vss",
      "layer": [
        36,
        10
      ],
      "x": 1.5,
      "y": -2.5
    }
  ]
}
"""

    def test_the_outline_and_every_pin_point_are_written_in_um_with_further_keys_kept(self):
        self.assertEqual(
            klt.socket_descriptor("ro_bank", (-27450, -3000, 173870, 400860), self.PINS),
            {
                "schema": "klt.socket/1", "name": "ro_bank",
                "outline": {"x0": -27.45, "y0": -3.0, "x1": 173.87, "y1": 400.86},
                "pins": [
                    {"name": "vss", "layer": [36, 10], "x": 1.5, "y": -2.5},
                    {"name": "en_482", "layer": [36, 10], "x": 12.345, "y": 67.89,
                     "direction": "INPUT", "use": "SIGNAL"},
                ],
            },
        )
        self.assertEqual(
            list(klt.socket_descriptor("ro_bank", (0, 0, 1, 1), self.PINS)["pins"][1]),
            ["name", "layer", "x", "y", "direction", "use"],
        )

    def test_an_outline_that_is_not_x0_y0_x1_y1_is_refused(self):
        with self.assertRaises(ValueError):
            klt.socket_descriptor("m", (0, 0, 2000), [])

    def test_write_socket_indents_two_and_ends_with_one_newline(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "m.socket.json"
            klt.write_socket(path, klt.socket_descriptor("m", (0, 0, 2000, 3000), self.PINS[:1]))
            self.assertEqual(path.read_text(), self.WRITTEN)

    def test_every_tracked_socket_is_its_own_nm_values_through_the_helper(self):
        """The committed descriptors are evidence: fed each one's outline and pin points in nm,
        the helper hands back its exact bytes. The generators' own inputs are the regenerated
        diffs in the PR, not this loop."""
        tracked = [*ROOT.glob("design/*/*.socket.json"), *ROOT.glob("layout/selection/banks/*.socket.json")]
        self.assertGreater(len(tracked), 30)
        for path in tracked:
            socket = json.loads(path.read_text())
            descriptor = klt.socket_descriptor(
                socket["name"], [round(v * 1000) for v in socket["outline"].values()],
                [{**pin, "x": round(pin["x"] * 1000), "y": round(pin["y"] * 1000)} for pin in socket["pins"]],
            )
            self.assertEqual(json.dumps(descriptor, indent=2) + "\n", path.read_text(), str(path))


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


class SocketCheck(unittest.TestCase):
    def invoke(self, report, *args, **kwargs):
        with mock.patch.object(klt, "run", return_value=report) as run:
            result = klt.socket_check(*args, **kwargs)
        return result, run.call_args

    def test_the_arguments_design_directory_and_environment_are_the_callers(self):
        report = {"status": "pass", "checks": [{"check": "pins", "status": "pass"}]}
        result, call = self.invoke(
            report, Path("/design/x.gds"), Path("/design/x.socket.json"), "x",
            cwd=Path("/design"), env={"PDK_ROOT": "/pdk"},
        )
        self.assertIs(result, report)
        self.assertEqual(
            call,
            mock.call(
                ["socket-check", Path("/design/x.gds"), "--socket", Path("/design/x.socket.json"), "--top", "x"],
                cwd=Path("/design"), env={"PDK_ROOT": "/pdk"}, codes=(0, 3),
            ),
        )

    def test_a_check_that_does_not_pass_raises_with_its_checks(self):
        with self.assertRaisesRegex(ValueError, r"x: socket check fail: \['pad off-centre'\]"):
            self.invoke({"status": "fail", "checks": ["pad off-centre"]}, "x.gds", "x.socket.json", "x")


class LefAbstract(unittest.TestCase):
    PASS = {"pin_count": 3, "unroutable_pins": [], "self_check": {"status": "pass"}}

    def invoke(self, report, *args, **kwargs):
        with mock.patch.object(klt, "run", return_value=report) as run:
            result = klt.lef_abstract(*args, **kwargs)
        return result, run.call_args

    def test_without_a_pdk_or_options_only_the_pinned_flags_are_passed(self):
        result, call = self.invoke(
            self.PASS, Path("/design/x.gds"), Path("/design/x.socket.json"), "x", Path("/scratch/x.lef"),
            cwd=Path("/design"), env={"PDK_ROOT": "/pdk"},
        )
        self.assertIs(result, self.PASS)
        self.assertEqual(
            call,
            mock.call(
                ["lef-abstract", Path("/design/x.gds"), "--socket", Path("/design/x.socket.json"),
                 "--macro-name", "x", "--cell-library", "gf180mcu_fd_sc_mcu7t5v0", "--pdk", "gf180mcuD",
                 "--top", "x", "-o", Path("/scratch/x.lef")],
                cwd=Path("/design"), env={"PDK_ROOT": "/pdk"}, codes=(0, 3),
            ),
        )

    def test_a_pdk_pins_its_root_and_the_optional_flags_follow_the_caller(self):
        _, call = self.invoke(
            self.PASS, "x.gds", "x.socket.json", "x", "x.lef", macro_name="x_macro",
            cell_library="gf180mcu_osu_sc_gp12t3v3", pdk=Path("/pdk/gf180mcuD"), symmetry="X Y",
            obs_mode="coarse",
        )
        self.assertEqual(
            call,
            mock.call(
                ["lef-abstract", "x.gds", "--socket", "x.socket.json", "--macro-name", "x_macro",
                 "--cell-library", "gf180mcu_osu_sc_gp12t3v3", "--pdk", "gf180mcuD", "--pdk-root", "/pdk",
                 "--top", "x", "--symmetry", "X Y", "--obs-mode", "coarse", "-o", "x.lef"],
                cwd=None, env=None, codes=(0, 3),
            ),
        )

    def test_the_expected_pin_count_passes_when_covered(self):
        result, _ = self.invoke(self.PASS, "x.gds", "x.socket.json", "x", "x.lef", expected_pins=3)
        self.assertIs(result, self.PASS)

    def test_an_abstract_covering_another_pin_count_raises(self):
        with self.assertRaisesRegex(ValueError, r"x: the LEF abstract covers 3 pins, expected 4"):
            self.invoke(self.PASS, "x.gds", "x.socket.json", "x", "x.lef", expected_pins=4)

    def test_an_unroutable_pin_raises(self):
        report = dict(self.PASS, unroutable_pins=["vss"])
        with self.assertRaisesRegex(ValueError, r"x: unroutable LEF pins: \['vss'\]"):
            self.invoke(report, "x.gds", "x.socket.json", "x", "x.lef")

    def test_a_failed_self_check_raises(self):
        report = dict(self.PASS, self_check={"status": "fail", "overlap": ["vss", "vdd"]})
        with self.assertRaisesRegex(ValueError, r"x: LEF self-check fail: .*'overlap': \['vss', 'vdd'\]"):
            self.invoke(report, "x.gds", "x.socket.json", "x", "x.lef")


class ExitThreeReachesTheGuards(unittest.TestCase):
    """klt exits 3 with a JSON report when a check fails: the helpers must raise their
    documented ValueError from it, not run's RuntimeError."""

    def completed(self, report):
        return subprocess.CompletedProcess([], 3, stdout=json.dumps(report), stderr="")

    def test_a_failed_socket_check_raises_value_error(self):
        report = {"status": "fail", "checks": ["pin renamed"]}
        with mock.patch.object(klt.subprocess, "run", return_value=self.completed(report)):
            with self.assertRaisesRegex(ValueError, r"x: socket check fail: \['pin renamed'\]"):
                klt.socket_check("x.gds", "x.socket.json", "x")

    def test_a_failed_lef_self_check_raises_value_error(self):
        report = {"pin_count": 3, "unroutable_pins": [], "self_check": {"status": "fail"}}
        with mock.patch.object(klt.subprocess, "run", return_value=self.completed(report)):
            with self.assertRaisesRegex(ValueError, r"x: LEF self-check fail"):
                klt.lef_abstract("x.gds", "x.socket.json", "x", "x.lef")


class Shared(unittest.TestCase):
    def test_klt_is_the_interpreter_s_sibling(self):
        self.assertEqual(klt.KLT, Path(sys.executable).with_name("klt"))

    def test_sha_is_the_chunked_records_digest(self):
        self.assertIs(klt.sha, records.sha256_file)
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "evidence.gds"
            path.write_bytes(b"\x00\x06\x00\x02" * 100_000)
            self.assertEqual(klt.sha(path), hashlib.sha256(path.read_bytes()).hexdigest())


class SelectionCallers(unittest.TestCase):
    """The selection generators replay through this module too (issue #189): neither keeps a
    private `KLT`, `run` or native-deck option list, and each `run` is the shared invocation
    bound to its own directory, as the copies were."""

    def test_no_selection_module_keeps_a_private_klt_invocation(self):
        for path in sorted((ROOT / "layout" / "selection").glob("*.py")):
            copies = [line for line in path.read_text().splitlines()
                      if re.match(r"KLT\s*=", line) or "subprocess.run([KLT" in line]
            self.assertEqual(copies, [], path.name)

    @unittest.skipIf(db is None, "the pinned klayout binding is not installed")
    def test_each_generator_binds_the_shared_invocation_to_its_own_directory(self):
        from layout.selection import route, switch_banks

        for module in (route, switch_banks):
            with self.subTest(module=module.__name__):
                self.assertIs(getattr(module.run, "func", None), klt.run)
                self.assertEqual(module.run.keywords, {"cwd": module.HERE})
                self.assertFalse(hasattr(module, "NATIVE"))
        self.assertIs(switch_banks.KLT, klt.KLT)


class MimVerifier(unittest.TestCase):
    """The MIM verifier replays through this module too (issue #349): it keeps no private
    `KLT`, `run`, native-deck option list or evidence digest, and binds this module's own."""

    PRIVATE = (
        r"^KLT\s*=", r"^def run\(", r"subprocess\.run\(\[KLT",
        r'"--deck-var"|"--pdk-root"', r"hashlib\.sha256\(",
    )

    def test_the_verifier_keeps_no_private_klt_invocation(self):
        copies = [line for line in MIM_VERIFIER.read_text().splitlines()
                  if any(re.search(pattern, line) for pattern in self.PRIVATE)]
        self.assertEqual(copies, [], MIM_VERIFIER.name)

    @unittest.skipIf(db is None, "the pinned klayout binding is not installed")
    def test_the_verifier_binds_the_shared_invocation(self):
        with mock.patch.object(sys, "path", [str(MIM_VERIFIER.parent), *sys.path]):
            verify = runpy.run_path(str(MIM_VERIFIER))
        for name in ("KLT", "run", "native_options", "sha"):
            with self.subTest(name=name):
                self.assertIs(verify.get(name), getattr(klt, name))


class Envelope(unittest.TestCase):
    PDK = Path("/pdk")

    def test_the_pdk_root_is_recorded_as_a_placeholder(self):
        report = {"deck": "/pdk/gf180mcuD/tech/gf180mcu.drc"}
        self.assertEqual(
            klt.envelope(report, self.PDK),
            '{\n  "deck": "$PDK_ROOT/gf180mcuD/tech/gf180mcu.drc"\n}\n',
        )

    def test_only_the_volatile_fields_are_dropped_and_the_payload_is_kept(self):
        payload = {
            "status": "extracted",
            "timing": {"total_seconds": 1.413},
            "provenance": {
                "pdk": {"name": "gf180mcuD", "ambiguous_sources": ["search root: ~/.ciel"]},
                "klt_version": "0.9.2",
            },
            "devices": [{"timing": "kept"}],
        }
        before = json.dumps(payload)
        self.assertEqual(
            json.loads(klt.envelope(payload, self.PDK)),
            {
                "status": "extracted",
                "provenance": {"pdk": {"name": "gf180mcuD"}, "klt_version": "0.9.2"},
                "devices": [{"timing": "kept"}],
            },
        )
        self.assertEqual(json.dumps(payload), before)
        self.assertEqual(
            json.loads(klt.envelope({"provenance": {"pdk": None}}, self.PDK)),
            {"provenance": {"pdk": None}},
        )

    def test_the_volatile_paths_are_the_callers_to_choose(self):
        self.assertEqual(
            json.loads(klt.envelope({"a": 1, "timing": 2}, self.PDK, volatile=(("a",),))),
            {"timing": 2},
        )


class StoreEnvelopes(unittest.TestCase):
    PDK = Path("/pdk")

    def setUp(self):
        tmp = [tempfile.TemporaryDirectory() for _ in range(2)]
        for t in tmp:
            self.addCleanup(t.cleanup)
        self.dest, self.scratch = (Path(t.name) for t in tmp)
        self.reports = {"a.json": {"deck": "/pdk/x", "n": 1}, "b.json": {"n": 2}}
        self.envelopes = {n: klt.envelope(r, self.PDK) for n, r in self.reports.items()}

    def committed(self):
        return {p.name: p.read_text() for p in self.dest.iterdir()}

    def replay(self, envelopes=None):
        klt.store_envelopes(
            self.envelopes if envelopes is None else envelopes,
            self.dest, record=False, pdk_root=self.PDK, scratch=self.scratch,
        )

    def test_record_writes_every_envelope(self):
        klt.store_envelopes(self.envelopes, self.dest, record=True)
        self.assertEqual(self.committed(), self.envelopes)

    def test_a_faithful_replay_writes_nothing_to_dest(self):
        klt.store_envelopes(self.envelopes, self.dest, record=True)
        self.replay()
        self.assertEqual(self.committed(), self.envelopes)

    def test_replay_without_a_pdk_root_detects_a_changed_deck_path(self):
        klt.store_envelopes(self.envelopes, self.dest, record=True)
        klt.store_envelopes(self.envelopes, self.dest, record=False)
        path = self.dest / "a.json"
        path.write_text(path.read_text().replace("$PDK_ROOT/x", "None/x"))
        with self.assertRaisesRegex(ValueError, r"a\.json"):
            klt.store_envelopes(self.envelopes, self.dest, record=False)

    def test_scratch_stages_every_envelope(self):
        klt.store_envelopes(self.envelopes, self.dest, record=True)
        self.replay()
        self.assertEqual({p.name: p.read_text() for p in self.scratch.iterdir()}, self.envelopes)

    def test_a_committed_envelope_is_normalised_before_the_comparison(self):
        committed = {"deck": "$PDK_ROOT/x", "n": 1, "timing": {"s": 9},
                     "provenance": {"pdk": {"ambiguous_sources": ["/elsewhere"]}}}
        (self.dest / "a.json").write_text(json.dumps(committed, indent=2) + "\n")
        (self.dest / "b.json").write_text(self.envelopes["b.json"])
        self.replay({"a.json": klt.envelope({"deck": "/pdk/x", "n": 1, "provenance": {"pdk": {}}},
                                            self.PDK), "b.json": self.envelopes["b.json"]})

    def test_an_altered_envelope_is_named_alone(self):
        klt.store_envelopes(self.envelopes, self.dest, record=True)
        altered = dict(self.envelopes, **{"b.json": klt.envelope({"n": 3}, self.PDK)})
        with self.assertRaises(ValueError) as caught:
            self.replay(altered)
        self.assertIn("b.json", str(caught.exception))
        self.assertNotIn("a.json", str(caught.exception))
        self.assertEqual(self.committed(), self.envelopes)

    def test_missing_and_unreadable_envelopes_are_stale(self):
        (self.dest / "a.json").write_text("{not json")
        with self.assertRaises(ValueError) as caught:
            self.replay()
        self.assertIn("a.json", str(caught.exception))
        self.assertIn("b.json", str(caught.exception))

    def test_a_committed_envelope_that_is_not_an_object_is_stale(self):
        (self.dest / "a.json").write_text("[1]")
        (self.dest / "b.json").write_text(self.envelopes["b.json"])
        with self.assertRaises(ValueError) as caught:
            self.replay()
        self.assertIn("a.json", str(caught.exception))
        self.assertNotIn("b.json", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
