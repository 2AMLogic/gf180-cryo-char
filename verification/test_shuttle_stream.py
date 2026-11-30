"""Small regressions for fidelity when composing independently streamed hierarchies."""

from pathlib import Path
import runpy
import unittest

import klayout.db as db

DIRECTORY = Path(__file__).resolve().parents[1] / "flow/shuttle-stream"
ASSEMBLE = runpy.run_path(str(DIRECTORY / "assemble.py"))
FILL = runpy.run_path(str(DIRECTORY / "check_fill.py"))
Masters = ASSEMBLE["Masters"]
on_stream_grid = ASSEMBLE["on_stream_grid"]


class StreamFidelity(unittest.TestCase):
    def test_copy_preserves_instance_properties_and_rejects_conflicting_master(self):
        source = db.Layout()
        top = source.create_cell("parent")
        leaf = source.create_cell("reused")
        leaf.shapes(source.layer(34, 0)).insert(db.Box(0, 0, 100, 100))
        reference = top.insert(db.CellInstArray(leaf.cell_index(), db.Trans()))
        reference.set_property(61, "retained")
        pool = Masters(db.Layout())
        copied = pool.copy(top)
        self.assertEqual(next(copied.each_inst()).property(61), "retained")
        other = db.Layout()
        identical = other.create_cell("reused")
        identical.shapes(other.layer(34, 0)).insert(db.Box(0, 0, 100, 100))
        self.assertEqual(
            pool.copy(identical).cell_index(), pool.copy(leaf).cell_index()
        )
        conflicting = db.Layout()
        changed = conflicting.create_cell("reused")
        changed.shapes(conflicting.layer(34, 0)).insert(db.Box(0, 0, 101, 100))
        with self.assertRaisesRegex(ValueError, "Conflicting source geometry"):
            pool.copy(changed)

    def test_half_nanometre_route_is_rejected(self):
        exact = db.Region(db.Box(0, 0, 10, 20))
        self.assertEqual(on_stream_grid("Metal1", exact).bbox(), db.Box(0, 0, 5, 10))
        with self.assertRaisesRegex(ValueError, "finer than the 1 nm"):
            on_stream_grid("Metal1", db.Region(db.Box(0, 0, 11, 20)))


class DummyFillTests(unittest.TestCase):
    def build(self):
        before = db.Layout()
        top = before.create_cell("chip_top")
        top.shapes(before.layer(0, 0)).insert(db.Box(0, 0, 100, 100))
        after = before.dup()
        for name, layer in FILL["FILL_LAYERS"].items():
            cell = after.create_cell(name)
            cell.shapes(after.layer(layer, 4)).insert(db.Box(10, 10, 20, 20))
            after.cell("chip_top").insert(
                db.CellInstArray(cell.cell_index(), db.Trans())
            )
        return before, after

    def test_seven_dummy_layers(self):
        self.assertEqual(len(FILL["check"](*self.build())), 7)

    def test_foreign_mask_hidden_in_fill(self):
        before, after = self.build()
        after.cell("METAL4_FILL").shapes(after.layer(46, 0)).insert(
            db.Box(30, 30, 40, 40)
        )
        with self.assertRaisesRegex(ValueError, "introduced geometry"):
            FILL["check"](before, after)

    def test_change_to_existing_core(self):
        before, after = self.build()
        after.cell("chip_top").shapes(after.layer(34, 0)).insert(db.Box(30, 30, 40, 40))
        with self.assertRaisesRegex(ValueError, "outside fill cells changed"):
            FILL["check"](before, after)
