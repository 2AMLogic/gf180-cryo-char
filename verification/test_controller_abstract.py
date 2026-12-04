"""Verify the interface against the GDS, including pin swaps and one-grid displacement."""
import json
import re
from pathlib import Path
import runpy
import shutil
import tempfile
import unittest
from unittest import mock

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
CHECK = runpy.run_path(str(ROOT / "flow/controller-integration/verify.py"))
ROUTE = ROOT / "flow/readout"
FLOORPLAN = ROOT / "flow/controller-integration"


class ControllerAbstractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout = db.Layout()
        cls.layout.read(str(ROUTE / "cryo_char_ctrl.gds"))

    def assert_floorplan_inputs_bound(self, folder):
        record = json.loads((FLOORPLAN / "evidence.json").read_text())
        for key, name in (("floorplan_tcl", "floorplan.tcl"), ("floorplan_v", "floorplan.v")):
            self.assertEqual(record["inputs_sha256"][key], CHECK["sha"](folder / name))
        self.assertEqual(record["core_dbu"], [round(float(v) * CHECK["DBU_PER_UM"]) for v in CHECK["CORE_AREA"]])

    def test_versioned_pins_and_floorplan_evidence(self):
        pins = CHECK["ports"](ROUTE / "cryo_char_ctrl.lef", self.layout)
        record = json.loads((FLOORPLAN / "evidence.json").read_text())
        self.assertEqual(len(pins), record["named_terminals"])
        for extension in ("gds", "def"):
            self.assertEqual(record[extension + "_sha256"], CHECK["sha"](ROUTE / ("cryo_char_ctrl." + extension)))
        for mode in ("route", "shuttle"):
            self.assertEqual(record["libraries"][mode]["ctrl.lef"], CHECK["sha"](ROUTE / "cryo_char_ctrl.lef"))
        self.assertEqual(record["supply_connections"], {
            "connected": {"VDD": "VDD", "VSS": "VSS"}, "without_macro_grid": {"VDD": None, "VSS": None}})
        self.assert_floorplan_inputs_bound(FLOORPLAN)

    def test_edited_floorplan_input_fails_the_evidence_check(self):
        for edited in ("floorplan.tcl", "floorplan.v"):
            with self.subTest(edited=edited), tempfile.TemporaryDirectory() as tmp:
                copy = Path(tmp)
                for name in ("floorplan.tcl", "floorplan.v"):
                    shutil.copy(FLOORPLAN / name, copy / name)
                self.assert_floorplan_inputs_bound(copy)
                data = bytearray((copy / edited).read_bytes())
                data[0] ^= 1
                (copy / edited).write_bytes(data)
                with self.assertRaises(AssertionError):
                    self.assert_floorplan_inputs_bound(copy)

    def test_edited_core_area_fails_the_evidence_check(self):
        for constant, edited in (("CORE_AREA", (*CHECK["CORE_AREA"][:-1], "4600.0")), ("DBU_PER_UM", 1000)):
            with self.subTest(edited=constant), mock.patch.dict(CHECK, {constant: edited}):
                with self.assertRaises(AssertionError):
                    self.assert_floorplan_inputs_bound(FLOORPLAN)

    def test_swap_and_displacement_are_detected(self):
        text = (ROUTE / "cryo_char_ctrl.lef").read_text()
        swap = text.replace("addr[0]", "TEMP").replace("addr[1]", "addr[0]").replace("TEMP", "addr[1]")
        # The first rectangle of addr[0], as the router placed it.
        body = re.search(r"^  PIN addr\[0\]\n(.*?)^  END addr\[0\]$", text, re.M | re.S).group(1)
        box = re.search(r"RECT\s+[.\d ]+ ;", body).group(0)
        self.assertEqual(text.count(box), 1)
        x1, y1, x2, y2 = (float(v) for v in re.findall(r"[.\d]+", box))
        shift = text.replace(box, f"RECT  {x1 + 0.001:g} {y1:g} {x2 + 0.001:g} {y2:g} ;")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fault.lef"
            for source, error in ((swap, "misses the routed GDS label"), (shift, "rectangles differ")):
                with self.subTest(error=error):
                    path.write_text(source)
                    with self.assertRaisesRegex(ValueError, error):
                        CHECK["ports"](path, self.layout)
