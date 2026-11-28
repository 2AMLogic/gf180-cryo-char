"""Check all physical plate positions and detect a displaced perimeter window."""
from pathlib import Path
import runpy
import tempfile
import unittest

import klayout.db as db

MIM = Path(__file__).resolve().parents[1] / "layout/mim"
CHECK = runpy.run_path(str(MIM / "check_windows.py"))["check"]


class MimWindowTests(unittest.TestCase):
    def test_both_perimeter_specimens_match_documented_windows(self):
        for code, count in ((454, 3920), (455, 1620)):
            self.assertEqual(CHECK(code, MIM / f"mim_{code}.gds"), count)

    def test_one_nanometer_displacement_of_a_complete_grid_fails(self):
        layout = db.Layout()
        layout.read(str(MIM / "mim_454.gds"))
        inst = next(layout.top_cell().each_inst())
        inst.transform(db.Trans(1, 0))
        with tempfile.TemporaryDirectory() as tmp:
            gds = Path(tmp) / "displaced.gds"
            layout.write(str(gds))
            with self.assertRaisesRegex(ValueError, "196 missing or displaced plates, 196 unexpected"):
                CHECK(454, gds)
