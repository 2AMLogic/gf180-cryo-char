"""Check the DEF mask reads the carrier repair stages share: one resolved library list, the
parent's masks before the repaired DEF's, each stage's read after its stream and its cuts, and the
installer's readback, which hands the stage the saved stream with the layer table of its file.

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
from assemble import STACK  # noqa: E402

DEF = "DESIGN chip_top ;\n"
# `repair_carrier_power` and `repair_carrier_antenna` read their own masks: their recorded
# parents are unpublished, so their migration waits for a replay to the recorded hashes.
STAGES = {
    "isofet_antenna": {"cut": None, "repaired": DEF},
    "isofet_windows": {"cut": "cut_windows", "repaired": DEF},
    "decoder_antenna": {"cut": None, "repaired": DEF},
}


def gained(layer, old, new):
    """A stage's policy that accepts any change: the mask area gained and lost on the layer."""
    return (new - old).area(), (old - new).area()


def every(layer):
    """A stage's policy that takes every layer from the repaired DEF."""
    return True


def carrier():
    """A one-cell layout with a 500 × 100 nm strip on Metal3 and on Metal5, and the DEF masks
    in units of 0.5 nm that draw it, before a repair and after it: Metal3 doubled, Metal5 emptied."""
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("chip_top")
    for layer in ("Metal3", "Metal5"):
        top.shapes(layout.layer(STACK[layer], 0)).insert(db.Box(0, 0, 500, 100))
    before = {layer: db.Region(db.Box(0, 0, 1000, 200)) for layer in ("Metal3", "Metal5")}
    after = {"Metal3": db.Region(db.Box(0, 0, 2000, 200)), "Metal5": db.Region()}
    return layout, before, after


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


class InstallTests(unittest.TestCase):
    def test_hands_on_the_saved_stream_with_the_layer_table_of_its_file(self):
        with tempfile.TemporaryDirectory() as directory:
            gds = Path(directory) / "candidate.gds"
            added, removed, saved = carrier_repair.install_stream(*carrier(), gds, gained, every)
            self.assertEqual((added["Metal3"], removed["Metal3"]), (50000, 0))
            self.assertEqual((added["Metal5"], removed["Metal5"]), (0, 50000))
            # The repair left Metal5 empty, so the file leaves the layer out, and the readback
            # did not put it back: the saved stream holds the table the file has.
            self.assertIsNone(saved.find_layer(STACK["Metal5"], 0))
            fresh = carrier_repair.stream(gds)

            def table(layout):
                return sorted((i.layer, i.datatype) for i in layout.layer_infos())

            self.assertEqual(table(saved), table(fresh))
            metal3 = db.Region(db.Box(0, 0, 1000, 100))
            for layout in (saved, fresh):
                self.assertTrue((db.Region(layout.top_cell().shapes(layout.find_layer(STACK["Metal3"], 0)))
                                 ^ metal3).is_empty())
            # The two-value entry point still gives the mask areas alone.
            areas, gone = carrier_repair.install(*carrier(), gds, gained, every)
            self.assertEqual((areas, gone), (added, removed))

    def test_refuses_a_saved_stream_without_a_route_mask_through_both_entry_points(self):
        write = carrier_repair.write_gds

        def without_metal3(layout, gds, cell):
            cell.shapes(layout.find_layer(STACK["Metal3"], 0)).clear()
            return write(layout, gds, cell=cell)

        with tempfile.TemporaryDirectory() as directory:
            gds = Path(directory) / "candidate.gds"
            with mock.patch.object(carrier_repair, "write_gds", side_effect=without_metal3):
                for entry in (carrier_repair.install_stream, carrier_repair.install):
                    with self.subTest(entry=entry.__name__), self.assertRaisesRegex(
                            ValueError, "Repaired DEF and saved GDS disagree on Metal3"):
                        entry(*carrier(), gds, gained, every)


if __name__ == "__main__":
    unittest.main()
