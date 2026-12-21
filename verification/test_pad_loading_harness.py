"""The pad-loading experiment as a consumer of sim/harness, without a PDK install."""

import csv
import hashlib
import importlib.util
import io
import json
import os
import shutil
import stat
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from threading import Event
from unittest import mock

from sim import qualification_pdk
from sim.harness import cli, pdk as harness_pdk, runner, testbench
from sim.harness.corners import supply_points
from sim.harness.pdk import PdkNotFound
from sim.harness.testbench import load

ROOT = Path(__file__).resolve().parents[1]
SIM = ROOT / "sim"
EXPERIMENT = SIM / "pad-loading"
DATA = EXPERIMENT / "measurements.csv"
KEYS = ("diode_corner", "temp_c", "dvdd_v", "pad_v", "gmin_s")

DESIGN = "libs.tech/ngspice/design.ngspice"
MODEL_NG = "libs.tech/ngspice/sm141064.ngspice"
MODEL_SP = "libs.tech/ngspice/sm141064.spice"
PAD = "libs.ref/gf180mcu_fd_io/spice/gf180mcu_fd_io.spice"
RELEASE = "open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
PAD_CELL = """\
.SUBCKT gf180mcu_fd_io__asig_5p0 ASIG5V DVDD DVSS VDD VSS
D0 DVSS DVDD diode_nd2ps_06v0 m=4.0 area=40e-12 pj=82e-6
X1 DVDD DVSS cap_nmos_06v0 m=36.0 c_length=15e-6 c_width=15e-6
D2 DVSS ASIG5V diode_nd2ps_06v0 m=4.0 area=150e-12 pj=106e-6
D3 ASIG5V DVDD diode_pd2nw_06v0 m=4.0 area=150e-12 pj=106e-6
.ENDS
"""

#: A stand-in ngspice: a 46 banner, and readings derived from the deck it runs.
FAKE_NGSPICE = '''\
#!/usr/bin/env python3
import os
import re
import sys
from pathlib import Path

if "--version" in sys.argv:
    print("** ngspice-46 : Circuit level simulation program")
    sys.exit(0)
if os.environ.get("FAKE_NGSPICE_REQUIRE_NO_INIT") and sys.argv[1:-1] != ["-n", "-b"]:
    sys.exit("Error: expected -n -b for pad qualification")
deck = Path(sys.argv[sys.argv.index("-b") + 1]).read_text()
with open(os.environ["FAKE_NGSPICE_CAPTURE"], "a") as log:
    log.write(deck + "\\n=====\\n")
fragment_path = Path(re.findall(r'(?m)^\\.include "([^"]+)"$', deck)[-1])
fragment = fragment_path.read_text()

def source_voltage(card):
    token = re.search(rf"(?m)^{card} (\\S+)", fragment).group(1)
    if token.startswith("{"):
        param = re.escape(token[1:-1])
        token = re.search(rf'(?m)^\\.param {param}="([^"]+)"$', deck).group(1)
    return float(token)

rail = source_voltage("Vrail supply 0")
frac = source_voltage("Vm pad 0 DC") / rail
gmin = float(re.search(r"(?m)^\\.options gmin=(\\S+)$", deck).group(1))
temp = float(re.search(r"(?m)^\\.temp (\\S+)$", deck).group(1))
d2 = -1e-16 * (1 + frac) - temp * 1e-18 - rail * 1e-17
d3 = -2e-16 * (1 + frac)
readings = {
    "d2": d2, "d3": d3, "d2_isolated": d2, "d3_isolated": d3,
    "source": gmin, "cpad": 1e-12 * (1 + frac),
}
if os.environ.get("FAKE_NGSPICE_ISOLATED"):
    readings["d2_isolated"] *= 2
for name in re.findall(r"(?m)^\\s*print m_(\\w+)$", deck):
    if name != os.environ.get("FAKE_NGSPICE_DROP"):
        print(f"m_{name} = {readings[name]!r}")
    if name == "cpad" and (duplicate := os.environ.get("FAKE_NGSPICE_DUPLICATE_CPAD")):
        print(f"m_{name} = {duplicate}")
if diagnostic := os.environ.get("FAKE_NGSPICE_DIAGNOSTIC"):
    print(diagnostic, file=sys.stderr)
'''


