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

    def test_standalone_layer_densities_match_record(self):
        def layer_pct(layout, top, pairs):
            reg = db.Region()
            for layer, dtype in pairs:
                idx = layout.find_layer(layer, dtype)
                if idx is not None:
                    reg += db.Region(top.begin_shapes_rec(idx))
            reg.merge()
            return 100.0 * reg.area() / top.bbox().area()

        expected_unfilled = {
            454: {"Metal3": 5.61, "Metal4": 20.89, "Metal5": 14.25},
            455: {"Metal3": 3.62, "Metal4": 27.64, "Metal5": 21.50},
        }
        for code, metals in expected_unfilled.items():
            layout = db.Layout()
            layout.read(str(MIM / f"mim_{code}.gds"))
            top = layout.top_cell()
            # Unfilled perimeter macros carry 0% COMP/Poly2/Metal1/Metal2 and zero datatype-4 fill.
            for pairs in (((22, 0), (22, 4)), ((30, 0), (30, 4)), ((34, 0), (34, 4)), ((36, 0), (36, 4))):
                self.assertEqual(layer_pct(layout, top, pairs), 0.0)
            for layer in (42, 46, 81):
                self.assertEqual(layer_pct(layout, top, ((layer, 4),)), 0.0)
            self.assertAlmostEqual(layer_pct(layout, top, ((42, 0),)), metals["Metal3"], places=2)
            self.assertAlmostEqual(layer_pct(layout, top, ((46, 0),)), metals["Metal4"], places=2)
            self.assertAlmostEqual(layer_pct(layout, top, ((81, 0),)), metals["Metal5"], places=2)

        for code in (452, 453):
            layout = db.Layout()
            layout.read(str(MIM / f"mim_{code}.gds"))
            top = layout.top_cell()
            for layer in (22, 30, 34, 36, 42, 46, 81):
                self.assertGreater(layer_pct(layout, top, ((layer, 0), (layer, 4))), 50.0)
