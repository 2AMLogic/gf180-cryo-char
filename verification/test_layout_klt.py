"""layout/klt.py: the one klt invocation, native-deck options, rule-category listing, native and
curated DRC calls, curated LVS request, LVS match check and evidence hash that every
design/<name>/verify.py replays through (issues #137, #199, #202, #228)."""

import ast
import contextlib
import gzip
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import runpy
import shutil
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
THIS_FILE = str(Path(__file__).resolve().relative_to(ROOT))

FAKE_KLT = """#!/usr/bin/env python3
# klt <args> --format json: the stub logs its argv and working directory, prints
# the report $STUB_KLT_REPORT names as written and exits $STUB_KLT_EXIT.
import json
import os
import sys

with open(os.environ["STUB_KLT_LOG"], "a") as log:
    log.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd()}) + "\\n")
if os.environ.get("STUB_KLT_REPORT"):
    with open(os.environ["STUB_KLT_REPORT"]) as report:
        sys.stdout.write(report.read())
sys.exit(int(os.environ.get("STUB_KLT_EXIT", "0")))
"""


class Captured(Exception):
    """Raised by a recorder once it has taken the request a verifier handed `run`."""


@contextlib.contextmanager
def loaded(path, on_path):
    """A verifier loaded as its own test loads it. The modules it imports beside itself by their
    bare names (`generate`, `verify`, ...) are dropped again afterwards, and any that another test
    was holding are put back."""
    bare = ("generate", "verify", "build", "toolchain_pin", "probe")
    held = {name: sys.modules.pop(name) for name in bare if name in sys.modules}
    for directory in on_path:
        sys.path.insert(0, str(ROOT / directory))
    try:
        spec = importlib.util.spec_from_file_location("hand_copied_" + Path(path).stem, ROOT / path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        yield module
    finally:
        for directory in on_path:
            sys.path.remove(str(ROOT / directory))
        for name in bare:
            sys.modules.pop(name, None)
        sys.modules.update(held)


def native_call(gds, top, *, decks="all", pinned=False, output=None):
    """A native DRC call as a verifier spells it, for `DrcCallSites.BEFORE`: the foundry GF180D deck
    `decks`, its root passed as `--pdk-root` when `pinned`, held to the scratch manifest."""
    call = (
        f"drc {gds} --deck gf180mcu --top {top} --engine klayout --pdk gf180mcuD "
        + ("--pdk-root /pdk " if pinned else "")
        + f"--deck-var variant=D --deck-var decks={decks} --deck-var threads=1 "
        "--expect-rule-categories-file @/categories.txt"
    )
    return f"{call} -o {output}" if output else call


def curated_call(gds, top, output=None):
    """A curated DRC call as a verifier spells it, for `DrcCallSites.BEFORE`."""
    call = f"drc {gds} --deck gf180mcu --top {top}"
    return f"{call} -o {output}" if output else call


def under(directory, codes=(0,)):
    """The `run` arguments of a call a verifier makes in its own directory, for
    `DrcCallSites.BEFORE`."""
    return {"codes": codes, "cwd": f"$ROOT/design/{directory}"}


def lvs_report(pins, *, status="match", rows=None, layout=None, swap=False):
    """A `klt lvs` report as the verifiers read it, for `LvsMatched` and `LvsMatchedCallSites`: `status`
    over `pins`, every count row numbering `len(pins)` unless `rows` names its kind, each pin paired
    with a layout pin named through `layout`, by default its own name in lower case as the runset
    engine spells it, and one internal net that is no pin. `swap` exchanges the first two layout
    pin names."""
    numbers = {"nets": len(pins), "devices": len(pins), "pins": len(pins)} | (rows or {})
    names = [pin.lower() if layout is None else layout(pin) for pin in pins]
    if swap:
        names[:2] = reversed(names[:2])
    return {
        "status": status,
        "counts": {kind: {"layout": n, "reference": n, "matched": n} for kind, n in numbers.items()},
        "net_correspondence": [
            {"layout": name, "reference": pin, "pin": True} for name, pin in zip(names, pins)
        ] + [{"layout": "inb", "reference": "INB", "pin": False}],
    }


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


class RuleCategories(unittest.TestCase):
    """The one rule-category listing (issue #202): eight verifiers each ran `klt drc
    --list-rule-categories` and wrote the manifest by hand."""

    NAMES = [f"RULE.{i}" for i in range(763)]

    def invoke(self, stdout, *args, **kwargs):
        """`rule_categories` into a scratch directory, klt answered with `stdout`."""
        completed = subprocess.CompletedProcess([], 0, stdout=stdout, stderr="")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name) / "categories.txt"
        with mock.patch.object(klt.subprocess, "run", return_value=completed) as run:
            result = klt.rule_categories(self.dest, *args, **kwargs)
        return result, run.call_args

    def test_the_deck_is_listed_from_the_environment_and_must_name_763_unique_categories(self):
        self.assertEqual(klt.NATIVE_CATEGORIES, 763)
        listing = "\n".join(self.NAMES) + "\n"
        result, call = self.invoke(listing)
        self.assertEqual(result, (self.dest, self.NAMES))
        self.assertEqual(self.dest.read_text(), listing)
        self.assertEqual(
            call,
            mock.call(
                [klt.KLT, "drc", "--deck", "gf180mcu", *klt.native_options(),
                 "--list-rule-categories"],
                capture_output=True, text=True, check=True, env=None,
            ),
        )

    def test_another_count_is_refused_naming_both(self):
        with self.assertRaisesRegex(ValueError, r"762 rule categories, expected 763"):
            self.invoke("\n".join(self.NAMES[:-1]) + "\n")

    def test_a_category_listed_twice_is_refused(self):
        with self.assertRaisesRegex(ValueError, "twice"):
            self.invoke("A.1\nB.2\nA.1\n", expected=None)

    def test_a_narrowed_deck_leaves_its_count_open_and_names_its_decks(self):
        """The array banks run `all,-density` and hold their runs to whatever it lists: the count
        the other verifiers pin is the complete deck's."""
        result, call = self.invoke("A.1\nB.2\n", decks="all,-density", expected=None)
        self.assertEqual(result, (self.dest, ["A.1", "B.2"]))
        self.assertEqual(
            call.args[0],
            [klt.KLT, "drc", "--deck", "gf180mcu", *klt.native_options(decks="all,-density"),
             "--list-rule-categories"],
        )

    def test_a_pdk_pins_its_root_and_the_environment_is_the_callers(self):
        _, call = self.invoke(
            "A.1\n", Path("/pdk/gf180mcuD"), expected=None, env={"PDK_ROOT": "/elsewhere"},
        )
        options = call.args[0]
        self.assertEqual(options[options.index("--pdk-root") + 1], "/pdk")
        self.assertEqual(call.kwargs["env"], {"PDK_ROOT": "/elsewhere"})


class NativeDrc(unittest.TestCase):
    """The one native `klt drc` call (issue #202): eight verifiers assembled it and seven read the
    report's status and coverage back by hand, two only counting the categories and one accepting
    any superset of the manifest."""

    RULES = ["RULE.0", "RULE.1", "RULE.2", "RULE.3"]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.scratch = Path(tmp.name)

    def manifest(self, rules=None):
        path = self.scratch / "categories.txt"
        path.write_text("\n".join(self.RULES if rules is None else rules) + "\n")
        return path

    def report(self, **changes):
        return {
            "status": "clean", "violation_count": 0, "violations": [], "rule_counts": {},
            "coverage": {"rules_checked": self.RULES}, "provenance": {"deck": "gf180mcu.drc"},
        } | changes

    def invoke(self, report, *args, clean=True, **kwargs):
        with mock.patch.object(klt, "run", return_value=report) as run:
            result = klt.native_drc(*args, clean=clean, **kwargs)
        return result, run.call_args

    def test_the_stream_deck_options_and_manifest_are_the_callers(self):
        manifest = self.manifest()
        report = self.report()
        result, call = self.invoke(
            report, Path("/design/x.gds"), "x", manifest, pdk=Path("/pdk/gf180mcuD"),
            decks="all,-density", codes=(0, 3), cwd=Path("/design"), env={"PDK_ROOT": "/pdk"},
            output=self.scratch / "drc-native-x.json",
        )
        self.assertIs(result, report)
        self.assertEqual(
            call,
            mock.call(
                ["drc", "/design/x.gds", "--deck", "gf180mcu", "--top", "x",
                 *klt.native_options(Path("/pdk/gf180mcuD"), "all,-density"),
                 "--expect-rule-categories-file", str(manifest),
                 "-o", str(self.scratch / "drc-native-x.json")],
                codes=(0, 3), cwd=Path("/design"), env={"PDK_ROOT": "/pdk"},
            ),
        )

    def test_no_pdk_leaves_the_deck_to_the_environment_and_no_report_file_is_asked_for(self):
        manifest = self.manifest()
        _, call = self.invoke(self.report(), "x.gds", "x", manifest)
        self.assertEqual(
            call,
            mock.call(
                ["drc", "x.gds", "--deck", "gf180mcu", "--top", "x", *klt.native_options(),
                 "--expect-rule-categories-file", str(manifest)],
                codes=(0,), cwd=None, env=None,
            ),
        )

    def test_a_clean_report_that_checked_exactly_the_manifest_is_returned_in_any_order(self):
        report = self.report(coverage={"rules_checked": self.RULES[::-1]})
        result, _ = self.invoke(report, "x.gds", "x", self.manifest())
        self.assertIs(result, report)

    def test_a_violation_is_refused_with_what_the_deck_reported(self):
        report = self.report(status="violations", violation_count=2, rule_counts={"M1.1": 2})
        with self.assertRaisesRegex(
            ValueError,
            r"x: native DRC violations with 2 violations and 4 of 4 rule categories "
            r"checked: \{'M1\.1': 2\}",
        ):
            self.invoke(report, "x.gds", "x", self.manifest())

    def test_a_category_the_manifest_does_not_name_is_refused_at_an_equal_count(self):
        report = self.report(coverage={"rules_checked": self.RULES[:3] + ["OTHER.1"]})
        with self.assertRaisesRegex(ValueError, "x: native DRC clean with 0 violations and 4 of 4"):
            self.invoke(report, "x.gds", "x", self.manifest())

    def test_a_category_checked_twice_is_refused_though_the_sets_agree(self):
        """The diodes compared lengths as well as sets: a repeated name hides from the sets
        alone."""
        report = self.report(coverage={"rules_checked": self.RULES + self.RULES[:1]})
        with self.assertRaisesRegex(ValueError, "5 of 4 rule categories"):
            self.invoke(report, "x.gds", "x", self.manifest())

    def test_too_few_categories_checked_is_refused(self):
        report = self.report(coverage={"rules_checked": self.RULES[:3]})
        with self.assertRaisesRegex(ValueError, "3 of 4 rule categories"):
            self.invoke(report, "x.gds", "x", self.manifest())

    def test_a_violations_report_that_exits_three_is_refused_as_a_value_error(self):
        """klt exits 3 with its report when it finds violations; a verifier accepting that code
        reads the findings from the ValueError, not from run's RuntimeError."""
        completed = subprocess.CompletedProcess(
            [], 3, stdout=json.dumps(self.report(status="violations", violation_count=1)), stderr=""
        )
        with mock.patch.object(klt.subprocess, "run", return_value=completed):
            with self.assertRaisesRegex(ValueError, "x: native DRC violations with 1 violations"):
                klt.native_drc("x.gds", "x", self.manifest(), codes=(0, 3))

    def test_clean_false_hands_the_report_back_unread(self):
        """The array banks read their cells' native reports themselves, to name every failing
        one."""
        report = self.report(status="violations", violation_count=2, coverage={})
        result, _ = self.invoke(report, "x.gds", "x", self.manifest(), clean=False)
        self.assertIs(result, report)

    def test_a_relative_manifest_is_read_from_the_working_directory_klt_ran_in(self):
        """klt resolves the manifest against ``cwd``; the coverage check must read the same file,
        not one by that name in the caller's own directory."""
        workdir = self.scratch / "work"
        workdir.mkdir()
        (workdir / "categories.txt").write_text("\n".join(self.RULES) + "\n")
        report = self.report()
        result, call = self.invoke(report, "x.gds", "x", Path("categories.txt"), cwd=workdir)
        self.assertIs(result, report)
        self.assertIn("categories.txt", call.args[0])


