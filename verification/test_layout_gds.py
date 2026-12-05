"""layout/gds.py: deterministic GDS SaveLayoutOptions and stream writer (issue #217)."""

import tempfile
import unittest
from pathlib import Path

from klayout import db
from layout.gds import save_options, write_gds


def _sample_layout(dbu=0.001):
    layout = db.Layout()
    layout.dbu = dbu
    layer = layout.layer(34, 0)
    child = layout.create_cell("child")
    child.shapes(layer).insert(db.Box(0, 0, 200, 200))
    first = layout.create_cell("first")
    first.insert(db.CellInstArray(child.cell_index(), db.Trans()))
    second = layout.create_cell("second")
    second.shapes(layer).insert(db.Box(0, 0, 400, 400))
    return layout, first, second


class SaveOptions(unittest.TestCase):
    def test_defaults_strip_timestamps_and_preserve_layout_dbu(self):
        options = save_options()
        self.assertIsInstance(options, db.SaveLayoutOptions)
        self.assertFalse(options.gds2_write_timestamps)
        self.assertEqual(options.dbu, 0.0)

    def test_dbu_override_is_forwarded(self):
        options = save_options(dbu=0.001)
        self.assertFalse(options.gds2_write_timestamps)
        self.assertEqual(options.dbu, 0.001)


class WriteGds(unittest.TestCase):
    def test_strips_timestamps_and_produces_identical_consecutive_writes(self):
        layout, _, _ = _sample_layout()
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            first_path = write_gds(layout, root / "a.gds")
            second_path = write_gds(layout, str(root / "b.gds"))
            self.assertEqual(first_path, root / "a.gds")
            self.assertEqual(second_path, root / "b.gds")
            self.assertIsInstance(second_path, Path)

            a_bytes = first_path.read_bytes()
            b_bytes = second_path.read_bytes()
            self.assertEqual(a_bytes, b_bytes)

            # Default SaveLayoutOptions writes non-zero BGNLIB timestamps;
            # write_gds must strip them so the bytes differ from a timestamped write.
            timestamped = root / "timestamped.gds"
            layout.write(str(timestamped), db.SaveLayoutOptions())
            self.assertNotEqual(a_bytes, timestamped.read_bytes())

    def test_dbu_override_rescales_stream_grid(self):
        layout, _, _ = _sample_layout(dbu=0.0005)
        with tempfile.TemporaryDirectory() as scratch:
            dest = write_gds(layout, Path(scratch) / "rescaled.gds", dbu=0.001)
            reloaded = db.Layout()
            reloaded.read(str(dest))
            self.assertEqual(reloaded.dbu, 0.001)
            # 200 units at 0.0005 um = 100 units at 0.001 um.
            self.assertEqual(reloaded.cell("child").bbox(), db.Box(0, 0, 100, 100))

    def test_cell_selection_accepts_cell_object_and_cell_index(self):
        layout, first, _ = _sample_layout()
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            by_cell = write_gds(layout, root / "by_cell.gds", cell=first)
            by_index = write_gds(layout, root / "by_index.gds", cell=first.cell_index())

            self.assertEqual(by_cell.read_bytes(), by_index.read_bytes())

            reloaded = db.Layout()
            reloaded.read(str(by_cell))
            self.assertEqual(
                sorted(cell.name for cell in reloaded.each_cell()),
                ["child", "first"],
            )


if __name__ == "__main__":
    unittest.main()
