"""Exercise electrical guards before discarding a subminimum top-metal shape."""

from pathlib import Path
import sys
import unittest

import klayout.db as db

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "flow/shuttle-stream"))
from mesh_islands import island_box, remove_floating


class MeshIslands(unittest.TestCase):
    def setUp(self):
        self.layout = db.Layout()
        self.cell = self.layout.create_cell("chip_top")
        self.box = island_box("NEW Metal5 10000 + SHAPE STRIPE ( 20000 12000 ) ( 20080 12000 )")
        self.metal = self.cell.shapes(self.layout.layer(81, 0))
        self.metal.insert(self.box).set_property(1, "VSS")

    def test_removes_only_a_floating_fragment(self):
        neighbor = db.Box(500, 100, 2000, 400)
        self.metal.insert(neighbor)
        remove_floating(self.cell, self.box, "VSS")
        self.assertEqual([s.box for s in self.metal.each()], [neighbor])
        legal = "NEW Metal5 10000 + SHAPE STRIPE ( 20000 12000 ) ( 20880 12000 )"
        self.assertIsNone(island_box(legal))
        self.assertIsNone(island_box(legal.replace("Metal5", "Metal4")))

    def test_refuses_a_via_in_a_child_cell(self):
        lower = self.layout.create_cell("child")
        lower.shapes(self.layout.layer(41, 0)).insert(db.Box(0, 0, 200, 200))
        self.cell.insert(db.CellInstArray(lower, db.Trans(self.box.left, self.box.bottom)))
        with self.assertRaisesRegex(ValueError, "touches"):
            remove_floating(self.cell, self.box, "VSS")

    def test_refuses_neighboring_metal_and_mislabelled_rails(self):
        with self.assertRaisesRegex(ValueError, "different supply"):
            remove_floating(self.cell, self.box, "VDD")
        self.metal.insert(db.Box(self.box.right, self.box.bottom, self.box.right + 400, self.box.top))
        with self.assertRaisesRegex(ValueError, "touches other drawn metal"):
            remove_floating(self.cell, self.box, "VSS")