class CuratedDrc(unittest.TestCase):
    """The one curated `klt drc` call (issue #202): what the curated deck may flag is each
    verifier's own, a control's or a library's, so its report comes back unread."""

    CLEAN = {"status": "clean", "rule_counts": {}}

    def invoke(self, *args, **kwargs):
        with mock.patch.object(klt, "run", return_value=self.CLEAN) as run:
            result = klt.curated_drc(*args, **kwargs)
        return result, run.call_args

    def test_by_default_a_clean_exit_is_required_and_nothing_else_is_passed(self):
        result, call = self.invoke("x.gds", "x")
        self.assertIs(result, self.CLEAN)
        self.assertEqual(
            call,
            mock.call(
                ["drc", "x.gds", "--deck", "gf180mcu", "--top", "x"], codes=(0,), cwd=None, env=None
            ),
        )

    def test_the_codes_directory_environment_and_report_file_are_the_callers(self):
        _, call = self.invoke(
            Path("/design/x.gds"), "x", codes=(0, 3), cwd=Path("/design"), env={"PDK_ROOT": "/pdk"},
            output=Path("/scratch/drc-curated-x.json"),
        )
        self.assertEqual(
            call,
            mock.call(
                ["drc", "/design/x.gds", "--deck", "gf180mcu", "--top", "x",
                 "-o", "/scratch/drc-curated-x.json"],
                codes=(0, 3), cwd=Path("/design"), env={"PDK_ROOT": "/pdk"},
            ),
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

    def test_the_executable_is_the_pinned_sibling_unless_the_caller_names_one(self):
        _, call = self.invoke(
            subprocess.CompletedProcess([], 0, stdout="{}", stderr=""),
            klt="/pins/signoff/bin/klt",
        )
        self.assertEqual(
            call.args[0], ["/pins/signoff/bin/klt", "drc", "x.gds", "--format", "json"]
        )

    def test_the_exit_code_is_returned_beside_the_report_when_asked_for(self):
        returned, _ = self.invoke(
            subprocess.CompletedProcess([], 3, stdout='{"status": "mismatch"}', stderr=""),
            codes=(0, 3), exit=True,
        )
        self.assertEqual(returned, (3, {"status": "mismatch"}))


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


class LvsRequest(unittest.TestCase):
    """The one curated-deck `klt lvs` request (issue #199): nine call sites hand this builder their
    differences and get back the bytes each hand-copied."""

    FET = {"nfet": ["L", "W"], "pfet": ["L", "W"]}
    WITH_11K = '"layout": {"file": "x.gds", "deck": "gf180mcu", "top": "t", "deck_options": {"metal_top": "11K"}, '
    PINS = '"declared_pins": ["a", "b"]'
    REFERENCE = '"reference": {"netlist": "x.spice", "top": "t", "form": "subckt-call", "deck": "gf180mcu"'
    COMPARED = '"anchor_top_level_pins": true, "compare_parameters": {"nfet": ["L", "W"], "pfet": ["L", "W"]}'

    def dumps(self, *args, **kwargs):
        return json.dumps(klt.lvs_request(*args, **kwargs))

    def test_by_default_both_sides_are_flattened_anchored_and_compared_on_the_11k_stack(self):
        self.assertEqual(
            self.dumps("x.gds", "t", "x.spice", ["a", "b"], compare=self.FET),
            "{" + self.WITH_11K + self.PINS + "}, " + self.REFERENCE + "}, "
            '"options": {"flatten_layout": true, "flatten_reference": true, "combine_devices": false, '
            + self.COMPARED + '}, "portable_paths": true}',
        )

    def test_a_device_map_and_renamed_pins_are_written_only_when_asked_for(self):
        self.assertEqual(
            self.dumps("x.gds", "t", "x.spice", ["a", "b"], compare=self.FET, device_map={"m": "nfet"},
                       rename_pins=True),
            "{" + self.WITH_11K + self.PINS + ', "rename_declared_pins": true}, ' + self.REFERENCE
            + ', "device_map": {"m": "nfet"}}, "options": {"flatten_layout": true, '
            '"flatten_reference": true, "combine_devices": false, ' + self.COMPARED
            + '}, "portable_paths": true}',
        )

    def test_none_leaves_klt_its_own_top_metal_device_combining_and_paths(self):
        self.assertEqual(
            self.dumps("x.gds", "t", "x.spice", ["a", "b"], compare=self.FET, metal_top=None,
                       combine_devices=None, portable_paths=None),
            '{"layout": {"file": "x.gds", "deck": "gf180mcu", "top": "t", ' + self.PINS + "}, "
            + self.REFERENCE + '}, "options": {"flatten_layout": true, "flatten_reference": true, '
            + self.COMPARED + "}}",
        )

    def test_the_pins_and_parameters_are_the_callers_own_and_every_call_is_a_fresh_request(self):
        """A verifier points its fault run at another stream by rewriting `layout.file`."""
        pins, compare = ["a"], {"rm2": ["L", "W"]}
        first = klt.lvs_request("x.gds", "t", "x.spice", pins, compare=compare)
        self.assertIs(first["layout"]["declared_pins"], pins)
        self.assertIs(first["options"]["compare_parameters"], compare)
        first["layout"]["file"] = "open.gds"
        again = klt.lvs_request("x.gds", "t", "x.spice", pins, compare=compare)
        self.assertEqual(again["layout"]["file"], "x.gds")


class LvsMatched(unittest.TestCase):
    """The one LVS match check (issue #228). Eleven hand-rolled status, count and pin-correspondence
    blocks across ten verifiers are this function: every count row one number on the layout, the
    reference and the matched side, the pin row numbering the pins, the nets and devices bounds a
    caller names, and every declared pin paired with its same-named layout pin, case-insensitively."""

    PINS = ["en", "Out", "VSS"]
    DIODES = ["VSS", "C445", "A446", "C446", "C450", "A451", "C451"]
    # The three verifiers that compared counts alone; their committed reports now read the pins too.
    GAINED = ("array-banks", "isolated-fets", "ro-crossing")

    def refused(self, report, pins=None, **kwargs):
        with self.assertRaises(ValueError) as refused:
            klt.lvs_matched(report, self.PINS if pins is None else pins, **kwargs)
        return str(refused.exception)

    def test_a_clean_match_hands_back_the_counts_and_an_unflagged_net_is_no_pin(self):
        report = lvs_report(self.PINS, layout=str)
        self.assertEqual(klt.lvs_matched(report, self.PINS), report["counts"])
        self.assertIs(klt.lvs_matched(report, self.PINS), report["counts"])

    def test_layout_reference_and_pins_are_compared_case_insensitively(self):
        report = lvs_report(self.PINS)
        self.assertIs(klt.lvs_matched(report, ["EN", "out", "vss"]), report["counts"])

    def test_another_status_is_refused_with_the_label_and_bare_without_one(self):
        report = lvs_report(self.PINS, status="mismatch")
        self.assertRegex(self.refused(report, label="ro_bank"), r"^ro_bank: incomplete LVS mismatch")
        self.assertRegex(self.refused(report), r"^incomplete LVS mismatch")
        self.assertRegex(self.refused({}), r"^incomplete LVS None, rows \['pins', 'nets', 'devices'\]: \{\}")

    def test_a_row_that_differs_between_the_sides_is_refused_naming_it(self):
        for kind in ("nets", "devices", "pins"):
            report = lvs_report(self.PINS)
            report["counts"][kind]["matched"] -= 1
            with self.subTest(kind=kind):
                self.assertRegex(self.refused(report), rf"incomplete LVS match, rows \['{kind}'\]")

    def test_the_pin_row_numbers_the_pins_and_a_bound_is_held_only_where_given(self):
        self.assertRegex(self.refused(lvs_report(self.PINS, rows={"pins": 2})), r"rows \['pins'\]")
        self.assertRegex(self.refused(lvs_report(self.PINS), nets=4), r"rows \['nets'\]")
        self.assertRegex(self.refused(lvs_report(self.PINS), devices=1), r"rows \['devices'\]")
        self.assertRegex(self.refused(lvs_report(self.PINS), nets=4, devices=1), r"rows \['nets', 'devices'\]")
        report = lvs_report(self.PINS, rows={"nets": 1, "devices": 9})
        self.assertIs(klt.lvs_matched(report, self.PINS), report["counts"])

    def test_a_row_a_bound_names_must_be_there(self):
        for gone in ("pins", "nets", "devices"):
            report = lvs_report(self.PINS)
            del report["counts"][gone]
            with self.subTest(gone=gone):
                self.assertRegex(self.refused(report, nets=3, devices=3), rf"rows \['{gone}'\]")
        report = lvs_report(self.PINS)
        report["counts"] = None
        self.assertRegex(self.refused(report, nets=3, devices=3),
                         r"rows \['pins', 'nets', 'devices'\]: \{\}")

    def test_a_count_row_missing_a_side_or_a_value_is_refused_with_or_without_bounds(self):
        for kind in ("pins", "nets", "devices"):
            for side in ("layout", "reference", "matched"):
                for how in ("deleted", "null"):
                    report = lvs_report(self.PINS)
                    if how == "deleted":
                        del report["counts"][kind][side]
                    else:
                        report["counts"][kind][side] = None
                    with self.subTest(kind=kind, side=side, how=how):
                        self.assertRegex(self.refused(report, nets=3, devices=3), rf"rows \['{kind}'\]")
                        self.assertRegex(self.refused(report), rf"rows \['{kind}'\]")

    def test_a_count_row_must_agree_in_every_value_and_hold_nonnegative_whole_numbers(self):
        for kind in ("pins", "nets", "devices"):
            for extra in ({"total": 2}, {"total": None}, {"total": "3"}):
                report = lvs_report(self.PINS)
                report["counts"][kind].update(extra)
                with self.subTest(kind=kind, extra=extra):
                    self.assertRegex(self.refused(report, nets=3, devices=3), rf"rows \['{kind}'\]")
                    self.assertRegex(self.refused(report), rf"rows \['{kind}'\]")
            report = lvs_report(self.PINS)
            report["counts"][kind]["total"] = 3
            with self.subTest(kind=kind, agreeing="total"):
                self.assertIs(klt.lvs_matched(report, self.PINS), report["counts"])
            for bad in (-1, True, 3.0, "3"):
                report = lvs_report(self.PINS)
                report["counts"][kind] = {side: bad for side in ("layout", "reference", "matched")}
                with self.subTest(kind=kind, bad=bad):
                    self.assertRegex(self.refused(report), rf"rows \['{kind}'\]")
        report = lvs_report(self.PINS)
        for kind in ("pins", "nets", "devices"):
            report["counts"][kind] = {side: None for side in ("layout", "reference", "matched")}
        self.assertRegex(self.refused(report), r"rows \['pins', 'nets', 'devices'\]")

    def test_a_correspondence_entry_needs_a_boolean_pin_flag_and_false_is_an_internal_net(self):
        for flag in ("gone", None, "false", 0, 1):
            for index in (0, -1):
                report = lvs_report(self.PINS)
                if flag == "gone":
                    del report["net_correspondence"][index]["pin"]
                else:
                    report["net_correspondence"][index]["pin"] = flag
                with self.subTest(flag=flag, index=index):
                    self.assertRegex(self.refused(report, label="bank"),
                                     r"^bank: net correspondence entry .* has no boolean pin flag")
        report = lvs_report(self.PINS)
        report["net_correspondence"].append("inb")
        self.assertRegex(self.refused(report), r"no boolean pin flag")
        report = lvs_report(self.PINS)
        self.assertIs(report["net_correspondence"][-1]["pin"], False)
        self.assertIs(klt.lvs_matched(report, self.PINS), report["counts"])

    def test_a_pin_entry_without_a_layout_or_reference_name_is_refused_naming_the_field(self):
        for field in ("layout", "reference"):
            for gone in (True, False):
                report = lvs_report(self.PINS)
                if gone:
                    del report["net_correspondence"][0][field]
                else:
                    report["net_correspondence"][0][field] = None
                with self.subTest(field=field, gone=gone):
                    self.assertRegex(self.refused(report, label="bank"),
                                     rf"^bank: pin correspondence entry .* has no {field} name")

    def test_last_label_pairs_a_pin_with_the_final_terminal_only(self):
        report = lvs_report(["F1_465", "F1_466"], layout=lambda pin: f"F1|{pin}")
        report["net_correspondence"][0]["layout"] = "F1|F1_465|F1_466"
        pins = ["F1_465", "F1_466"]
        self.assertIs(klt.lvs_matched(report, pins, multi_label=True), report["counts"])
        self.assertRegex(self.refused(report, pins, last_label=True),
                         r"differently \[\('f1\|f1_465\|f1_466', 'f1_465'\)\]")
        report["net_correspondence"][0]["layout"] = "F1|F1_465"
        self.assertIs(klt.lvs_matched(report, pins, last_label=True), report["counts"])

    def test_a_missing_extra_or_swapped_pin_is_refused_saying_which(self):
        missing = lvs_report(self.PINS)
        missing["net_correspondence"].pop(0)
        self.assertRegex(
            self.refused(missing), r"pairs 2 of 3 pins, missing \['en'\], extra \[\], differently \[\]"
        )
        extra = lvs_report(self.PINS)
        extra["net_correspondence"].insert(0, {"layout": "x", "reference": "X", "pin": True})
        self.assertRegex(self.refused(extra), r"pairs 4 of 3 pins, missing \[\], extra \['x'\]")
        self.assertRegex(
            self.refused(lvs_report(self.PINS, swap=True)),
            r"3 of 3 pins, missing \[\], extra \[\], differently \[\('out', 'en'\), \('en', 'out'\)\]",
        )

    def test_without_multi_label_a_multi_label_layout_pin_is_refused_and_with_it_the_pin_must_be_a_label(self):
        report = lvs_report(["F1_468"], layout=lambda pin: f"F1|{pin}")
        self.assertRegex(self.refused(report, ["F1_468"]), r"differently \[\('f1\|f1_468', 'f1_468'\)\]")
        self.assertIs(klt.lvs_matched(report, ["F1_468"], multi_label=True), report["counts"])
        self.assertRegex(
            self.refused(report, ["F2_468"], multi_label=True), r"missing \['f2_468'\], extra \['f1_468'\]"
        )

    def test_a_report_without_a_correspondence_list_or_not_an_object_is_refused_labeled(self):
        for value in ("gone", None, False, 1, "x", {}):
            report = lvs_report(self.PINS)
            if value == "gone":
                del report["net_correspondence"]
            else:
                report["net_correspondence"] = value
            with self.subTest(value=value):
                self.assertRegex(self.refused(report, label="bank"), r"^bank: LVS report has no net_correspondence list")
        for report in (None, [], "match", 1):
            with self.subTest(report=report):
                self.assertRegex(self.refused(report, label="bank"), r"^bank: LVS report is not a JSON object")

    def test_a_valid_zero_pin_report_is_kept(self):
        report = lvs_report([])
        self.assertEqual(len(report["net_correspondence"]), 1)
        self.assertIs(klt.lvs_matched(report, []), report["counts"])
        report["net_correspondence"] = []
        self.assertIs(klt.lvs_matched(report, []), report["counts"])

    def committed(self):
        """Every committed matching LVS report with the pins and bounds its verifier hands over."""
        interface = json.loads((ROOT / "design/array-banks/interface.json").read_text())
        for family, bank in interface["banks"].items():
            bounds = {"nets": len(bank["pins"]), "devices": len(bank["cells"])}
            yield "array-banks", f"design/array-banks/array_{family}.lvs.json", bank["pins"], bounds
            if family == "nnative":
                thick_cells = [cell for cell in bank["cells"].values() if cell["model"] == "nfet_06v0_nvt"]
                thick_pins = ["VSS", *(f"c{cell['code']:03d}_{t}" for cell in thick_cells for t in "DGS")]
                yield ("array-banks", "design/array-banks/array_nnative.lvs-runset.json", thick_pins,
                       {"nets": len(thick_pins), "devices": len(thick_cells)})
                yield ("array-banks", "design/array-banks/array_nnative.lvs-runset-patched.json", bank["pins"], bounds)
        yield "diodes", "design/diodes/lvs.report.json", self.DIODES, {"nets": 7, "devices": 20}
        cells = json.loads((ROOT / "design/isolated-fets/verification.json").read_text())["cells"]
        yield ("isolated-fets", "design/isolated-fets/reports/lvs-bank.json",
               [f"c{code}_{t}" for code in sorted(cells) for t in "dgsb"],
               {"nets": 4 * len(cells), "devices": len(cells)})
        yield ("ro-crossing", "design/ro-crossing/lvs.report.json",
               ["in", "out", "vdd33", "vprog", "vss"], {"nets": 7, "devices": 6})
        text = (ROOT / "design/meanders/meander_via_bank.spice").read_text()
        # The native runset does not match resmet_m5 or vdaisy_v4, and the bank only on the curated
        # deck: the matching reports are the other cells' and each curated one.
        for name in re.findall(r"^\.subckt (\S+) ", text, re.M):
            pins = re.search(rf"^\.subckt\s+{name}\s+([^\n]*)", text, re.M)[1].split()
            for suffix in ("", "-curated"):
                path = ROOT / "design/meanders" / f"lvs-{name}{suffix}.json"
                if path.exists() and json.loads(path.read_text())["status"] == "match":
                    yield "meanders", str(path.relative_to(ROOT)), pins, {"last_label": True}

    def test_every_committed_matching_report_passes_its_verifiers_check(self):
        seen = [site for site, *_ in self.committed()]
        self.assertEqual(len(seen), 19, seen)
        for site, path, pins, bounds in self.committed():
            with self.subTest(path=path):
                report = json.loads((ROOT / path).read_text())
                self.assertEqual(report["status"], "match")
                self.assertIs(klt.lvs_matched(report, pins, **bounds), report["counts"])

    def test_the_three_verifiers_that_compared_counts_alone_now_refuse_a_swapped_terminal(self):
        for site, path, pins, bounds in self.committed():
            if site not in self.GAINED:
                continue
            report = json.loads((ROOT / path).read_text())
            flagged = [entry for entry in report["net_correspondence"] if entry["pin"]]
            self.assertEqual(len(flagged), len(pins), path)
            flagged[0]["layout"], flagged[1]["layout"] = flagged[1]["layout"], flagged[0]["layout"]
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "differently"):
                klt.lvs_matched(report, pins, **bounds)


