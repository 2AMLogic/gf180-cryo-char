"""Regression for a fill master used at multiple positions and orientations."""

from pathlib import Path
import sys
import tempfile
import unittest

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))

from assemble import stream
from layout.selection import route
from trim_carrier_dummy import trim, verify_saved


class CarrierDummyClearanceTests(unittest.TestCase):
    def test_collects_wiring_at_every_array_and_rotated_placement(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source.gds"
            output = Path(folder) / "trimmed.gds"
            layout = db.Layout()
            layout.dbu = 0.001
            top = layout.create_cell("chip_top")
            master = layout.create_cell("bank")
            fill = layout.create_cell("bank__density_fill")
            block = db.Box(0, 0, 16000, 16000)
            fill.shapes(layout.layer(36, 4)).insert(block)
            fill.shapes(layout.layer(34, 4)).insert(block)
            master.insert(db.CellInstArray(fill, db.Trans()))
            top.insert(db.CellInstArray(master, db.Trans(), db.Vector(40000, 0),
                                        db.Vector(0, 30000), 2, 1))
            turn = db.Trans(1, False, 100000, 0)
            top.insert(db.CellInstArray(master, turn))
            stripes = [db.Box(3000, -3000, 3500, 19000), db.Box(48500, -3000, 49000, 19000),
                       db.Box(-3000, 10600, 19000, 11100).transformed(turn)]
            for stripe in stripes:
                top.shapes(layout.layer(36, 0)).insert(stripe)
            layout.write(str(source), route.options())

            record = trim(source, output)
            changed = record["changed_fill_cells"]
            self.assertEqual(set(changed), {fill.name})
            self.assertEqual(set(changed[fill.name]), {"Metal2"})
            saved = stream(output)
            saved_cell = saved.cell(fill.name)
            actual = db.Region(saved_cell.shapes(saved.layer(36, 4)))
            local = [stripes[0], stripes[1].moved(-40000, 0), stripes[2].transformed(turn.inverted())]
            expected = db.Region(block)
            for stripe in local:
                expected -= db.Region(stripe.enlarged(2000))
            self.assertTrue((actual ^ expected).is_empty())
            again = trim(output, Path(folder) / "second.gds")
            self.assertEqual(again["changed_fill_cells"], {})

            saved.top_cell().shapes(saved.layer(36, 0)).clear()
            saved.write(str(output), route.options())
            with self.assertRaisesRegex(ValueError, "Mask, labels or placements"):
                verify_saved(source, output, changed)

    def test_fill_array_order_is_independent_of_tile_completion(self):
        from fill_populated_carrier import order_fill_arrays

        with tempfile.TemporaryDirectory() as folder:
            paths = []
            for index, sequence in enumerate(([100, 2400, 600], [2400, 600, 100])):
                layout = db.Layout()
                root = layout.create_cell("METAL2_FILL")
                tile = layout.create_cell("tile")
                tile.shapes(layout.layer(36, 4)).insert(db.Box(0, 0, 40, 40))
                for dx in sequence:
                    root.insert(db.CellInstArray(tile, db.Trans(dx, 0)))
                order_fill_arrays(root)
                path = Path(folder) / f"result-{index}.gds"
                layout.write(str(path), route.options())
                paths.append(path)
            self.assertEqual(paths[0].read_bytes(), paths[1].read_bytes())
