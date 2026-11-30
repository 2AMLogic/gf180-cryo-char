"""Verify the interface against the GDS, including pin swaps and one-grid displacement."""
import json
from pathlib import Path
import runpy
import tempfile
import unittest

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
CHECK = runpy.run_path(str(ROOT / "flow/controller-integration/verify.py"))
ROUTE = ROOT / "flow/readout"


class ControllerAbstractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout = db.Layout()
        cls.layout.read(str(ROUTE / "cryo_char_ctrl.gds"))

    def test_versioned_pins_and_floorplan_evidence(self):
        pins = CHECK["ports"](ROUTE / "cryo_char_ctrl.lef", self.layout)
        record = json.loads((ROOT / "flow/controller-integration/evidence.json").read_text())
        self.assertEqual(len(pins), record["named_terminals"])
        for extension in ("gds", "def"):
            self.assertEqual(record[extension + "_sha256"], CHECK["sha"](ROUTE / ("cryo_char_ctrl." + extension)))
        for mode in ("route", "shuttle"):
            self.assertEqual(record["libraries"][mode]["ctrl.lef"], CHECK["sha"](ROUTE / "cryo_char_ctrl.lef"))
        self.assertEqual(record["supply_connections"], {
            "connected": {"VDD": "VDD", "VSS": "VSS"}, "without_macro_grid": {"VDD": None, "VSS": None}})

    def test_swap_and_displacement_are_detected(self):
        text = (ROUTE / "cryo_char_ctrl.lef").read_text()
        swap = text.replace("addr[0]", "TEMP").replace("addr[1]", "addr[0]").replace("TEMP", "addr[1]")
        box = "RECT  59.78 243.9 60.06 244.42"
        self.assertEqual(text.count(box), 1)
        shift = text.replace(box, "RECT  59.781 243.9 60.061 244.42")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fault.lef"
            for source, error in ((swap, "misses the routed GDS label"), (shift, "rectangles differ")):
                with self.subTest(error=error):
                    path.write_text(source)
                    with self.assertRaisesRegex(ValueError, error):
                        CHECK["ports"](path, self.layout)
