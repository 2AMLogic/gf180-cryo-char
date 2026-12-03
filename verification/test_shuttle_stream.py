"""Small regressions for fidelity when composing independently streamed hierarchies."""

import hashlib
import json
from collections import Counter
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from typing import ClassVar

import klayout.db as db

DIRECTORY = Path(__file__).resolve().parents[1] / "flow/shuttle-stream"
ASSEMBLE = runpy.run_path(str(DIRECTORY / "assemble.py"))
FILL = runpy.run_path(str(DIRECTORY / "check_fill.py"))
MEMBERS = runpy.run_path(str(DIRECTORY / "check_members.py"))
Masters = ASSEMBLE["Masters"]
on_stream_grid = ASSEMBLE["on_stream_grid"]
FINDINGS = json.loads((DIRECTORY / "findings-93-five-macro-precheck.json").read_text())

LEF = """\
VERSION 5.8 ;
UNITS
    DATABASE MICRONS 2000 ;
END UNITS
SITE GF018hv5v_mcu_sc7
  SIZE 3.840 BY 2.720 ;
END GF018hv5v_mcu_sc7
MACRO specimen_kelvin
  ORIGIN 0 0 ;
  SIZE 286.800 BY 130.000 ;
  PIN F1
    PORT
      LAYER Metal1 ;
        RECT 0 0 1 1 ;
    END
  END F1
END specimen_kelvin
MACRO shifted
  ORIGIN 1.5 0 ;
  SIZE 10 BY 20 ;
END shifted
END LIBRARY
"""


def master(box, name="specimen"):
    layout = db.Layout()
    layout.dbu = 0.001
    cell = layout.create_cell(name)
    if box is not None:
        cell.shapes(layout.layer(34, 0)).insert(box)
    return layout, cell


def filled_pair():
    before = db.Layout()
    top = before.create_cell("chip_top")
    top.shapes(before.layer(0, 0)).insert(db.Box(0, 0, 100, 100))
    after = before.dup()
    for name, layer in FILL["FILL_LAYERS"].items():
        cell = after.create_cell(name)
        cell.shapes(after.layer(layer, 4)).insert(db.Box(10, 10, 20, 20))
        after.cell("chip_top").insert(db.CellInstArray(cell.cell_index(), db.Trans()))
    return before, after


class StreamFidelity(unittest.TestCase):
    def test_readback_detects_displaced_standard_cell_with_correct_count(self):
        layout = db.Layout()
        top = layout.create_cell("chip_top")
        tie = layout.create_cell("tie")
        placed = top.insert(db.CellInstArray(tie.cell_index(), db.Trans(5, 8)))
        parts = {"i": ("tie", 10, 16, "N")}
        sizes = {"tie": db.Box(0, 0, 3, 4)}
        self.assertEqual(ASSEMBLE["check_placements"](top, parts, sizes), 1)
        placed.trans = db.Trans(6, 8)
        with self.assertRaisesRegex(ValueError, "placements differ from DEF"):
            ASSEMBLE["check_placements"](top, parts, sizes)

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

    def test_carrier_instance_must_be_a_plain_placement(self):
        frame = db.Layout()
        top = frame.create_cell("chip_top")
        mark = frame.create_cell("gf180mcu_ws_ip__marker")
        stream = db.Layout()
        dest = stream.create_cell("chip_top")
        transfer = ASSEMBLE["transfer"]
        plain = top.insert(db.CellInstArray(mark.cell_index(), db.Trans.R90))
        plain.set_property(61, "retained")
        moved = transfer(plain, dest, Masters(stream))
        self.assertEqual(
            (moved.trans.to_s(), moved.property(61)), ("r90 0,0", "retained")
        )
        scaled = top.insert(
            db.CellInstArray(mark.cell_index(), db.ICplxTrans(2, 0, False, 0, 0))
        )
        array = top.insert(
            db.CellInstArray(
                mark.cell_index(),
                db.Trans(),
                db.Vector(100, 0),
                db.Vector(0, 100),
                2,
                2,
            )
        )
        for inst in (scaled, array):
            with self.assertRaisesRegex(ValueError, "Unexpected array or complex"):
                transfer(inst, dest, Masters(stream))


class AbstractOutline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        lef = Path(tmp.name) / "mim.lef"
        lef.write_text(LEF)
        self.sizes = ASSEMBLE["lef_sizes"]([lef])

    def test_every_macro_size_about_its_origin_in_nanometres(self):
        self.assertEqual(
            self.sizes,
            {
                "specimen_kelvin": db.Box(0, 0, 286800, 130000),
                "shifted": db.Box(-1500, 0, 8500, 20000),
            },
        )

    def test_master_must_span_the_abstract_the_router_reserved(self):
        outline = ASSEMBLE["outline"]
        box = db.Box(-55400, -65000, 231400, 65000)
        layout, cell = master(box)
        self.assertEqual(outline(cell, self.sizes, "specimen_kelvin"), box)
        for grown in (
            db.Box(-55400, -65000, 231400, 66000),
            db.Box(-55400, -65000, 231500, 65000),
        ):
            _, grown_cell = master(grown)
            with self.assertRaisesRegex(ValueError, "specimen_kelvin"):
                outline(grown_cell, self.sizes, "specimen_kelvin")
        for spec, name in (
            (box, "unrouted"),
            (None, "specimen_kelvin"),
            (db.Box(-1500, 0, 8500, 20000), "shifted"),
        ):
            _, cell = master(spec)
            with self.assertRaisesRegex(ValueError, name):
                outline(cell, self.sizes, name)


