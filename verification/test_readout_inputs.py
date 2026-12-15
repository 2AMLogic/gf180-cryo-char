import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sim" / "readout"))
sys.path.insert(0, str(ROOT / "sim"))

import qualification_pdk  # noqa: E402
import ring_clock  # noqa: E402
from sim.readout import cold_start  # noqa: E402

DESIGN = "libs.tech/ngspice/design.ngspice"
MODEL_NG = "libs.tech/ngspice/sm141064.ngspice"
MODEL_SP = "libs.tech/ngspice/sm141064.spice"
PAD = "libs.ref/gf180mcu_fd_io/spice/gf180mcu_fd_io.spice"
CELL_7T = "libs.ref/gf180mcu_fd_sc_mcu7t5v0/spice/gf180mcu_fd_sc_mcu7t5v0.spice"
RELEASE_A = "open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
RELEASE_B = "open_pdks 792ef67037d74c8c51811eab3ce23cf793491296"


def digests(files):
    return {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}


def write_tree(root, files, sources=None):
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    if sources is not None:
        (root / "SOURCES").write_text(sources + "\n")


class ScratchRegistry:
    """A pin registry and PDK trees whose every file is known, so a selection is observable."""

    RELEASE_A_FILES = {DESIGN: b"design card", MODEL_NG: b"model a", MODEL_SP: b"model a",
                       PAD: b"pad library", CELL_7T: b"7-track library"}
    RELEASE_B_FILES = {DESIGN: b"design card", MODEL_NG: b"model b", MODEL_SP: b"model b",
                       PAD: b"pad library"}
    WAFER_FILES = {DESIGN: b"shuttle design", MODEL_NG: b"shuttle model",
                   PAD: b"pad library", CELL_7T: b"shuttle 7-track library"}

    def __init__(self, root):
        self.a, self.b, self.wafer = root / "a", root / "b", root / "wafer"
        write_tree(self.a, self.RELEASE_A_FILES, RELEASE_A)
        write_tree(self.b, self.RELEASE_B_FILES, RELEASE_B)
        write_tree(self.wafer, self.WAFER_FILES)
        self.file = root / "ring_inputs.json"
        self.file.write_text(json.dumps({
            "open_pdks": digests(self.RELEASE_A_FILES),
            "wafer-space": digests({k: v for k, v in self.WAFER_FILES.items() if k != PAD}),
            "pad": {PAD: digests(self.WAFER_FILES)[PAD]},
            "releases": {RELEASE_A: digests(self.RELEASE_A_FILES)[MODEL_NG],
                         RELEASE_B: digests(self.RELEASE_B_FILES)[MODEL_NG]},
        }))

    def tamper(self, tree, name):
        path = tree / name
        path.write_bytes(path.read_bytes() + b"* changed\n")


class PinRegistryTest(unittest.TestCase):
    def test_committed_registry_holds_the_shared_sections_and_no_copy_elsewhere(self):
        registry = json.loads(ring_clock.PIN_FILE.read_text())
        self.assertEqual(set(registry), {"open_pdks", "wafer-space", "pad", "releases"})
        self.assertEqual(list(registry["pad"]), [PAD])
        self.assertEqual(list(registry["releases"]), [RELEASE_A, RELEASE_B])
        self.assertEqual(
            registry["releases"][RELEASE_A], registry["open_pdks"][MODEL_NG]
        )
        for path in [*ROOT.glob("sim/**/*.py"), *ROOT.glob("design/**/*.py")]:
            text = path.read_text()
            for section in registry.values():
                for digest in section.values():
                    self.assertNotIn(digest, text, path.relative_to(ROOT).as_posix())

    def test_ring_sources_keep_their_whole_map_selection(self):
        registry = json.loads(ring_clock.PIN_FILE.read_text())
        self.assertEqual(
            list(registry["open_pdks"]),
            [DESIGN, MODEL_NG, MODEL_SP,
             CELL_7T,
             "libs.ref/gf180mcu_fd_sc_mcu9t5v0/spice/gf180mcu_fd_sc_mcu9t5v0.spice",
             "libs.ref/gf180mcu_osu_sc_gp12t3v3/spice/gf180mcu_osu_sc_gp12t3v3.spice"],
        )
        self.assertEqual(
            list(registry["wafer-space"]),
            [DESIGN, MODEL_NG, CELL_7T,
             "libs.ref/gf180mcu_fd_sc_mcu9t5v0/spice/gf180mcu_fd_sc_mcu9t5v0.spice"],
        )
        self.assertEqual(ring_clock.pins("open_pdks"), registry["open_pdks"])
        self.assertEqual(ring_clock.pins("wafer-space"), registry["wafer-space"])