class LvsMatchedCallSites(unittest.TestCase):
    """The verifiers hand the report `run` gave them to `klt.lvs_matched` with the bounds they
    hand-rolled (issue #228). Each site of `SITES` is driven past a stubbed `run`, or `lvs` where the
    site reads its report through the verifier's own wrapper: a clean match is returned, the check is
    handed the site's pins, rows and name, and a swapped terminal or a count off a bound is refused.
    `GAINED` are the three sites that compared counts alone, where the swapped terminal passed. The
    switch-bank generator calls the check from `main()` past a build and both decks, so its one call
    is read from the source. `design/ro-isolation/physical.py` keeps its copy for the reason
    `SubcktCallSites` gives."""

    SITES = {
        "array-banks": ("design/array-banks/verify.py", ("design/array-banks",), "array_banks"),
        "bank": ("design/bank/verify.py", (), "bank"),
        "diodes": ("design/diodes/verify.py", ("design/diodes",), "diodes"),
        "isolated-fets": ("design/isolated-fets/verify.py", ("design/isolated-fets",), "isolated_fets"),
        "meanders": ("design/meanders/verify.py", ("design/meanders",), "meanders"),
        "moscap": ("design/moscap/verify.py", (), "moscap"),
        "resistors": ("design/resistors/verify.py", ("design/resistors",), "resistors"),
        "rings": ("design/rings/verify.py", ("design/rings",), "rings"),
        "ro-crossing": ("design/ro-crossing/verify.py", (), "ro_crossing"),
    }
    GAINED = {"array-banks", "isolated-fets", "ro-crossing"}
    ROWS = {"array-banks": {"nets": 2, "devices": 2}, "diodes": {"nets": 2, "devices": 5},
            "isolated-fets": {"nets": 8, "devices": 2}, "moscap": {"nets": 2},
            "resistors": {"nets": 33, "devices": 16}, "rings": {"nets": 149, "devices": 292},
            "ro-crossing": {"nets": 7, "devices": 6}}
    EXTRA = {"meanders": {"last_label": True}}
    SWITCH_BANKS = "layout/selection/switch_banks.py"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.scratch = Path(tmp.name)

    LABELS = {"array-banks": "array_x", "bank": "x.gds", "diodes": "area_diode_445", "meanders": "t",
              "moscap": "t", "resistors": "x.gds", "rings": "ro_7t", "ro-crossing": "x.gds"}

    def pins(self, site, m):
        """The pins the site declares, as klt's report pairs them with the reference's spelling."""
        if site == "diodes":
            return ["B", "a"]
        if site == "isolated-fets":
            return [f"c{code}_{t}" for code in (401, 402) for t in "dgsb"]
        if site == "resistors":
            return m.FORCED + ["vss"]
        if site == "rings":
            return list(m.PUBLIC)
        if site == "ro-crossing":
            return list(m.PINS)
        return ["a", "B"]

    def bounds(self, site, m):
        """The keyword arguments the site hands the check: its rows, its flags and the name it reports under."""
        label = m.TOP if site == "isolated-fets" else self.LABELS[site]
        return self.ROWS.get(site, {}) | self.EXTRA.get(site, {}) | {"label": label}

    def array_banks(self, m, report):
        reference = self.scratch / "ref.spice"
        reference.write_text(".SUBCKT ARRAY_X a B\n.ENDS\n")
        with mock.patch.object(m, "run", return_value=report):
            return m.lvs("array_x", Path("x.gds"), reference, nets=2, devices=2)

    @unittest.skipIf(db is None, "the verifiers import klayout.db")
    def test_array_banks_demand_the_interface_pin_names_not_just_their_count(self):
        with loaded(*self.SITES["array-banks"][:2]) as m:
            report = lvs_report(["a", "B"], rows={"nets": 2, "devices": 2})
            reference = self.scratch / "ref.spice"
            reference.write_text(".SUBCKT ARRAY_X a B\n.ENDS\n")
            with mock.patch.object(m, "run", return_value=report):
                self.assertIs(m.lvs("array_x", Path("x.gds"), reference, nets=2, devices=2,
                                    expected=["a", "B"]), report)
                with self.assertRaisesRegex(ValueError, "array_x: .*missing \\['wrong_d'\\]"):
                    m.lvs("array_x", Path("x.gds"), reference, nets=2, devices=2,
                          expected=["a", "wrong_D"])

    @unittest.skipIf(db is None, "the verifiers import klayout.db")
    def test_array_banks_honor_an_explicitly_empty_expected_interface(self):
        with loaded(*self.SITES["array-banks"][:2]) as m:
            report = lvs_report(["a", "B"], rows={"nets": 2, "devices": 2})
            reference = self.scratch / "ref.spice"
            reference.write_text(".SUBCKT ARRAY_X a B\n.ENDS\n")
            with mock.patch.object(m, "run", return_value=report):
                self.assertIs(m.lvs("array_x", Path("x.gds"), reference, nets=2, devices=2), report)
                with self.assertRaisesRegex(ValueError, "array_x: incomplete LVS"):
                    m.lvs("array_x", Path("x.gds"), reference, nets=2, devices=2, expected=[])

    def bank(self, m, report):
        reference = self.scratch / "ref.spice"
        reference.write_text(f".subckt {m.TOP} a B\n.ends\n")
        with mock.patch.object(m, "run", return_value=report):
            return m.lvs(Path("x.gds"), reference)

    def diodes(self, m, report):
        """`check_cell` past its LVS goes on to extract, so `Captured` there is the clean outcome."""
        summary = {"pins": {"a": (34, 0, 0), "B": (36, 0, 0)}}
        with (mock.patch.object(m, "lvs", return_value=(report, {})),
              mock.patch.object(m, "extract", side_effect=Captured)):
            m.check_cell(445, summary, self.scratch / "categories.txt", self.scratch)

    def isolated_fets(self, m, report):
        with mock.patch.object(m, "run", return_value=report):
            return m.lvs(self.scratch, [401, 402])

    def meanders(self, m, report):
        m.require_match(report, ["a", "B"], "t")

    def moscap(self, m, report):
        bodies = {"nfet": {"sub"}}
        report["environment"] = {"engine_version": "0.30.14"}  # read for the result, past the check
        with mock.patch.object(m, "lvs", return_value=(report, report["counts"], bodies, set())):
            return m.matched(Path("x.gds"), "t", Path("x.spice"), ["a", "B"], bodies, self.scratch)

    def resistors(self, m, report):
        report["device_parameter_coverage"] = [{"class": c, "compared": ["L", "W"]}
                                               for c in ("ppolyf_u", "ppolyf_u_1k")]
        with mock.patch.object(m, "run", return_value=report):
            return m.lvs(Path("x.gds"), Path("x.spice"))

    def rings(self, m, report):
        with mock.patch.object(m, "run", return_value=report):
            return m.lvs("7t", Path("x.gds"))

    def ro_crossing(self, m, report):
        with mock.patch.object(m, "run", return_value=report):
            return m.compare(Path("x.gds"), "match")

    def outcome(self, site, m, report):
        """What the site made of `report`: what it returned, or `Captured` where it went on to read
        streams, with the call it made in `self.check`."""
        with mock.patch.object(m, "lvs_matched", wraps=klt.lvs_matched) as self.check:
            try:
                return getattr(self, self.SITES[site][2])(m, report)
            except Captured:
                return Captured

    @unittest.skipIf(db is None, "the verifiers import klayout.db")
    def test_each_site_hands_the_check_its_pins_bounds_and_name_and_refuses_a_broken_match(self):
        for site, (path, on_path, _) in sorted(self.SITES.items()):
            with self.subTest(site=site), loaded(path, on_path) as module:
                self.assertIs(module.lvs_matched, klt.lvs_matched)
                pins, rows = self.pins(site, module), self.ROWS.get(site, {})
                clean = lvs_report(pins, rows=rows)
                result = self.outcome(site, module, clean)
                self.assertIs(result["counts"] if site == "moscap" else result, {
                    "array-banks": clean, "bank": clean["counts"], "diodes": Captured,
                    "isolated-fets": clean, "meanders": None, "moscap": clean["counts"],
                    "resistors": clean["counts"], "rings": clean["counts"], "ro-crossing": clean,
                }[site])
                self.assertEqual(self.check.call_args.args, (clean, pins))
                self.assertEqual(self.check.call_args.kwargs, self.bounds(site, module))
                off = {"pins": len(pins)} | rows
                broken = [("swapped terminals", lvs_report(pins, rows=rows, swap=True))] + [
                    (f"{kind} off its bound", lvs_report(pins, rows=rows | {kind: off[kind] + 1}))
                    for kind in off
                ]
                if site in self.GAINED:
                    # All the site once demanded of this report: the status and equal counts, which a
                    # swapped terminal leaves intact.
                    swapped = broken[0][1]
                    self.assertEqual((swapped["status"], {len(set(row.values())) for row in swapped["counts"].values()}),
                                     ("match", {1}))
                for name, report in broken:
                    with self.subTest(site=site, broken=name), self.assertRaisesRegex(
                        ValueError, re.escape(self.bounds(site, module)["label"])
                    ):
                        getattr(self, self.SITES[site][2])(module, report)

    def test_the_switch_bank_generator_hands_its_bank_report_to_the_shared_check(self):
        source = (ROOT / self.SWITCH_BANKS).read_text()
        calls = [node for node in ast.walk(ast.parse(source))
                 if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "lvs_matched"]
        self.assertEqual([[k.arg for k in call.keywords] for call in calls],
                         [["devices", "multi_label", "label"]])
        self.assertNotIn("def matched(", source)

    def test_the_pin_correspondence_is_read_here_and_by_the_pinned_script_only(self):
        """No other module validates a correspondence of its own: `design/ro-isolation/physical.py`
        keeps its copy for the reason `SubcktCallSites` gives, the meanders deck control asserts that
        its isolated resistor has no pin at all rather than pairing any, and `layout/mim/verify.py`
        keeps a copy the consolidation did not list."""
        tracked = subprocess.check_output(["git", "ls-files", "*.py"], cwd=ROOT, text=True).split()
        readers = [path for path in tracked if not path.startswith("verification/")
                   and '"net_correspondence"' in (ROOT / path).read_text()]
        self.assertEqual(sorted(readers), sorted([
            "layout/klt.py", SubcktCallSites.PINNED, "design/meanders/verify.py", "layout/mim/verify.py",
        ]))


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
    bound to its own directory, as the copies were. The routing verifier hands both its native
    DRC calls the shared option list (issue #361), so it cannot run another deck than the rest
    of the selection checks. Neither spells a rule-category listing, a category manifest vouch
    or an extraction deck option either (issue #388): the switch-bank generator lists, vouches
    and extracts through `klt`, as the routing verifier extracts, each in its own directory."""

    SPELLINGS = ('"--deck-var"', '"--list-rule-categories"', '"--expect-rule-categories-file"', '"--deck-option"')

    def test_no_selection_module_keeps_a_private_klt_invocation(self):
        for path in sorted((ROOT / "layout" / "selection").glob("*.py")):
            copies = [line for line in path.read_text().splitlines()
                      if re.match(r"KLT\s*=", line) or "subprocess.run([KLT" in line
                      or any(spelling in line for spelling in self.SPELLINGS)]
            self.assertEqual(copies, [], path.name)

    @unittest.skipIf(db is None, "the pinned klayout binding is not installed")
    def test_the_switch_bank_generator_calls_the_shared_helpers_from_its_own_directory(self):
        """`main()` and `controls()` reach their klt calls past a build and both decks, so the calls
        are read from the source (issue #388): the module keeps none of the wrappers it hand-rolled,
        every extract and both DRC decks go through `klt` in the generator's own directory, the
        curated deck accepts klt's exit 3 as its wrapper did, and the rule categories are listed
        once, through `klt.rule_categories`."""
        from layout.selection import switch_banks

        self.assertIs(switch_banks.klt, klt)
        for name in ("native_drc", "curated_drc", "extract", "NATIVE", "native_options"):
            self.assertFalse(hasattr(switch_banks, name), name)
        source = ast.parse((ROOT / "layout/selection/switch_banks.py").read_text())
        calls = [
            (node.func.attr, tuple(k.arg for k in node.keywords), node.keywords)
            for node in ast.walk(source)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "klt"
            and node.func.attr in ("extract", "native_drc", "curated_drc", "rule_categories")
        ]
        calls.sort(key=lambda call: call[:2])
        self.assertEqual([(name, spelled) for name, spelled, _ in calls], [
            ("curated_drc", ("codes", "cwd")), ("extract", ("pdk", "pins", "cwd")),
            ("extract", ("pdk", "pins", "cwd")), ("native_drc", ("cwd",)), ("rule_categories", ()),
        ])
        for name, _, keywords in calls:
            for keyword in keywords:
                if keyword.arg == "cwd":
                    self.assertEqual(keyword.value.id, "HERE", name)
                elif keyword.arg == "codes":
                    self.assertEqual(ast.literal_eval(keyword.value), (0, 3), name)

    @unittest.skipIf(db is None, "the pinned klayout binding is not installed")
    def test_the_routing_verifier_extracts_through_the_shared_call(self):
        """`extract_top` and `extract_banks` hand `klt.extract` the call each spelled before (issue
        #388): the same deck, top, PDK root, top metal, pins and netlist, in `layout/selection` as
        `banks_module.run` bound it, and only the routed top view carries the parasitic network."""
        from layout.selection import route_verify, switch_banks

        self.assertIs(getattr(route_verify, "klt", None), klt)
        calls = []

        def run(args, *, codes=(0,), cwd=None, env=None):
            calls.append((list(args), codes, cwd))
            return {"status": "extracted", "ignored_layers": [], "dead_metal": [], "nets": [], "devices": []}

        gds, scratch, pdk_root = Path("/scratch/routing.gds"), Path("/scratch"), Path("/pdk/gf180mcuD")
        deck = ["extract", str(gds), "--deck", "gf180mcu", "--top", "selection_top", "--pdk", "gf180mcuD",
                "--pdk-root", "/pdk", "--deck-option", "metal_top=11K"]
        with mock.patch.object(klt, "run", run):
            route_verify.extract_top(gds, pdk_root, scratch)
            route_verify.extract_top(gds, pdk_root, scratch, parasitics=True)
            route_verify.extract_banks(gds, {5: {"pins": [("F1", 0, 0), ("vdd", 1, 1), ("vdd", 2, 2)]}},
                                        scratch, pdk_root, [5])
        self.assertEqual(calls, [
            (deck + ["-o", "/scratch/selection_top.spice"], (0,), switch_banks.HERE),
            (deck + ["--parasitics", "-o", "/scratch/selection_top.spice"], (0,), switch_banks.HERE),
            (["extract", str(gds), "--deck", "gf180mcu", "--top", "sw_bank_05", "--pdk", "gf180mcuD",
              "--pdk-root", "/pdk", "--deck-option", "metal_top=11K", "--pins", "F1,vdd",
              "-o", "/scratch/sw_bank_05.spice"], (0,), switch_banks.HERE),
        ])

    @unittest.skipIf(db is None, "the pinned klayout binding is not installed")
    def test_the_routing_verifier_hands_both_native_drc_calls_the_shared_deck_options(self):
        """The foundry run and the Metal2 negative control of `route_verify.native_drc` pass
        `klt.native_options(pdk_root)` between the deck, the top and the timeout: the vector the
        two inline lists spelled, so the `--pdk-root` it carries cannot drift from the deck
        options either."""
        from layout.selection import route_verify

        deck = {"coverage": {"rule_categories": []}, "provenance": {"deck": {"content_hash": "h"}}}
        foundry, control = dict(deck, rule_counts={}), dict(deck, rule_counts={"M2.1": 1})
        pdk_root = Path("/pdk/gf180mcuD")
        with tempfile.TemporaryDirectory() as scratch:
            scratch = Path(scratch)
            gds = scratch / "x.gds"
            layout = db.Layout()
            layout.create_cell("x")
            layout.write(str(gds))
            with mock.patch.object(route_verify, "run", side_effect=[foundry, control]) as run:
                route_verify.native_drc(gds, "x", pdk_root, scratch)
        self.assertEqual(run.call_args_list, [
            mock.call(["drc", str(stream), "--deck", "gf180mcu", "--top", "x", *klt.native_options(pdk_root),
                       "--timeout-s", "480"], codes=(0, 3))
            for stream in (gds, scratch / "spacing_fault.gds")])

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


class FlowCallers(unittest.TestCase):
    """The four flow/ record scripts replay through this module too (issue #359): none keeps its
    own `subprocess` call, each hands `run` the command line it assembled beside the executable
    the `KLT` environment names (the override `layout/jobs/reroute.sh` relies on, so it is passed
    on, never dropped) and the directory it ran in, and the report klt printed for a committed
    record comes back as that record's bytes. `BEFORE` is each argv as the script spelled it
    before the change, `$MACRO` the recorded macro directory and `$REQUEST` the test's copy of a
    timing request. `flow/reproduce.py` streams klt's stdout into route.json and keeps its call."""

    READOUT = ROOT / "flow" / "readout"
    SCRIPTS = ("check_lvs.py", "check_supply.py", "extract_readout.py", "time_readout.py")
    BEFORE = {
        "lvs": ["lvs", "$MACRO/lvs.json"],
        "erc": [
            "erc", "flow/readout/cryo_char_ctrl.gds", "flow/readout/erc.json", "--top",
            "cryo_char_ctrl", "--deck", "gf180mcu", "--findings-only", "--compact",
        ],
        "extract": [
            "extract", "flow/readout/cryo_char_ctrl.gds", "--pdk", "gf180mcuD", "--deck",
            "gf180mcu", "--top", "cryo_char_ctrl", "--deck-option", "metal_top=11K",
            "--parasitics", "--def-net-names", "--def-net-connections",
            "flow/readout/cryo_char_ctrl.def", "--def-pins", "flow/readout/cryo_char_ctrl.def",
            "--spef", "flow/readout/cryo_char_ctrl.spef", "--no-netlist",
        ],
        "timing": ["sta", "$REQUEST", "--pdk", "gf180mcuD"],
        "timing-stress": ["sta", "$REQUEST", "--pdk", "gf180mcuD"],
    }
    RECORDS = {
        "lvs": "lvs.report.json", "erc": "erc.report.json", "extract": "extraction.json",
        "timing": "timing.report.json", "timing-stress": "timing-stress.report.json",
    }
    # klt exited 4 for the supply check: the antenna half a findings-only run skips.
    EXITS = {"erc": 4}
    # Codes each script refuses although klt prints its report: none outside (0, 3) but the
    # supply check's 4.
    REFUSED = {"lvs": (2, 4), "erc": (2,), "extract": (2, 4), "timing": (2, 4), "timing-stress": (2, 4)}
    COPIED = ("cryo_char_ctrl.def", "cryo_char_ctrl.spef", "timing.json", "timing-stress.json")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.macro = self.tmp / "flow" / "readout"
        self.macro.mkdir(parents=True)
        for name in self.COPIED:
            shutil.copyfile(self.READOUT / name, self.macro / name)
        # What klt printed for each committed record: the record as published, less what the
        # script bound to it afterwards, or the full extraction report it slimmed.
        record = self.read("extraction.json")
        full = {
            name: record[name]
            for name in ("top", "status", "provenance", "device_count", "net_count", "pin_count")
        }
        full["parasitics"] = {
            "distributed_rc": record["distributed_rc"],
            "model_revision": record["rc_model_revision"],
        }
        self.printed = {
            "lvs": self.read("lvs.report.json"), "erc": self.read("erc.report.json"), "extract": full,
            "timing": self.read("timing.report.json"),
            "timing-stress": self.read("timing-stress.report.json"),
        }
        del self.printed["lvs"]["lvs_input_sha256"]
        for name in ("timing", "timing-stress"):
            del self.printed[name]["timing_input_sha256"]

    def read(self, name):
        return json.loads((self.READOUT / name).read_text())

    @contextlib.contextmanager
    def stub(self, name, exit=None, **changes):
        """The stub as the executable `KLT` names, printing what klt printed for `name`'s record
        with `changes` over it and exiting `exit`, the code klt exited unless given. The calls it
        then took, each its argv and working directory, are left in ``self.taken``."""
        path = self.tmp / "bin" / "klt"
        path.parent.mkdir(exist_ok=True)
        path.write_text(FAKE_KLT)
        path.chmod(0o755)
        answer = self.tmp / f"{name}.json"
        answer.write_text(json.dumps({**self.printed[name], **changes}))
        log = self.tmp / "taken.log"
        log.unlink(missing_ok=True)
        env = {
            "KLT": str(path), "STUB_KLT_LOG": str(log), "STUB_KLT_REPORT": str(answer),
            "STUB_KLT_EXIT": str(self.EXITS.get(name, 0) if exit is None else exit),
        }
        with mock.patch.dict(os.environ, env):
            yield

    def taken(self):
        """The calls the stub has taken: each its argv and working directory."""
        log = self.tmp / "taken.log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def record(self, name, missing_tie=None):
        """What the script records for `name`'s run, bound to its inputs as its ``main`` binds it."""
        if name == "lvs":
            from flow import check_lvs

            self.assertIs(check_lvs.klt, klt)
            report = check_lvs.compare(check_lvs.REQUEST)
            report["lvs_input_sha256"] = check_lvs.inputs()
            check_lvs.verify(report)
            return report
        if name == "erc":
            from flow import check_supply

            self.assertIs(check_supply.klt, klt)
            return check_supply.run(
                self.READOUT / "cryo_char_ctrl.gds", self.READOUT / "erc.json", missing_tie
            )
        if name == "extract":
            from flow import extract_readout

            self.assertIs(extract_readout.klt, klt)
            # The script writes its record beside the SPEF and DEF it binds, so a copy of
            # the macro directory stands in for the committed one.
            with mock.patch.object(extract_readout, "MACRO", self.macro), mock.patch.object(
                extract_readout, "ROOT", self.tmp
            ):
                extract_readout.record()
            return json.loads((self.macro / "extraction.json").read_text())
        from flow import time_readout

        self.assertIs(time_readout.klt, klt)
        request = self.macro / f"{name}.json"
        time_readout.record(request)
        return json.loads(request.with_suffix(".report.json").read_text())

    def spelled(self, name):
        """``BEFORE[name]`` with its placeholders replaced by this run's directories."""
        places = {"$MACRO": str(self.READOUT), "$REQUEST": str(self.macro / f"{name}.json")}
        spelled = []
        for arg in self.BEFORE[name]:
            for place, directory in places.items():
                arg = arg.replace(place, directory)
            spelled.append(arg)
        return spelled

    def directory(self, name):
        """Where the script runs klt: the repository root for the supply check, which records
        its inputs relative to it, the macro's root for the extraction, else this process's
        working directory, inherited."""
        return str(ROOT) if name == "erc" else str(self.tmp) if name == "extract" else os.getcwd()

    def test_no_flow_record_script_keeps_a_private_klt_invocation(self):
        for name in self.SCRIPTS:
            copies = [
                line for line in (ROOT / "flow" / name).read_text().splitlines()
                if "subprocess.run(" in line or "capture_output" in line
            ]
            self.assertEqual(copies, [], name)

    @unittest.skipIf(db is None, "check_lvs.py and check_supply.py import klayout.db")
    def test_the_lvs_and_supply_checks_hand_run_the_command_lines_they_assembled(self):
        self.assert_command_lines("lvs", "erc")

    def test_extraction_and_timing_hand_run_the_command_lines_they_assembled(self):
        self.assert_command_lines("extract", "timing", "timing-stress")

    def assert_command_lines(self, *names):
        """One call a run, through the executable ``KLT`` names (the stub ran at all): the argv
        each script hand-assembled, ``--format json`` appended, in the directory it ran klt in."""
        for name in names:
            with self.subTest(name), self.stub(name):
                self.record(name)
                self.assertEqual(
                    self.taken(),
                    [{"argv": [*self.spelled(name), "--format", "json"], "cwd": self.directory(name)}],
                )

    @unittest.skipIf(db is None, "check_lvs.py and check_supply.py import klayout.db")
    def test_the_lvs_and_supply_records_come_back_as_their_committed_bytes(self):
        self.assert_committed_bytes("lvs", "erc")

    def test_the_extraction_and_timing_records_come_back_as_their_committed_bytes(self):
        self.assert_committed_bytes("extract", "timing", "timing-stress")

    def assert_committed_bytes(self, *names):
        """The stub prints what klt printed for a committed record, and the script's record path
        through ``run`` publishes the same bytes: no report key is added, moved or lost."""
        for name in names:
            with self.subTest(name), self.stub(name):
                recorded = self.record(name)
                self.assertEqual(
                    json.dumps(recorded, indent=2, allow_nan=False) + "\n",
                    (self.READOUT / self.RECORDS[name]).read_text(),
                )

    @unittest.skipIf(db is None, "check_lvs.py and check_supply.py import klayout.db")
    def test_the_lvs_and_supply_checks_refuse_the_exit_codes_they_always_did(self):
        self.assert_refused("lvs", "erc")

    def test_extraction_and_timing_refuse_the_exit_codes_they_always_did(self):
        self.assert_refused("extract", "timing", "timing-stress")

    def assert_refused(self, *names):
        """An exit code outside the ones a script accepts raises before its report is read,
        however complete the report klt printed is."""
        for name in names:
            for code in self.REFUSED[name]:
                with self.subTest(name, code=code), self.stub(name, exit=code), self.assertRaises(RuntimeError):
                    self.record(name)

    @unittest.skipIf(db is None, "check_supply.py imports klayout.db")
    def test_the_supply_check_reads_the_exit_code_beside_its_report(self):
        """Exit 4 is accepted as the skipped antenna half alone: the same exit under another
        status is refused, and a finding's exit 3 carries the open-contact control."""
        with self.stub("erc", status="clean"), self.assertRaisesRegex(
            ValueError, "Unexpected ERC process status"
        ):
            self.record("erc")
        finding = {"rule": "erc.missing_tie", "layer": "psub_vss", "net": "VSS"}
        with self.stub(
            "erc", exit=3, status="violations", erc_status="violations", erc_findings=[finding]
        ):
            self.assertEqual(self.record("erc", ("psub_vss", "VSS"))["erc_status"], "violations")


class SubcktCallSites(unittest.TestCase):
    """Nine curated LVS requests (issue #199) are built by `klt.lvs_request`: no other module but
    the one the source scan names spells one, and each call site still sends the request it
    hand-copied. `BEFORE` is that request as `run` serialised it before the builder, the test's
    directory spelled `@` and the repository `$ROOT`. The four sites in `REORDERED` wrote their
    `layout` keys in another order, which klt does not read: there the JSON object is the same and
    only the bytes moved. `design/ro-isolation/physical.py` keeps the tenth copy: its digest is an
    input of the recorded ring-isolation measurement (`measurements.manifest.json` beside it), so
    it changes only together with a superseding measurement record."""

    SITES = {
        "array-banks": ("design/array-banks/verify.py", ("design/array-banks",), "array_banks"),
        "bank": ("design/bank/verify.py", (), "bank"),
        "diodes": ("design/diodes/verify.py", ("design/diodes",), "diodes"),
        "meanders": ("design/meanders/verify.py", ("design/meanders",), "meanders"),
        "resistors": ("design/resistors/verify.py", ("design/resistors",), "resistors"),
        "rings": ("design/rings/verify.py", ("design/rings",), "rings"),
        "return-trial": ("design/ro-isolation/return-trial/bank/check.py", (), "return_trial"),
        "mim": ("layout/mim/verify.py", ("layout/mim",), "mim"),
        "switch-banks": ("layout/selection/switch_banks.py", (), "switch_banks"),
    }
    REORDERED = {"bank", "meanders", "mim", "return-trial"}
    PINNED = "design/ro-isolation/physical.py"
    NETLIST = ".subckt t a b\nR1 a b rm2 l=1u w=1u\n.ends\n"
    BEFORE = {
        "array-banks": '{"layout": {"file": "x.gds", "deck": "gf180mcu", "top": "array_x", "deck_options": '
                       '{"metal_top": "11K"}, "declared_pins": ["a", "b", "c"]}, "reference": {"netlist": '
                       '"@/ref.spice", "top": "array_x", "form": "subckt-call", "deck": "gf180mcu"}, "options": '
                       '{"flatten_layout": true, "flatten_reference": true, "combine_devices": false, '
                       '"anchor_top_level_pins": true, "compare_parameters": {"nfet": ["L", "W"], "pfet": ["L", '
                       '"W"]}}, "portable_paths": true}',
        "bank": '{"layout": {"file": "x.gds", "deck": "gf180mcu", "top": "ro_bank", "declared_pins": ["en", "rawout", '
                '"vro", "vss"], "deck_options": {"metal_top": "11K"}}, "reference": {"netlist": "@/ref.spice", "top": '
                '"ro_bank", "form": "subckt-call", "deck": "gf180mcu", "device_map": {"nfet_05v0": "nfet", '
                '"pfet_05v0": "pfet"}}, "options": {"flatten_layout": true, "flatten_reference": true, '
                '"combine_devices": false, "anchor_top_level_pins": true, "compare_parameters": {"nfet": ["L", "W"], '
                '"pfet": ["L", "W"]}}, "portable_paths": true}',
        "diodes": '{"layout": {"file": "x.gds", "deck": "gf180mcu", "top": "t", "deck_options": {"metal_top": "11K"}, '
                  '"declared_pins": ["F1_445", "A1"], "rename_declared_pins": true}, "reference": {"netlist": '
                  '"x.spice", "top": "t", "form": "subckt-call", "deck": "gf180mcu"}, "options": {"flatten_layout": '
                  'true, "flatten_reference": true, "combine_devices": false, "anchor_top_level_pins": true, '
                  '"compare_parameters": {"diode_nd2ps_06v0": ["A", "P"]}}, "portable_paths": true}',
        "meanders": '{"layout": {"file": "x.gds", "top": "t", "deck": "gf180mcu", "deck_options": {"metal_top": '
                    '"11K"}, "declared_pins": ["a", "b"]}, "reference": {"netlist": "@/ref.spice", "top": "t", "form": '
                    '"subckt-call", "deck": "gf180mcu"}, "options": {"flatten_layout": true, "flatten_reference": '
                    'true, "anchor_top_level_pins": true, "compare_parameters": {"rm2": ["L", "W"]}}}',
        "mim": '{"layout": {"file": "$ROOT/layout/mim/mim_452.gds", "deck": "gf180mcu", "top": "mim_452", '
               '"declared_pins": ["top", "bot"], "deck_options": {"metal_top": "11K"}}, "reference": {"netlist": '
               '"@/mim_452.spice", "top": "mim_452", "form": "subckt-call", "deck": "gf180mcu"}, "options": '
               '{"flatten_layout": true, "flatten_reference": true, "combine_devices": false, "anchor_top_level_pins": '
               'true, "compare_parameters": {"cap_mim_2f0_m4m5_noshield": ["A", "P"]}}}',
        "resistors": '{"layout": {"file": "x.gds", "deck": "gf180mcu", "top": "pres_bank", "declared_pins": '
                     '["d456_0_F1", "d456_0_F2", "d457_0_F1", "d457_0_F2", "d458_0_F1", "d458_0_F2", "d459_0_F1", '
                     '"d459_0_F2", "d460_0_F1", "d460_0_F2", "d461_0_F1", "d461_0_F2", "d462_0_F1", "d462_0_F2", '
                     '"d463_0_F1", "d463_0_F2", "d456_1_F1", "d456_1_F2", "d457_1_F1", "d457_1_F2", "d458_1_F1", '
                     '"d458_1_F2", "d459_1_F1", "d459_1_F2", "d460_1_F1", "d460_1_F2", "d461_1_F1", "d461_1_F2", '
                     '"d462_1_F1", "d462_1_F2", "d463_1_F1", "d463_1_F2", "vss"], "rename_declared_pins": true}, '
                     '"reference": {"netlist": "x.spice", "top": "pres_bank", "form": "subckt-call", "deck": '
                     '"gf180mcu"}, "options": {"flatten_layout": true, "flatten_reference": true, "combine_devices": '
                     'false, "anchor_top_level_pins": true, "compare_parameters": {"ppolyf_u": ["L", "W"], '
                     '"ppolyf_u_1k": ["L", "W"]}}, "portable_paths": true}',
        "return-trial": '{"layout": {"file": "@/ro_bank.gds", "top": "ro_bank", "deck": "gf180mcu", "deck_options": '
                        '{"metal_top": "11K"}, "declared_pins": ["en_482", "ro_clk_482", "en_483", "ro_clk_483", '
                        '"en_484", "ro_clk_484", "en_487", "ro_clk_487", "read", "read_b", "vss", "vro", "vprog", '
                        '"en_994", "ro_clk_994", "en_995", "ro_clk_995", "en_996", "ro_clk_996", "en_999", '
                        '"ro_clk_999", "vsub"]}, "reference": {"netlist": "@/reference.spice", "top": "ro_bank", '
                        '"form": "subckt-call", "deck": "gf180mcu", "device_map": {"nfet_05v0": "nfet", "pfet_05v0": '
                        '"pfet"}}, "options": {"flatten_layout": true, "flatten_reference": true, "combine_devices": '
                        'false, "anchor_top_level_pins": true, "compare_parameters": {"nfet": ["L", "W"], "pfet": '
                        '["L", "W"]}}}',
        "rings": '{"layout": {"file": "x.gds", "deck": "gf180mcu", "top": "ro_7t", "deck_options": {"metal_top": '
                 '"11K"}, "declared_pins": ["en", "out", "vro", "vss"]}, "reference": {"netlist": '
                 '"$ROOT/design/rings/ro_7t.spice", "top": "ro_7t", "form": "subckt-call", "deck": "gf180mcu", '
                 '"device_map": {"nfet_05v0": "nfet", "pfet_05v0": "pfet"}}, "options": {"flatten_layout": true, '
                 '"flatten_reference": true, "combine_devices": false, "anchor_top_level_pins": true, '
                 '"compare_parameters": {"nfet": ["L", "W"], "pfet": ["L", "W"]}}, "portable_paths": true}',
        "switch-banks": '{"layout": {"file": "x.gds", "deck": "gf180mcu", "top": "t", "deck_options": {"metal_top": '
                        '"11K"}, "declared_pins": ["a"]}, "reference": {"netlist": "x.spice", "top": "t", "form": '
                        '"subckt-call", "deck": "gf180mcu"}, "options": {"flatten_layout": true, "flatten_reference": '
                        'true, "combine_devices": false, "anchor_top_level_pins": true, "compare_parameters": {"nfet": '
                        '["L", "W"], "pfet": ["L", "W"]}}, "portable_paths": true}',
    }

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def reference(self, text):
        path = self.tmp / "ref.spice"
        path.write_text(text)
        return path

    def spelled(self, request):
        return request.replace(str(ROOT), "$ROOT").replace(str(self.tmp), "@")

    def sent(self, module, call):
        """The first request `call` hands the module's `run`, which raises before klt runs."""
        seen = []

        def run(args, *, request=None, **kwargs):
            seen.append(json.dumps(request))
            raise Captured

        with mock.patch.object(module, "run", run), self.assertRaises(Captured):
            call()
        return self.spelled(seen[0])

    def array_banks(self, m):
        return self.sent(m, lambda: m.lvs("array_x", Path("x.gds"), self.reference(".SUBCKT ARRAY_X a b c\n.ENDS\n")))

    def bank(self, m):
        return self.sent(m, lambda: m.lvs(Path("x.gds"), self.reference(f".subckt {m.TOP} en rawout vro vss\n.ends\n")))

    def diodes(self, m):
        return self.sent(m, lambda: m.lvs(Path("x.gds"), "t", Path("x.spice"), ["F1_445", "A1"], ["diode_nd2ps_06v0"]))

    def meanders(self, m):
        return self.sent(m, lambda: m.curated_lvs(Path("x.gds"), "t", self.reference(self.NETLIST), str(self.tmp / "lvs.json")))

    def resistors(self, m):
        return self.sent(m, lambda: m.lvs(Path("x.gds"), Path("x.spice")))

    def rings(self, m):
        return self.sent(m, lambda: m.lvs("7t", Path("x.gds")))

    def mim(self, m):
        return self.sent(m, lambda: m.verify(452, None, None, self.tmp))

    def switch_banks(self, m):
        return self.sent(m, lambda: m.lvs(Path("x.gds"), "t", ["a"], Path("x.spice")))

    def return_trial(self, m):
        """check.py reaches its request only past the substrate probes and the fill readback, so
        each is answered from the committed evidence and klt from the recorded LVS result."""
        expected = json.loads((m.HERE / "evidence.json").read_text())
        (self.tmp / "ro_bank.gds").write_bytes(gzip.decompress((m.HERE / "ro_bank.gds.gz").read_bytes()))
        clearance = expected["router_pin_clearance"]
        over = {"pins_with_dummy": [], "window_under_dummy_um2": {}, "density_percent": clearance["density_percent"]}
        seen = []

        def probe(path, expect, fault_output, *, check_domains=False):
            if expect == "isolated":
                return {**expected["substrate"], "well_domains": expected["well_domains"]}
            return expected["removed_wells"]

        def run(command, *args, input=None, **kwargs):
            seen.append(input)
            return subprocess.CompletedProcess(command, 0, json.dumps(expected["lvs"]), "")

        with (mock.patch.object(m, "probe", probe),
              mock.patch.object(m, "body_connections", lambda *args: expected["body_connections"]),
              mock.patch.object(m.landing, "over_pins", lambda *args, **kwargs: over),
              mock.patch.object(subprocess, "run", run),
              contextlib.redirect_stdout(io.StringIO())):
            m.verify("klt", self.tmp)
        return self.spelled(seen[0])

    def request_of(self, site):
        """The request the call site `site` hands `run`, spelled as `BEFORE`."""
        path, on_path, drive = self.SITES[site]
        if site == "switch-banks":
            module = importlib.import_module("layout.selection.switch_banks")
            self.assertIs(module.klt, klt)
            return getattr(self, drive)(module)
        with loaded(path, on_path) as module:
            self.assertIs(getattr(module, "lvs_request", None), klt.lvs_request)
            return getattr(self, drive)(module)

    def test_the_builder_and_the_measurement_pinned_script_are_the_only_spellers(self):
        tracked = subprocess.check_output(["git", "ls-files", "*.py"], cwd=ROOT, text=True).split()
        spellers = [path for path in tracked if path != THIS_FILE
                    and '"form": "subckt-call"' in (ROOT / path).read_text()]
        self.assertEqual(sorted(spellers), sorted([self.PINNED, "layout/klt.py"]))

    def test_every_call_of_the_builder_in_a_site_passes_its_required_arguments(self):
        """A call `main()` reaches but the drivers above do not (the resistors SAB-cut control once
        kept the retired two-argument spelling) is read from the source, not executed."""
        for site, (path, _, _) in sorted(self.SITES.items()):
            for node in ast.walk(ast.parse((ROOT / path).read_text())):
                if not (isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", None)) == "lvs_request"):
                    continue
                with self.subTest(site=site, line=node.lineno):
                    self.assertGreaterEqual(len(node.args), 4)
                    self.assertIn("compare", [k.arg for k in node.keywords])

    @unittest.skipIf(db is None, "the verifiers import klayout.db")
    def test_each_call_site_binds_the_builder_and_sends_the_request_it_hand_copied(self):
        self.assertEqual(sorted(self.BEFORE), sorted(self.SITES))
        for site in sorted(self.SITES):
            with self.subTest(site=site):
                sent, before = self.request_of(site), self.BEFORE[site]
                self.assertEqual(json.loads(sent), json.loads(before))
                if site in self.REORDERED:
                    self.assertEqual(json.dumps(json.loads(sent), sort_keys=True), json.dumps(json.loads(before), sort_keys=True))
                else:
                    self.assertEqual(sent, before)


class DrcCallSites(unittest.TestCase):
    """The `klt drc` calls of the eight design verifiers (issue #202) go through `klt.native_drc`,
    `klt.curated_drc` and `klt.rule_categories`: none lists the rule categories or assembles a call
    of its own, and each call is still the one it hand-assembled. `BEFORE` is every call as `run`
    took it from the code before the change, the test's scratch directory spelled `@` and the
    repository `$ROOT`; a driver answers what its function needs to reach its DRC calls.
    `design/ro-isolation/physical.py` keeps its copy for the reason `SubktCallSites` gives."""

    VERIFIERS = ("array-banks", "bank", "diodes", "isolated-fets", "meanders", "moscap",
                 "resistors", "rings")
    PRIVATE = (r'"--list-rule-categories"', r'"--expect-rule-categories-file"', r'"drc",')
    ISOLATED = ("design/isolated-fets/verify.py", ("design/isolated-fets",))
    SITES = {
        "array-banks": ("design/array-banks/verify.py", ("design/array-banks",), "array_banks"),
        "bank": ("design/bank/verify.py", (), "bank"),
        "diodes": ("design/diodes/verify.py", ("design/diodes",), "diodes"),
        "isolated-fets": (*ISOLATED, "isolated_fets"),
        "isolated-fets.control": (*ISOLATED, "isolated_fets_control"),
        "meanders": ("design/meanders/verify.py", ("design/meanders",), "meanders"),
        "moscap": ("design/moscap/verify.py", (), "moscap"),
        "moscap.control": ("design/moscap/verify.py", (), "moscap_control"),
        "resistors": ("design/resistors/verify.py", ("design/resistors",), "resistors"),
        "rings": ("design/rings/verify.py", ("design/rings",), "rings"),
        "rings.control": ("design/rings/verify.py", ("design/rings",), "rings_control"),
    }
    PDK = Path("/pdk/gf180mcuD")
    MODELS = ("nfet_03v3", "nfet_06v0", "pfet_03v3", "pfet_06v0")
    INHERENT = ("nplus.enclosing.comp.1", "nplus.space.pcomp.1", "pplus.enclosing.comp.1",
                "pplus.space.ncomp.1")
    BULK_TIE = ("nplus.enclosing.comp.1", "nplus.space.pcomp.far.1", "pplus.enclosing.comp.far.1",
                "pplus.space.ncomp.1")
    LIBRARY = {"nplus.enclosing.comp.1": 1, "pplus.space.ncomp.1": 1}
    BEFORE = {
        "array-banks": [
            (curated_call("x.gds", "t"), under("array-banks", (0, 3))),
            (native_call("x.gds", "t", decks="all,-density"), under("array-banks", (0, 3))),
        ],
        "bank": [
            (native_call("$ROOT/design/bank/ro_bank.gds", "ro_bank", pinned=True), under("bank")),
            (curated_call("$ROOT/design/bank/ro_bank.gds", "ro_bank"), under("bank", (3,))),
        ],
        "diodes": [
            (curated_call("x.gds", "t"), under("diodes", (0, 3))),
            (native_call("x.gds", "t"), under("diodes", (0, 3))),
        ],
        "isolated-fets": [
            (native_call("t.gds", "t", pinned=True), under("isolated-fets")),
            (curated_call("t.gds", "t"), under("isolated-fets", (3,))),
        ],
        "isolated-fets.control": [
            (curated_call(f"@/primitive_{model}.gds", f"primitive_{model}"),
             under("isolated-fets", (3,)))
            for model in MODELS
        ],
        "meanders": [
            (native_call("resmet_m2.gds", "resmet_m2", pinned=True,
                         output="@/drc-native-resmet_m2.json"), under("meanders")),
            (curated_call("resmet_m2.gds", "resmet_m2", "@/drc-curated-resmet_m2.json"),
             under("meanders")),
        ],
        "moscap": [
            (curated_call("x.gds", "t"), under("moscap", (0, 3))),
            (native_call("x.gds", "t", decks="all,-density", pinned=True), under("moscap", (0, 3))),
        ],
        "moscap.control": [(curated_call("x.gds", "p417"), under("moscap", (0, 3)))],
        "resistors": [
            (native_call("x.gds", "pres_bank"), under("resistors")),
            (curated_call("x.gds", "pres_bank"), under("resistors")),
        ],
        "rings": [
            (curated_call("$ROOT/design/rings/ro_12t.gds", "ro_12t"), under("rings", (3,))),
            (native_call("$ROOT/design/rings/ro_12t.gds", "ro_12t", pinned=True), under("rings")),
        ],
        "rings.control": [
            (curated_call("lib.gds", "gf180mcu_osu_sc_gp12t3v3__" + cell), under("rings", (3,)))
            for cell in ("inv_1", "nand2_1", "buf_1")
        ],
    }
    NATIVE_REPORT = {
        "status": "clean", "violation_count": 0, "violations": [], "rule_counts": {},
        "coverage": {"rules_checked": [f"RULE.{i}" for i in range(763)]},
        "provenance": {
            "deck": {"name": "gf180mcu.drc", "content_hash": "sha256:h"}, "klt_version": "0.9.2",
            "klayout_version": "0.30.14", "pdk": {"version": "open_pdks"},
        },
    }
    CURATED_REPORT = {
        "status": "clean", "violation_count": 0, "rule_counts": {},
        "coverage": {"rules_checked": []},
    }
    CURATED_ANSWERS = {
        "isolated-fets": {"rule_counts": {rule: 1 for rule in INHERENT}, "violation_count": 4},
        "isolated-fets.control": {"rule_counts": {rule: 1 for rule in INHERENT}},
        "moscap.control": {"violation_count": 4, "rule_counts": {rule: 1 for rule in BULK_TIE}},
        "rings": {"status": "violations", "rule_counts": LIBRARY},
        "rings.control": {"rule_counts": LIBRARY},
    }

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.scratch = Path(tmp.name)
        self.categories = self.scratch / "categories.txt"
        self.categories.write_text("\n".join(f"RULE.{i}" for i in range(763)) + "\n")
        self.taken = []

    def spelled(self, value):
        return str(value).replace(str(ROOT), "$ROOT").replace(str(self.scratch), "@")

    def answer(self, curated):
        """A shared `run` that writes every call down, answers a native one with a clean report over
        the manifest's categories and a curated one with `curated`."""
        def run(args, codes=(0,), cwd=None, env=None):
            self.taken.append((
                " ".join(self.spelled(arg) for arg in args),
                {"codes": codes, "cwd": self.spelled(cwd)} | ({} if env is None else {"env": env}),
            ))
            return self.NATIVE_REPORT if "--expect-rule-categories-file" in args else curated
        return run

    def array_banks(self, m):
        m.drc(Path("x.gds"), "t", self.categories)

    def bank(self, m):
        """`physical` past its LVS, PEX and severed-receiver controls, which are not DRC."""
        expected = {"nets": 1213, "devices": 2400, "pins": 21}
        matched = {k: {"matched": n} for k, n in expected.items()}
        bodies = [("nfet", "vss")] * 1208 + [("pfet", "vro")] * 1176 + [("pfet", "vprog")] * 16
        extracted = {"devices": [{"class": kind, "nets": {"b": net}} for kind, net in bodies],
                     "unbiased_pmos_body_nets": []}
        severed = {"status": "mismatch", "counts": {"nets": {"layout": 1214}}}
        (self.scratch / "bank.pex.spice").write_text(".end\n")
        with (mock.patch.object(m, "lvs", return_value=matched),
              mock.patch.object(m, "extract", return_value=extracted),
              mock.patch.object(m, "sever_receiver", side_effect=lambda gds, dest: dest),
              mock.patch.object(m, "run", return_value=severed)):
            m.physical(self.PDK, self.categories, self.scratch, {})

    def diodes(self, m):
        m.both_decks(Path("x.gds"), "t", self.categories)

    def isolated_fets(self, m):
        m.check_drc("t", self.PDK, 1, self.categories)

    def isolated_fets_control(self, m):
        def primitive(row, pdk, scratch):
            layout = db.Layout()
            return layout, layout.create_cell("x")

        models = [{"model": model} for model in self.MODELS]
        with (mock.patch.object(m, "rows", return_value=models),
              mock.patch.object(m, "primitive", side_effect=primitive)):
            m.control(self.PDK, self.scratch)

    def meanders(self, m):
        m.drc("resmet_m2", self.PDK, self.categories, self.scratch)

    def moscap(self, m):
        m.drc(Path("x.gds"), "t", self.PDK, self.categories, "all,-density")

    def moscap_control(self, m):
        row = {"status": "built", "pcell": "p417", "bulk": "Bulk Tie"}
        m.pcell_control(Path("x.gds"), {"cells": {"417": row}})

    def resistors(self, m):
        m.decks(Path("x.gds"), self.categories)

    def rings(self, m):
        """`check` past its LVS, feedback-open and extraction, which are not DRC: the committed
        12-track ring answers its labels."""
        expected = {"nets": 149, "devices": 292, "pins": 4}
        matched = {k: {"matched": n} for k, n in expected.items()}
        parasitics = dict.fromkeys(
            ("r_count", "c_count", "cc_count", "total_capacitance_ff",
             "total_coupling_capacitance_ff")
        )
        extracted = {"devices": [{"class": "nfet", "nets": {"b": "vss"}}] * 146
                     + [{"class": "pfet", "nets": {"b": "vro"}}] * 146, "parasitics": parasitics}
        simulated = (ROOT / "design/rings/ro_12t.pex.spice").read_text()
        (self.scratch / "ro_12t.spice").write_text(simulated)
        with (mock.patch.object(m, "lvs", return_value=matched),
              mock.patch.object(m, "cut_feedback", return_value=None),
              mock.patch.object(m, "extract", return_value=extracted)):
            m.check("12t", self.PDK, self.categories, self.scratch, self.LIBRARY)

    def rings_control(self, m):
        with mock.patch.object(m, "inputs", return_value={"gds": "lib.gds"}):
            m.library_curated_control(self.PDK)

    def test_no_design_verifier_keeps_a_drc_call_of_its_own(self):
        for name in self.VERIFIERS:
            path = ROOT / "design" / name / "verify.py"
            copies = [line.strip() for line in path.read_text().splitlines()
                      if any(re.search(pattern, line) for pattern in self.PRIVATE)]
            self.assertEqual(copies, [], path.name)

    @unittest.skipIf(db is None, "the verifiers import klayout.db")
    def test_every_call_still_hands_run_the_call_it_assembled(self):
        self.assertEqual(sorted(self.BEFORE), sorted(self.SITES))
        for site, (path, on_path, drive) in sorted(self.SITES.items()):
            with self.subTest(site=site):
                curated = self.CURATED_ANSWERS.get(site, self.CURATED_REPORT)
                with loaded(path, on_path) as module:
                    for name in ("native_drc", "curated_drc", "rule_categories"):
                        self.assertIs(getattr(module, name, None), getattr(klt, name), name)
                    self.taken = []
                    with mock.patch.object(klt, "run", side_effect=self.answer(curated)):
                        getattr(self, drive)(module)
                self.assertEqual(self.taken, self.BEFORE[site])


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