class FrameLayers(unittest.TestCase):
    def frame(self, layers):
        layout = db.Layout()
        top = layout.create_cell("chip_top")
        for layer in layers:
            top.shapes(layout.layer(*layer)).insert(db.Box(0, 0, 3932000, 5122000))
        return layout, top

    def test_frame_top_cell_draws_only_on_the_streamed_layers(self):
        check = MEMBERS["check_frame_layers"]
        layout, frame = self.frame([(0, 0), (81, 10), (34, 0)])
        seal = layout.create_cell("sealring")
        seal.shapes(layout.layer(66, 0)).insert(db.Box(0, 0, 100, 100))
        frame.insert(db.CellInstArray(seal.cell_index(), db.Trans()))
        check(frame)
        for layer in [(64, 0), (34, 4)]:
            _, stray = self.frame([(0, 0), (81, 10), layer])
            with self.assertRaisesRegex(ValueError, f"{layer[0]}/{layer[1]}"):
                check(stray)
        _, partial = self.frame([(0, 0)])
        with self.assertRaisesRegex(ValueError, "81/10"):
            check(partial)


class DummyFillTests(unittest.TestCase):
    def build(self):
        return filled_pair()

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


class FillReference(unittest.TestCase):
    def test_readback_must_reproduce_the_recorded_fill(self):
        before, after = filled_pair()
        with tempfile.TemporaryDirectory() as tmp:
            unfilled, filled, report, reference = (
                Path(tmp) / name
                for name in (
                    "unfilled.gds",
                    "filled.gds",
                    "readback.json",
                    "reference.json",
                )
            )
            before.write(str(unfilled))
            after.write(str(filled))
            run = [
                sys.executable,
                str(DIRECTORY / "check_fill.py"),
                str(unfilled),
                str(filled),
                str(report),
            ]
            self.assertEqual(subprocess.run(run, capture_output=True).returncode, 0)
            record = json.loads(report.read_text())
            reference.write_text(json.dumps(record))
            passed = subprocess.run(
                [*run, "--reference", str(reference)], capture_output=True, text=True
            )
            self.assertEqual(passed.returncode, 0, passed.stderr)
            for drift in (
                lambda r: r["fill"]["METAL1_FILL"].__setitem__("polygons", 2),
                lambda r: r["sha256"].__setitem__("filled", "0" * 64),
            ):
                record = json.loads(report.read_text())
                drift(record)
                reference.write_text(json.dumps(record))
                failed = subprocess.run(
                    [*run, "--reference", str(reference)],
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(failed.returncode, 0)
                self.assertIn("differs", failed.stderr)


class PrecheckFindingsTests(unittest.TestCase):
    """The located #93 findings cover the record's counts and name one source per rule."""

    RULES: ClassVar[dict] = {"V2.3b": 216, "M2.3": 94, "M3.3": 94, "V4.2b": 8, "M4.2a": 6, "ANT.16_ii_ANT.4": 12}

    def test_every_recorded_finding_is_located(self):
        findings = FINDINGS["findings"]
        self.assertEqual({rule: body["count"] for rule, body in findings.items()}, self.RULES)
        self.assertEqual(sum(self.RULES.values()), 430)
        self.assertEqual(FINDINGS["gds_sha256"], "cf71b5a88c972dd31daca20fd0979a25c8c78a58e2e2784453f4d4db7f1e116c")
        record = DIRECTORY.parents[1] / "layout/precheck/records" / FINDINGS["record"] / "precheck.json"
        self.assertEqual(FINDINGS["gds_sha256"], json.loads(record.read_text())["input"]["sha256"])
        for rule, body in findings.items():
            self.assertTrue(body["source"], rule)
            self.assertTrue(body["attribution"], rule)

    def test_repaired_artifacts_match_the_routed_stream_and_fill(self):
        fill = json.loads((DIRECTORY / "fill-reference.json").read_text())["sha256"]
        stream = json.loads((DIRECTORY / "reference.json").read_text())
        power = json.loads((DIRECTORY.parent / "padframe-power/evidence.json").read_text())
        artifacts = json.loads((DIRECTORY / "repaired.artifacts.json").read_text())
        digests = {entry["name"]: entry["sha256"] for entry in artifacts["entries"]}
        self.assertEqual(digests["five-macro-repaired.gds"], fill["filled"])
        self.assertEqual(digests["five-macro-repaired.def"], stream["routed_sha256"])
        self.assertEqual(stream["routed_sha256"], power["sha256"]["routed.def"])
        self.assertEqual(stream["gds_sha256"], fill["unfilled"])
        self.assertNotEqual(FINDINGS["gds_sha256"], fill["filled"])

    def test_locations_match_the_counts(self):
        findings = FINDINGS["findings"]
        landings = findings["V2.3b"]["locations"]
        self.assertEqual(len(landings), 108)
        self.assertEqual(findings["V2.3b"]["by_ring_layer"], {"Metal4": 96, "Metal5": 12})
        self.assertEqual(len({tuple(row["via_centre_nm"]) for row in landings}), 108)
        self.assertEqual(len(findings["M2.3"]["locations"]), 94)
        self.assertEqual([row["via_centre_nm"] for row in findings["M2.3"]["locations"]],
                         [row["via_centre_nm"] for row in findings["M3.3"]["locations"]])
        self.assertEqual(len(findings["M4.2a"]["edge_pair_centres_nm"]), 2)
        self.assertEqual(len(findings["V4.2b"]["pairs"]), 8)
        antenna = findings["ANT.16_ii_ANT.4"]
        markers = antenna["locations"]
        self.assertEqual(len(markers), antenna["count"])
        self.assertEqual(Counter(row["net"] for row in markers), {"addr[0]": 7, "addr[5]": 5})
        self.assertEqual(len({tuple(row["bbox_nm"]) for row in markers}), len(markers))
        self.assertEqual(hashlib.sha256((DIRECTORY / antenna["report"]).read_bytes()).hexdigest(),
                         antenna["report_sha256"])
