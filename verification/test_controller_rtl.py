"""The one block controller RTL emitter shared by block v1 and block v2.

`layout/block/controller_rtl.py` writes the `cryo_char_ctrl` source that
`layout/block/controller/build_ctrl_v1.py` and
`layout/block/controller_v2/build_ctrl_v2.py` each replay before synthesis, so
the receiver-mode, selector and ring-divider logic is maintained once. Each
build script hands the emitter only its own output path and cut-mask literal.
These checks hold both replays byte-for-byte to the committed sources and to
their recorded SHA-256 values.
"""
import hashlib
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from layout.block import controller_rtl

ROOT = Path(__file__).resolve().parents[1]
BLOCK = ROOT / "layout/block"
CONTROLLERS = (
    ("v1", "controller", "build_ctrl_v1.py",
     "32ca0d2afa48f1760ff2b5348b5ea2f1684c717f8a67afdb22df3e8ce9082973"),
    ("v2", "controller_v2", "build_ctrl_v2.py",
     "9ff0276c953a7112a7a33ea02ce4621c361df30012c5bbf9e4444bf4eddc3b4f"),
)


def _load_build(folder, script):
    """A controller build script with only its layout imports stubbed."""
    stubs = {name: mock.MagicMock() for name in ("klayout", "klayout.db")}
    with mock.patch.dict(sys.modules, stubs), mock.patch.object(sys, "path", list(sys.path)):
        spec = importlib.util.spec_from_file_location(script[:-3], BLOCK / folder / script)
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
    return build


class ControllerRtlEmitterTests(unittest.TestCase):
    """Host-portable: the emitter needs neither KLayout nor the PDK."""

    def test_emitter_replays_each_committed_source_for_its_own_mask(self):
        for version, folder, script, digest in CONTROLLERS:
            with self.subTest(version=version):
                committed = BLOCK / folder / "cryo_char_ctrl.v"
                self.assertEqual(
                    hashlib.sha256(committed.read_bytes()).hexdigest(), digest,
                    "the committed controller source changed: re-record its SHA-256 here",
                )
                mask = _load_build(folder, script).cut_mask_verilog()
                with tempfile.TemporaryDirectory() as tmp:
                    target = Path(tmp) / "cryo_char_ctrl.v"
                    self.assertEqual(controller_rtl.write_controller_rtl(target, mask), target)
                    replayed = target.read_bytes()
                self.assertEqual(replayed, committed.read_bytes())

    def test_each_build_script_hands_the_emitter_its_own_path_and_mask(self):
        for version, folder, script, _ in CONTROLLERS:
            with self.subTest(version=version):
                build = _load_build(folder, script)
                committed = (BLOCK / folder / "cryo_char_ctrl.v").read_bytes()
                self.assertEqual(build.HERE, BLOCK / folder)
                with tempfile.TemporaryDirectory() as tmp:
                    work = Path(tmp)
                    with (
                        mock.patch.object(build, "HERE", work),
                        mock.patch.object(
                            controller_rtl, "write_controller_rtl",
                            wraps=controller_rtl.write_controller_rtl,
                        ) as emit,
                    ):
                        written = build.write_rtl()
                    target = work / "cryo_char_ctrl.v"
                    self.assertEqual(written, target)
                    emit.assert_called_once_with(target, build.cut_mask_verilog())
                    self.assertEqual(written.read_bytes(), committed)


if __name__ == "__main__":
    unittest.main()
