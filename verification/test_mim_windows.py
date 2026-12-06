"""Check all physical plate positions and detect a displaced perimeter window."""
from pathlib import Path
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import klayout.db as db
from layout.gds import write_gds

MIM = Path(__file__).resolve().parents[1] / "layout/mim"
CHECK = runpy.run_path(str(MIM / "check_windows.py"))["check"]


def _load_mim_module(name):
    mim_dir = str(MIM)
    added = mim_dir not in sys.path
    if added:
        sys.path.insert(0, mim_dir)
    try:
        return runpy.run_path(str(MIM / f"{name}.py"))
    finally:
        if added and mim_dir in sys.path:
            sys.path.remove(mim_dir)


class MimWindowTests(unittest.TestCase):
    def test_area_streams_restore_published_fill_order(self):
        build = _load_mim_module("build")
        with tempfile.TemporaryDirectory() as scratch:
            tmp = Path(scratch)
            for code in (452, 453):
                name = f"mim_{code}"
                layout = db.Layout()
                layout.read(str(MIM / f"{name}.gds"))
                cell = layout.cell(f"{name}__density_fill")
                cell.name = "density_fill"
                published = {}
                for layer in (22, 30):
                    shapes = cell.shapes(layout.layer(layer, 4))
                    boxes = [s.box for s in shapes.each(db.Shapes.SBoxes)]
                    self.assertEqual(len(boxes), 29)
                    published[layer] = boxes
                    shapes.clear(db.Shapes.SBoxes)
                    for box in reversed(boxes):
                        shapes.insert(box)
                write_gds(layout, tmp / f"{name}.filled.gds")

                # Stand in for a successful fill that emitted the reversed order.
                with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0)):
                    build["apply_fill"](code, tmp / "raw.gds", tmp / "fill.py", tmp, tmp)
                rebuilt = db.Layout()
                rebuilt.read(str(tmp / f"{name}.gds"))
                cell = rebuilt.cell(f"{name}__density_fill")
                for layer, expected in published.items():
                    shapes = cell.shapes(rebuilt.layer(layer, 4))
                    self.assertEqual([s.box for s in shapes.each(db.Shapes.SBoxes)], expected)

    def test_perimeter_fallback_across_filesystems(self):
        shm = Path("/dev/shm")
        if not shm.is_dir() or not os.access(shm, os.W_OK):
            self.skipTest("requires a writable second filesystem")
        build = _load_mim_module("build")
        with tempfile.TemporaryDirectory() as scratch:
            out = Path(scratch)
            if shm.stat().st_dev == out.stat().st_dev:
                self.skipTest("scratch and /dev/shm share a filesystem")
            with tempfile.TemporaryDirectory(dir=shm) as source:
                for code in (454, 455):
                    raw = Path(source) / f"mim_{code}.gds"
                    expected = (MIM / raw.name).read_bytes()
                    raw.write_bytes(expected)
                    below_target = subprocess.CompletedProcess([], build["FILL_BELOW_TARGET"])
                    with patch("subprocess.run", return_value=below_target):
                        build["apply_fill"](code, raw, out / "fill.py", out, Path(source))
                    self.assertEqual((out / raw.name).read_bytes(), expected)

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

    def test_standalone_density_carveout_is_restricted_to_perimeter_codes(self):
        build_mod = _load_mim_module("build")
        verify_mod = _load_mim_module("verify")
        self.assertEqual(build_mod["UNFILLED_CODES"], frozenset({454, 455}))
        self.assertEqual(verify_mod["UNFILLED_CODES"], frozenset({454, 455}))

        with tempfile.TemporaryDirectory() as scratch:
            tmp = Path(scratch)
            out = tmp / "out"
            out.mkdir()
            fail_density = tmp / "fail_density.py"
            fail_density.write_text(
                f"import sys\nsys.exit({build_mod['FILL_BELOW_TARGET']})\n"
            )
            fail_other = tmp / "fail_other.py"
            fail_other.write_text("import sys\nsys.exit(1)\n")

            # Area codes 452/453 must stop the build if fill exits FILL_BELOW_TARGET.
            for code in (452, 453):
                raw = tmp / f"raw_{code}.gds"
                raw.write_bytes(b"placeholder")
                with self.assertRaises(subprocess.CalledProcessError) as ctx:
                    build_mod["apply_fill"](code, raw, fail_density, out, tmp)
                self.assertEqual(ctx.exception.returncode, build_mod["FILL_BELOW_TARGET"])
                self.assertFalse((out / f"mim_{code}.gds").exists())

            # Perimeter codes 454/455 accept FILL_BELOW_TARGET, but still abort on other exits.
            for code in (454, 455):
                raw = tmp / f"raw_{code}.gds"
                raw.write_bytes(b"unfilled-stream")
                build_mod["apply_fill"](code, raw, fail_density, out, tmp)
                self.assertEqual((out / f"mim_{code}.gds").read_bytes(), b"unfilled-stream")

                raw_err = tmp / f"raw_err_{code}.gds"
                raw_err.write_bytes(b"should-not-deliver")
                out_err = tmp / f"out_err_{code}"
                out_err.mkdir()
                with self.assertRaises(subprocess.CalledProcessError) as ctx:
                    build_mod["apply_fill"](code, raw_err, fail_other, out_err, tmp)
                self.assertEqual(ctx.exception.returncode, 1)
                self.assertFalse((out_err / f"mim_{code}.gds").exists())

        # verify.py must grant the eight-rule exception only to unfilled 454/455,
        # and reject any 452/453 stream missing its density_fill cell.
        for code, expected in ((452, False), (453, False), (454, True), (455, True)):
            layout = db.Layout()
            layout.read(str(MIM / f"mim_{code}.gds"))
            self.assertIs(verify_mod["native_drc_policy"](code, layout), expected)

        for code in (452, 453):
            layout = db.Layout()
            layout.read(str(MIM / f"mim_{code}.gds"))
            fill_cell = layout.cell(f"mim_{code}__density_fill")
            self.assertIsNotNone(fill_cell)
            layout.prune_cell(fill_cell.cell_index(), -1)
            with self.assertRaisesRegex(ValueError, r"restricted to codes \[454, 455\]"):
                verify_mod["native_drc_policy"](code, layout)
