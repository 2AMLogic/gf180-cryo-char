import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

from layout import pcell
from layout.records import sha256_file

HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None
PCELLS = "libs.tech/klayout/tech/pymacros"


def pdk_at(root):
    """A stand-in gf180mcuD directory holding only the pymacros package."""
    pdk = root / "gf180mcuD"
    cells = pdk / PCELLS / "cells"
    cells.mkdir(parents=True)
    (cells / "__init__.py").write_text("")
    return pdk, cells


class CheckPins(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pdk, cells = pdk_at(Path(tmp.name))
        for name in ("fet.py", "draw_fet.py"):
            (cells / name).write_text("PINNED\n")
        self.pins = self.pdk.parent / "pins.json"
        self.pins.write_text(
            json.dumps({name: sha256_file(cells / name) for name in ("fet.py", "draw_fet.py")})
        )

    def test_pinned_sources_pass(self):
        pcell.check_pins(self.pdk, self.pins)

    def test_a_drifted_source_is_named(self):
        (self.pdk / PCELLS / "cells" / "draw_fet.py").write_text("DRIFTED\n")
        with self.assertRaisesRegex(
            ValueError, "draw_fet.py differs from the pinned open_pdks PCell"
        ):
            pcell.check_pins(self.pdk, self.pins)

    def test_a_missing_source_fails_instead_of_passing(self):
        (self.pdk / PCELLS / "cells" / "fet.py").unlink()
        with self.assertRaises(FileNotFoundError):
            pcell.check_pins(self.pdk, self.pins)


class LoadCells(unittest.TestCase):
    """load_cells over a two-file stand-in for the foundry package; gdsfactory is stubbed."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pdk, cells = pdk_at(Path(tmp.name).resolve())
        (cells / "fet.py").write_text('print("(22, 0)")\nnfet = "foundry"\n')
        (cells / "diode.py").write_text('print("(66, 0)")\ndiode_nd2ps = "foundry"\n')
        self.config = types.ModuleType("gdsfactory.config")
        self.config.CONF = types.SimpleNamespace(on_layer_missmatch="error")
        gdsfactory = types.ModuleType("gdsfactory")
        gdsfactory.config = self.config
        patcher = mock.patch.dict(
            sys.modules, {"gdsfactory": gdsfactory, "gdsfactory.config": self.config}
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        path_patch = mock.patch.object(sys, "path", sys.path.copy())
        path_patch.start()
        self.addCleanup(path_patch.stop)
        for name in ("cells.fet", "cells.diode", "cells"):
            self.addCleanup(sys.modules.pop, name, None)

    def test_quiet_imports_once_and_warns_on_a_port_layer_mismatch(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            fet = pcell.load_cells(self.pdk, "fet", quiet=True)
            again = pcell.load_cells(self.pdk, "fet", quiet=True)
        self.assertEqual(out.getvalue(), "")
        self.assertIs(again, fet)
        self.assertEqual(fet.nfet, "foundry")
        self.assertEqual(sys.path.count(str(self.pdk / PCELLS)), 1)
        self.assertEqual(self.config.CONF.on_layer_missmatch, "warn")

    def test_the_import_keeps_its_stdout_unless_quiet(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            diode = pcell.load_cells(self.pdk, "diode")
        self.assertEqual(out.getvalue(), "(66, 0)\n")
        self.assertEqual(diode.diode_nd2ps, "foundry")

    def test_switching_between_pinned_pdks_reports_both_roots(self):
        other, cells = pdk_at(self.pdk.parent / "other")
        (cells / "fet.py").write_text('nfet = "other"\n')
        for pdk in (self.pdk, other):
            pins = pdk / "pins.json"
            pins.write_text(json.dumps({"fet.py": sha256_file(pdk / PCELLS / "cells/fet.py")}))
            pcell.check_pins(pdk, pins)

        fet = pcell.load_cells(self.pdk, "fet", quiet=True)
        with self.assertRaises(ImportError) as error:
            pcell.load_cells(other, "fet", quiet=True)
        self.assertIn(str(self.pdk / PCELLS), str(error.exception))
        self.assertIn(str(other / PCELLS), str(error.exception))
        self.assertNotIn(str(other / PCELLS), sys.path)
        self.assertIs(pcell.load_cells(self.pdk, "fet", quiet=True), fet)


@unittest.skipUnless(HAS_KLAYOUT, "layout.pcell drives klayout.db PCells")
class Instantiate(unittest.TestCase):
    def setUp(self):
        import klayout.db as db

        self.db = db

        class Fet(db.PCellDeclarationHelper):
            """The foundry FET's shape: a clamped width, a derived area and a deep-NWELL switch."""

            def __init__(self):
                super().__init__()
                self.param("w", self.TypeDouble, "Width", default=0.22, unit="um")
                self.param("l", self.TypeDouble, "Length", default=0.28, unit="um")
                self.param("deepnwell", self.TypeBoolean, "Deep NWELL", default=0)
                self.param("area", self.TypeDouble, "Area", readonly=True, unit="um^2")

            def coerce_parameters_impl(self):
                if self.w < 0.42:
                    self.w = 0.42
                self.area = self.w * self.l

            def produce_impl(self):
                w, length = int(1000 * self.w), int(1000 * self.l)
                if self.deepnwell:
                    self.cell.shapes(self.layout.layer(12, 0)).insert(
                        db.Box(-1000, -1000, w + 1000, length + 1000)
                    )
                self.cell.shapes(self.layout.layer(22, 0)).insert(db.Box(0, 0, w, length))
                self.cell.shapes(self.layout.layer(30, 0)).insert(
                    db.Path(
                        [db.Point(-200, length // 4), db.Point(w + 200, length // 4)], 200
                    )
                )
                self.cell.shapes(self.layout.layer(34, 10)).insert(
                    db.Text("d", db.Trans(w // 2, length // 2))
                )

        self.Fet = Fet

    def device(self, requested=None, label="code 1"):
        """One variant in a layout of its own, as the generators ask for one."""
        layout = self.db.Layout()
        layout.dbu = 0.001
        cell, coerced = pcell.instantiate(
            layout, "fet", self.Fet(), {"w": 1.0, **(requested or {})}, label=label
        )
        return layout, cell, coerced

    def test_one_variant_and_every_settled_parameter(self):
        layout, cell, coerced = self.device(dict(l=0.5, deepnwell=True))
        self.assertIn(cell.cell_index(), [c.cell_index() for c in layout.each_cell()])
        self.assertEqual(coerced, dict(w=1.0, l=0.5, deepnwell=True, area=0.5))
        gate = self.db.Region(cell.begin_shapes_rec(layout.layer(22, 0))).bbox()
        self.assertEqual(gate, self.db.Box(0, 0, 1000, 500))

    def test_an_unrequested_parameter_keeps_its_default(self):
        _, _, coerced = self.device(dict(deepnwell=False))
        self.assertEqual(coerced, dict(w=1.0, l=0.28, deepnwell=False, area=0.28))

    def test_a_parameter_the_pcell_clamps_is_refused(self):
        with self.assertRaisesRegex(
            ValueError,
            r"code 7: the foundry PCell changes the mapped geometry: \{'w': \(0\.3, 0\.42\)\}",
        ):
            self.device(dict(w=0.3), label="code 7")

    def test_a_parameter_the_pcell_lacks_is_refused(self):
        with self.assertRaisesRegex(
            ValueError, r"code 7: the foundry PCell takes no parameter \['pcmpgr'\]"
        ):
            self.device(dict(pcmpgr=False), label="code 7")

    def test_copy_shapes_moves_every_layer_and_shape_into_an_owned_cell(self):
        source, cell, _ = self.device(dict(deepnwell=True))
        dest = self.db.Layout()
        dest.dbu = 0.001
        flat = dest.create_cell("flat")
        pcell.copy_shapes(source, cell, dest, flat)

        def drawn(layout, cell, index):
            return sorted(str(shape) for shape in cell.shapes(index).each())

        infos = [source.get_info(index) for index in source.layer_indexes()]
        self.assertEqual(sorted((info.layer, info.datatype) for info in infos),
                         [(12, 0), (22, 0), (30, 0), (34, 10)])
        self.assertEqual([dest.get_info(index) for index in dest.layer_indexes()], infos)
        for index in source.layer_indexes():
            self.assertEqual(
                drawn(source, cell, index), drawn(dest, flat, dest.layer(source.get_info(index)))
            )
        self.assertEqual(list(dest.pcell_ids()), [])
        well = self.db.Region(flat.begin_shapes_rec(dest.layer(12, 0))).bbox()
        self.assertEqual(well, self.db.Box(-1000, -1000, 2000, 1280))


if __name__ == "__main__":
    unittest.main()