class CheckPinsTest(unittest.TestCase):
    def test_refuses_the_changed_file_and_names_it(self):
        with tempfile.TemporaryDirectory() as temp:
            scratch = ScratchRegistry(Path(temp))
            with patch.object(ring_clock, "PIN_FILE", scratch.file):
                pins = ring_clock.pins("open_pdks")
                ring_clock.check_pins(scratch.a, pins)
                scratch.tamper(scratch.a, MODEL_SP)
                with self.assertRaisesRegex(ValueError, f"Unexpected GF180 source {MODEL_SP}$"):
                    ring_clock.check_pins(scratch.a, pins)
                scratch.tamper(scratch.a, DESIGN)
                with self.assertRaisesRegex(ValueError, f"Unexpected GF180 source {DESIGN}$"):
                    ring_clock.check_pins(scratch.a, pins)

    def test_ring_clock_refuses_a_changed_model_before_simulating(self):
        with tempfile.TemporaryDirectory() as temp:
            scratch = ScratchRegistry(Path(temp))
            with patch.object(ring_clock, "PIN_FILE", scratch.file):
                args = argparse.Namespace(pdk_source="open_pdks", family="7t")
                scratch.tamper(scratch.a, MODEL_NG)
                with self.assertRaisesRegex(ValueError, f"Unexpected GF180 source {MODEL_NG}$"):
                    ring_clock.simulate(args, scratch.a)


class QualificationInputsTest(unittest.TestCase):
    def test_each_release_pins_its_own_models_and_the_pad_only_on_request(self):
        with tempfile.TemporaryDirectory() as temp:
            scratch = ScratchRegistry(Path(temp))
            with patch.object(ring_clock, "PIN_FILE", scratch.file):
                for tree in (scratch.a, scratch.b):
                    qualification_pdk.check_inputs(tree, include_pad=False)
                    qualification_pdk.check_inputs(tree, include_pad=True)
                for name in (DESIGN, MODEL_NG, MODEL_SP):
                    scratch.tamper(scratch.a, name)
                    with self.assertRaisesRegex(ValueError, f"Unexpected GF180 source {name}$"):
                        qualification_pdk.check_inputs(scratch.a, include_pad=False)
                    write_tree(scratch.a, {name: ScratchRegistry.RELEASE_A_FILES[name]})
                scratch.tamper(scratch.a, PAD)
                qualification_pdk.check_inputs(scratch.a, include_pad=False)
                with self.assertRaisesRegex(ValueError, f"Unexpected GF180 source {PAD}$"):
                    qualification_pdk.check_inputs(scratch.a, include_pad=True)
                write_tree(scratch.a, {PAD: ScratchRegistry.RELEASE_A_FILES[PAD]})
                scratch.tamper(scratch.a, CELL_7T)
                qualification_pdk.check_inputs(scratch.a, include_pad=True)

    def test_unlisted_release_is_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            scratch = ScratchRegistry(Path(temp))
            (scratch.a / "SOURCES").write_text("open_pdks 0000000000000000000000000000000000000000\n")
            with patch.object(ring_clock, "PIN_FILE", scratch.file):
                with self.assertRaisesRegex(ValueError, "Unrecognized GF180D release"):
                    qualification_pdk.check_inputs(scratch.a, include_pad=False)


class ReadoutInputsTest(unittest.TestCase):
    def test_cold_start_selects_the_shuttle_models_and_pad_from_the_registry(self):
        with tempfile.TemporaryDirectory() as temp:
            scratch = ScratchRegistry(Path(temp))
            with patch.object(ring_clock, "PIN_FILE", scratch.file):
                self.assertEqual(list(cold_start.MODEL_FILES), [DESIGN, MODEL_NG, PAD])
                pins = cold_start.model_pins()
                wafer = ring_clock.pins("wafer-space")
                self.assertEqual(pins, {DESIGN: wafer[DESIGN], MODEL_NG: wafer[MODEL_NG],
                                        PAD: ring_clock.pins("pad")[PAD]})
                with patch.dict(os.environ, {"CRYO_SHUTTLE_PDK": str(scratch.wafer)}):
                    cold_start.copy_models(Path(temp) / "staged")
                for name in cold_start.MODEL_FILES:
                    staged = Path(temp) / "staged" / "pdk" / name
                    self.assertEqual(staged.read_bytes(), ScratchRegistry.WAFER_FILES[name])
                self.assertFalse((Path(temp) / "staged" / "pdk" / CELL_7T).exists())

    def test_tampered_local_model_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            first = root / next(iter(cold_start.MODEL_FILES))
            first.parent.mkdir(parents=True)
            first.write_text("* changed model\n")
            for name in cold_start.MODEL_FILES:
                stand_in = root / name
                stand_in.parent.mkdir(parents=True, exist_ok=True)
                stand_in.write_text("* changed model\n" if stand_in == first else "* stand-in model\n")
            with patch.dict(os.environ, {"CRYO_SHUTTLE_PDK": str(root)}):
                with self.assertRaisesRegex(ValueError, "PDK checksum mismatch"):
                    cold_start.copy_models(root / "simulation")

    def test_stuck_physical_bias_is_rejected(self):
        for far_read, error_read, expected_message in (
            (3.3, 0, "far terminal"), (0, 0.001, "guard tracking error"),
        ):
            with self.subTest(expected_message):
                with self.assertRaisesRegex(ValueError, expected_message):
                    cold_start.check_guard_bias([(1.65, 1e-16, far_read, error_read, 1.65)], 0, 0)

    def test_truncated_sweep_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "guard.dat").write_text("0.001 1e-16\n")
            with self.assertRaisesRegex(ValueError, "incomplete guard.dat"):
                cold_start.current_sweep(root, "guard.dat", 2, 201, 0.001, 0.01649)