def driver():
    spec = importlib.util.spec_from_file_location(
        "pad_loading_measure", EXPERIMENT / "measure.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(root, files, sources=None):
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    if sources is not None:
        (root / "SOURCES").write_text(sources + "\n")
    return root


def fixture_pdk(root, cell=PAD_CELL):
    """A GF180D variant directory whose digests a scratch pin registry holds."""
    files = {DESIGN: b"design card", MODEL_NG: b"model", MODEL_SP: b"model",
             PAD: cell.encode()}
    variant = write(root / "gf180mcuD", files, RELEASE)
    digests = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    registry = root / "ring_inputs.json"
    registry.write_text(json.dumps({
        "open_pdks": digests,
        "releases": {RELEASE: digests[MODEL_NG]},
        "pad": {PAD: digests[PAD]},
    }))
    return variant, registry


def fake_ngspice(root):
    path = root / "fake-ngspice"
    path.write_text(FAKE_NGSPICE)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def captured_decks(capture):
    text = capture.read_text()
    return [deck.strip("\n") for deck in text.split("\n=====\n") if deck.strip()]


def saved_rows(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


class CommittedManifestTests(unittest.TestCase):
    def test_discovery_and_list_find_the_experiment(self):
        self.assertEqual(testbench.discover(SIM), [EXPERIMENT])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(["list"]), 0)
        self.assertEqual(out.getvalue().split(), ["pad-loading"])

    def test_manifest_declares_the_recorded_pvt_grid_and_deck(self):
        bench = load(EXPERIMENT)
        self.assertEqual(bench.corners, ("typical", "ss", "ff"))
        self.assertEqual(bench.temperatures_c, (-40.0, 25.0, 125.0))
        self.assertEqual(supply_points(bench.nominal_supply_v, bench.supply_tolerance),
                         [3.0, 3.3, 3.6])
        self.assertEqual(bench.analyses, ("op", "ac lin 1 10000 10000"))
        self.assertEqual(bench.options, ("gmin=1e-18", "abstol=1e-22", "reltol=1e-7"))
        self.assertEqual(bench.measure, {
            "d2": "op1.@d.xpad.d2[id]",
            "d3": "op1.@d.xpad.d3[id]",
            "d2_isolated": "op1.@d.xclamp.d2[id]",
            "d3_isolated": "op1.@d.xclamp.d3[id]",
            "source": "op1.i(vm)",
            "cpad": "-imag(i(vm))/(2*pi*10000*0.01)",
        })
        self.assertEqual(bench.checks, {})
        self.assertEqual(bench.params, {"pad_frac": 0.5, "rail_dc": "{vdd_val}",
                                       "pad_dc": "{vdd_val*pad_frac}"})
        self.assertTrue(bench.evidence.is_characterization)
        self.assertTrue(bench.evidence.data_provenance)


class PdkConfigTests(unittest.TestCase):
    def test_committed_config_names_the_install_and_the_pinned_model_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            variant = write(Path(tmp) / "gf180mcuD", {
                MODEL_NG: b"model", DESIGN: b"design card"}, RELEASE)
            with mock.patch.dict(os.environ, {"GF180_PDK_PATH": str(variant)}):
                found = harness_pdk.find_pdk(SIM)
        self.assertEqual((found.path, found.variant, found.model_lib_rel,
                          found.design_include_rel),
                         (variant, "gf180mcuD", MODEL_NG, DESIGN))
        self.assertEqual(qualification_pdk.DESIGN_FILE, found.design_include_rel)
        self.assertEqual(qualification_pdk.LIBRARY_FILES,
                         (found.model_lib_rel, MODEL_SP))

    def test_explicit_directory_and_discovery_agree_on_the_model_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            variant, _ = fixture_pdk(Path(tmp))
            explicit = qualification_pdk.harness_pdk(variant)
            with mock.patch.dict(os.environ, {"GF180_PDK_PATH": str(variant)}):
                discovered = qualification_pdk.harness_pdk()
            self.assertEqual((explicit.path, explicit.model_lib, explicit.design_include),
                             (variant, discovered.model_lib, discovered.design_include))
            with self.assertRaises(PdkNotFound):
                qualification_pdk.harness_pdk(Path(tmp) / "gf180mcuA")

    def test_local_config_can_select_the_install_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            variant, _ = fixture_pdk(root)
            sim = root / "sim"
            write(sim, {
                "pdk.json": (SIM / "pdk.json").read_bytes(),
                "pdk.local.json": json.dumps({"search_roots": [str(root)]}).encode(),
            })
            with (mock.patch.object(qualification_pdk, "SIM_DIR", sim),
                  mock.patch.dict(os.environ, clear=True)):
                found = qualification_pdk.harness_pdk()
            self.assertEqual((found.path, found.model_lib_rel, found.design_include_rel),
                             (variant, MODEL_NG, DESIGN))


class DeckCompositionTests(unittest.TestCase):
    def setUp(self):
        self.module = driver()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.variant, self.registry = fixture_pdk(self.root)
        self.pdk = self.module.harness_pdk(self.variant)
        self.bench = load(EXPERIMENT)
        self.case = self.module.cases(self.bench)[0]

    def test_foundry_cell_and_isolated_clamps_are_injected_ahead_of_the_fragment(self):
        self.assertEqual(self.module.pad_models(self.pdk), [
            PAD_CELL.rstrip("\n"),
            "",
            ".subckt pad_clamps clamps supply",
            "D2 0 clamps diode_nd2ps_06v0 m=4.0 area=150e-12 pj=106e-6",
            "D3 clamps supply diode_pd2nw_06v0 m=4.0 area=150e-12 pj=106e-6",
            ".ends",
        ])

    def test_pad_cell_and_clamp_topology_are_checked_before_any_run(self):
        for cell, message in (
            ("", "one exact foundry pad subcircuit"),
            (PAD_CELL.replace("D3 ASIG5V", "D9 ASIG5V"), "Unexpected pad clamp topology"),
        ):
            with self.subTest(message=message):
                variant, _ = fixture_pdk(self.root / "bad", cell)
                with self.assertRaisesRegex(ValueError, message):
                    self.module.pad_models(self.module.harness_pdk(variant))

    def test_composed_deck_keeps_the_recorded_card_order_and_measurements(self):
        models = self.module.pad_models(self.pdk)
        deck = runner.compose_deck(
            self.module.case_bench(self.bench, self.case), self.pdk, self.case[0],
            extra_subckts=lambda _pdk: models,
        )
        lines = deck.splitlines()
        first = lines.index(f'.include "{self.variant / DESIGN}"')
        self.assertEqual(lines[first:first + 3], [
            f'.include "{self.variant / DESIGN}"',
            f'.lib "{self.variant / MODEL_NG}" diode_typical',
            f'.lib "{self.variant / MODEL_NG}" moscap_typical',
        ])
        self.assertEqual(lines[first + 4], PAD_CELL.splitlines()[0])
        order = [lines.index(text) for text in (
            ".subckt pad_clamps clamps supply", ".ends", ".temp -40.0",
            ".options gmin=1e-18", ".options abstol=1e-22", ".options reltol=1e-7",
            f'.include "{EXPERIMENT / "testbench" / "pad.spice"}"', ".control")]
        self.assertEqual(order, sorted(order))
        self.assertIn(".param pad_frac=0", lines)
        control = deck.split(".control\n", 1)[1]
        self.assertEqual(
            [line.strip() for line in control.splitlines()
             if line.strip().startswith(("op", "ac", "let", "print"))],
            ["op", "ac lin 1 10000 10000", "let m_d2 = op1.@d.xpad.d2[id]",
             "let m_d3 = op1.@d.xpad.d3[id]", "let m_d2_isolated = op1.@d.xclamp.d2[id]",
             "let m_d3_isolated = op1.@d.xclamp.d3[id]", "let m_source = op1.i(vm)",
             "let m_cpad = -imag(i(vm))/(2*pi*10000*0.01)", "print m_d2", "print m_d3",
             "print m_d2_isolated", "print m_d3_isolated", "print m_source", "print m_cpad"],
        )

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice is required for a voltage comparison")
    def test_full_rail_sources_match_a_literal_on_the_same_simulator(self):
        # Row 64 exposed a one-ULP bias error. Subtract inside ngspice, before
        # the harness prints the readings at its normal output precision.
        case = self.module.cases(self.bench)[64]
        point, fraction, gmin = case
        self.assertEqual((point.corner.name, point.temp_c, point.vdd, fraction, gmin),
                         ("ss", 25, 3.0, 1, 1e-18))
        bench = replace(
            self.module.case_bench(self.bench, case), analyses=("op",),
            measure={node: f"v({node}) - v(literal)" for node in ("supply", "pad", "clamps")},
        )
        # The ideal source voltages are independent of the PDK loads.
        self.pdk.design_include.write_text("Vlegacy literal 0 DC 3.0\n")
        self.pdk.model_lib.write_text(
            ".lib diode_ss\n.subckt pad_clamps clamps supply\n.ends\n.endl\n"
            ".lib moscap_ss\n.subckt gf180mcu_fd_io__asig_5p0 pad dvdd dvss vdd vss\n"
            ".ends\n.endl\n"
        )
        result = runner.run_point(bench, self.pdk, point, self.root, ignore_startup=True)
        self.assertEqual(result.status, "ok", result.message)
        self.assertEqual(result.measurements, {"supply": 0.0, "pad": 0.0, "clamps": 0.0})

    def test_grid_resolves_a_caller_relative_simulator_before_launch(self):
        simulator = os.path.relpath(fake_ngspice(self.root))
        self.assertIn("ngspice-46", runner.ngspice_version(simulator))
        with mock.patch.dict(os.environ, {"FAKE_NGSPICE_CAPTURE": str(self.root / "decks")}):
            results = runner.run_grid(
                self.module.case_bench(self.bench, self.case), self.pdk, [self.case[0]],
                self.root / "grid", simulator=simulator,
                extra_subckts=self.module.pad_models,
            )
        self.assertEqual(results[0].status, "ok")


class DriverTests(unittest.TestCase):
    def setUp(self):
        self.module = driver()
        import ring_clock

        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.variant, self.registry = fixture_pdk(self.root)
        self.simulator = fake_ngspice(self.root)
        self.capture = self.root / "decks.log"
        for patcher in (
            mock.patch.dict(os.environ, {"FAKE_NGSPICE_CAPTURE": str(self.capture)}),
            mock.patch.object(ring_clock, "PIN_FILE", self.registry),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.bench = load(EXPERIMENT)
        self.pdk = self.module.harness_pdk(self.variant)

    def test_cases_reproduce_the_recorded_csv_grid_in_file_order(self):
        saved = saved_rows(DATA)
        cases = self.module.cases(self.bench)
        self.assertEqual(len(cases), 153)
        for (point, fraction, gmin), row in zip(cases, saved):
            self.assertEqual((
                point.corner.name, f"{point.temp_c:g}", str(point.vdd),
                str(self.module.pad_voltage(point.vdd, fraction)), str(gmin),
            ), tuple(row[key] for key in KEYS))
        self.assertEqual(
            {case[0].corner_id for case in cases},
            {f"{corner}_{temp}c_{rail:.2f}v" for corner in ("typical", "ss", "ff")
             for temp in (-40, 25, 125) for rail in (3.0, 3.3, 3.6)},
        )

    def test_rows_come_from_the_harness_run_of_each_composed_deck(self):
        parent = self.root / "work"
        rows = self.module.measure_rows(self.pdk, self.simulator, 4, parent)
        workspace, = parent.iterdir()
        decks = [deck.splitlines() for deck in captured_decks(self.capture)]
        self.assertEqual(len(decks), 153)
        self.assertEqual(len({tuple(deck) for deck in decks}), 153)
        self.assertEqual(list(rows[0]), [*KEYS, "d2_a", "d3_a", "clamp_net_a", "source_a",
                                         "capacitance_f"])
        third, last = rows[2], rows[-1]
        self.assertEqual({key: str(third[key]) for key in KEYS},
                         dict(zip(KEYS, ("typical", "-40", "3.0", "1.5", "1e-18"))))
        self.assertEqual(third["capacitance_f"], 1.5e-12)
        self.assertEqual(third["source_a"], 1e-18)
        self.assertEqual(third["clamp_net_a"], third["d2_a"] - third["d3_a"])
        self.deck_with(decks, ".param pad_frac=0.5", ".options gmin=1e-18", ".temp -40.0",
                       ".param vdd_val=3.0", f'.lib "{self.variant / MODEL_NG}" diode_typical',
                       ".subckt pad_clamps clamps supply",
                       f'.include "{workspace / "frozen" / "pad.spice"}"')
        self.deck_with(decks, ".param pad_frac=1", ".options gmin=1e-21", ".temp 125.0",
                       ".param vdd_val=3.3", f'.lib "{self.variant / MODEL_NG}" diode_typical')
        self.deck_with(decks, ".param pad_frac=0.25", ".options gmin=1e-18", ".temp 25.0",
                       ".param vdd_val=3.6", f'.lib "{self.variant / MODEL_NG}" diode_ff',
                       f'.lib "{self.variant / MODEL_NG}" moscap_ff')
        self.assertEqual({key: str(last[key]) for key in KEYS},
                         dict(zip(KEYS, ("typical", "125", "3.3", "3.3", "1e-21"))))
        self.assertEqual(last["source_a"], 1e-21)
        self.assertEqual(
            sorted(path.relative_to(workspace).as_posix()
                   for path in workspace.glob("[0-9]*/*") if path.is_file()),
            sorted(f"{index:03d}-{case[0].corner_id}/{case[0].corner_id}.{suffix}"
                   for index, case in enumerate(self.module.cases(self.bench))
                   for suffix in ("spice", "log")),
        )

    def test_replay_uses_the_fragment_captured_at_load(self):
        source = shutil.copytree(self.bench.directory, self.root / "source")
        bench = load(source)
        fragment = source / "pad.spice"
        original = fragment.read_bytes()
        fragment.write_bytes(original.replace(b"{pad_dc}", b"0"))
        case = self.module.cases(bench)[2]
        parent = self.root / "work"
        with mock.patch.object(self.module, "cases", return_value=[case]):
            rows = self.module.measure_rows(self.pdk, self.simulator, 1, parent, bench)

        self.assertEqual(rows[0]["capacitance_f"], 1.5e-12)
        workspace, = parent.iterdir()
        retained = workspace / "frozen" / fragment.name
        self.assertEqual(retained.read_bytes(), original)
        self.assertEqual((retained.parent / "tb.json").read_bytes(), bench.manifest_bytes)
        deck, = workspace.glob("000-*/*.spice")
        self.assertIn(f'.include "{retained}"', deck.read_text())
        self.assertNotIn(f'.include "{fragment}"', deck.read_text())

    def test_overlapping_replays_keep_separate_decks_and_fragments(self):
        source = shutil.copytree(self.bench.directory, self.root / "zero-bias")
        fragment = source / "pad.spice"
        fragment.write_bytes(fragment.read_bytes().replace(b"{pad_dc}", b"0"))
        second_bench = load(source)
        case = self.module.cases(self.bench)[2]
        parent = self.root / "shared"
        first_ready = Event()
        second_finished = Event()
        spawn = runner.subprocess.run

        def pause_first_simulator(args, **kwargs):
            if "-b" in args and not first_ready.is_set():
                first_ready.set()
                if not second_finished.wait(timeout=10):
                    raise AssertionError("second replay did not finish")
            return spawn(args, **kwargs)

        def replay(bench):
            return self.module.measure_rows(self.pdk, self.simulator, 1, parent, bench)

        with (mock.patch.object(self.module, "cases", return_value=[case]),
              mock.patch.object(runner.subprocess, "run", side_effect=pause_first_simulator),
              ThreadPoolExecutor(2) as invocations):
            first = invocations.submit(replay, self.bench)
            try:
                self.assertTrue(first_ready.wait(timeout=10), "first replay did not reach ngspice")
                second_rows = invocations.submit(replay, second_bench).result(timeout=10)
            finally:
                second_finished.set()
            first_rows = first.result(timeout=10)

        self.assertEqual(first_rows[0]["capacitance_f"], 1.5e-12)
        self.assertEqual(second_rows[0]["capacitance_f"], 1e-12)
        workspaces = list(parent.iterdir())
        self.assertEqual(len(workspaces), 2)
        for workspace in workspaces:
            deck, = workspace.glob("000-*/*.spice")
            self.assertTrue(deck.with_suffix(".log").is_file())
            self.assertIn(f'.include "{workspace / "frozen" / "pad.spice"}"', deck.read_text())

    def deck_with(self, decks, *lines):
        """The one captured deck carrying every line (decks land in completion order)."""
        found = [deck for deck in decks if all(line in deck for line in lines)]
        self.assertEqual(len(found), 1, lines)
        return found[0]

    def test_failed_or_inconsistent_points_stop_the_replay(self):
        case = self.module.cases(self.bench)[2]
        for environ, message in (
            ({"FAKE_NGSPICE_DROP": "d2"}, "did not measure"),
            ({"FAKE_NGSPICE_DUPLICATE_CPAD": "8e-12"}, "duplicate measurement m_cpad"),
            ({"FAKE_NGSPICE_DUPLICATE_CPAD": "nan"}, "duplicate measurement m_cpad"),
            ({"FAKE_NGSPICE_ISOLATED": "1"}, "Isolated diode and full pad differ"),
        ):
            with (self.subTest(message=message),
                  mock.patch.dict(os.environ, environ),
                  tempfile.TemporaryDirectory() as tmp,
                  self.assertRaisesRegex(ValueError, message)):
                self.module.measure_point(self.bench, self.pdk, self.module.pad_models(self.pdk),
                                          self.simulator, Path(tmp), case)

    def test_diagnostics_reject_a_successful_run_with_complete_readings(self):
        case = self.module.cases(self.bench)[64]
        models = self.module.pad_models(self.pdk)
        for diagnostic in (
            "FATAL: matrix singular", "  error: syntax problem",
            "doAnalyses: timestep too small", "unknown: no such command available",
        ):
            with (self.subTest(diagnostic=diagnostic),
                  mock.patch.dict(os.environ, {"FAKE_NGSPICE_DIAGNOSTIC": diagnostic}),
                  self.assertRaisesRegex(ValueError, diagnostic.strip())):
                self.module.measure_point(self.bench, self.pdk, models, self.simulator,
                                          self.root / "work", case)

    def test_main_replays_the_grid_through_the_pinned_simulator(self):
        output = self.root / "out.csv"
        argv = ["--pdk", str(self.variant), "--ngspice", str(self.simulator),
                "--jobs", "2", "--output", str(output), "--workdir", str(self.root / "wd")]
        out = io.StringIO()
        with (redirect_stdout(out),
              mock.patch.dict(os.environ, {"FAKE_NGSPICE_REQUIRE_NO_INIT": "1"})):
            self.module.main(argv)
        workspace, = (self.root / "wd").iterdir()
        self.assertIn(f"decks and logs: {workspace}", out.getvalue().splitlines())
        self.assertIn("153 powered-pad DC and AC measurements", out.getvalue())
        rows = saved_rows(output)
        self.assertEqual(list(rows[0]), list(saved_rows(DATA)[0]))
        self.assertEqual([{key: row[key] for key in KEYS} for row in rows],
                         [{key: row[key] for key in KEYS} for row in saved_rows(DATA)])
        self.assertEqual(len(captured_decks(self.capture)), 153)

    def test_main_refuses_a_simulator_other_than_ngspice_46(self):
        self.simulator.write_text(self.simulator.read_text().replace("ngspice-46", "ngspice-47"))
        argv = ["--pdk", str(self.variant), "--ngspice", str(self.simulator),
                "--output", str(self.root / "out.csv")]
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit):
            self.module.main(argv)
        self.assertFalse(self.capture.exists())

    def test_tampered_pad_library_stops_before_any_simulation(self):
        write(self.variant, {PAD: (PAD_CELL + "* changed\n").encode()}, RELEASE)
        argv = ["--pdk", str(self.variant), "--ngspice", str(self.simulator),
                "--output", str(self.root / "out.csv")]
        with self.assertRaisesRegex(ValueError, f"Unexpected GF180 source {PAD}$"):
            self.module.main(argv)
        self.assertFalse(self.capture.exists())

    def test_discovery_refuses_unpinned_pdk_file_selections(self):
        sim = self.root / "sim"
        write(sim, {"pdk.json": (SIM / "pdk.json").read_bytes()})
        write(self.variant, {"other.ngspice": b"unpinned deck input"})
        for field, selection in (
            ("model_lib", "other.ngspice"),
            ("design_include", "other.ngspice"),
            ("design_include", None),
        ):
            with self.subTest(field=field, selection=selection):
                write(sim, {"pdk.local.json": json.dumps({field: selection}).encode()})
                with (mock.patch.object(qualification_pdk, "SIM_DIR", sim),
                      mock.patch.dict(os.environ, {"GF180_PDK_PATH": str(self.variant)}),
                      mock.patch.object(self.module, "require_ngspice") as version_check,
                      self.assertRaisesRegex(harness_pdk.PdkConfigError, field)):
                    self.module.main(["--ngspice", str(self.simulator)])
                version_check.assert_not_called()
                self.assertFalse(self.capture.exists())


if __name__ == "__main__":
    unittest.main()
