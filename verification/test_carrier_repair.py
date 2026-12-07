"""Check the DEF mask reads the carrier repair stages share: one resolved library list, the
parent's masks before the repaired DEF's, and each stage's read after its stream and its cuts.

Each stage runs its `stream_repair` on a stand-in with its `repaired`, its stream and its cut
replaced by notes, so that what is checked is the order it reaches them in: the stream, then
the cut, then the masks. `read_masks` is given `lefs` and `tech` as names, which a caller
need not have made Paths."""

import contextlib
import importlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))
import carrier_repair  # noqa: E402

DEF = "DESIGN chip_top ;\n"
# `repair_carrier_power` and `repair_carrier_antenna` read their own masks: their recorded
# parents are unpublished, so their migration waits for a replay to the recorded hashes.
STAGES = {
    "isofet_antenna": {"cut": None, "repaired": DEF},
    "isofet_windows": {"cut": "cut_windows", "repaired": DEF},
    "decoder_antenna": {"cut": None, "repaired": DEF},
}


class ReadMasksTests(unittest.TestCase):
    def test_resolves_the_libraries_once_and_reads_the_parent_masks_before_the_repaired_masks(self):
        before = {"Metal2": db.Region(db.Box(0, 0, 400, 200))}
        after = {"Metal2": db.Region(db.Box(0, 0, 400, 200)) + db.Region(db.Box(600, 0, 800, 200))}
        libraries = [Path("tech.lef"), Path("cells.lef")]
        with tempfile.TemporaryDirectory() as directory:
            lefs, tech = Path(directory) / "lefs", Path(directory) / "tech.lyt"
            parent, routed = Path(directory) / "parent.def", Path(directory) / "candidate.def"
            with mock.patch.object(carrier_repair, "lef_files_in", return_value=libraries) as found, \
                    mock.patch.object(carrier_repair, "route_masks", side_effect=[before, after]) as masks:
                self.assertEqual(carrier_repair.read_masks(parent, routed, str(lefs), str(tech)), (before, after))
            found.assert_called_once_with(lefs.resolve())
            self.assertEqual(masks.call_args_list, [
                mock.call(parent, tech.resolve(), lefs=libraries),
                mock.call(routed, tech.resolve(), lefs=libraries),
            ])


class Reading(Exception):
    pass


class StageOrderTests(unittest.TestCase):
    @staticmethod
    def note(order, kind, back=None):
        def noted(*args):
            order.append(kind)
            return back
        return noted

    @staticmethod
    def read(order):
        def reading(*args):
            order.append("read_masks")
            raise Reading()
        return reading

    def test_each_stage_reads_the_masks_after_its_stream_and_its_cut(self):
        for name, case in STAGES.items():
            cut, repaired = case["cut"], case["repaired"]
            with self.subTest(stage=name), tempfile.TemporaryDirectory() as directory:
                stage = importlib.import_module(name)
                root = Path(directory)
                (root / "out").mkdir()
                (root / "parent.def").write_text(DEF + "COMPONENTS 0 ;\nEND COMPONENTS\n")
                order = []
                with contextlib.ExitStack() as stack:
                    stack.enter_context(mock.patch.object(stage, "repaired", return_value=repaired))
                    stack.enter_context(mock.patch.object(stage, "stream", side_effect=self.note(order, "stream")))
                    if cut:
                        stack.enter_context(mock.patch.object(stage, cut, side_effect=self.note(order, "cut", (None,) * 3)))
                    stack.enter_context(mock.patch.object(carrier_repair, "read_masks", side_effect=self.read(order)))
                    with self.assertRaises(Reading):
                        stage.stream_repair(root / "parent.def", root / "parent.gds", root, root / "tech.lyt",
                                            root / "out")
                self.assertEqual(order, ["stream", "cut", "read_masks"] if cut else ["stream", "read_masks"])


if __name__ == "__main__":
    unittest.main()
