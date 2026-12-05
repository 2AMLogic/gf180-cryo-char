"""Fault controls for the isolated oscillator bank's substrate and supply domains."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from klayout import db

TRIAL = Path(__file__).resolve().parents[1] / "design/ro-isolation/return-trial"
BANK = TRIAL / "bank/ro_bank.gds.gz"
SPEC = importlib.util.spec_from_file_location("ring_return_probe", TRIAL / "probe.py")
PROBE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROBE)


class ReturnDomains(unittest.TestCase):
    def setUp(self):
        self.layout = db.Layout()
        self.layout.read(str(BANK))

    def assert_fault(self, reason):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fault.gds"
            self.layout.write(str(path))
            with self.assertRaisesRegex(ValueError, reason):
                PROBE.probe(path, "isolated", None, check_domains=True)

    def test_saved_mask(self):
        record = json.loads((TRIAL / "bank/evidence.json").read_text())
        result = PROBE.probe(BANK, "isolated", None, check_domains=True)
        self.assertEqual(result.pop("well_domains"), record["well_domains"])
        self.assertEqual(result, record["substrate"])

    def test_metal_bridge_between_shifter_supplies(self):
        top = self.layout.top_cell()
        labels = {
            shape.text.string: db.Point(shape.text.x, shape.text.y)
            for shape in top.shapes(self.layout.layer(36, 10)).each()
            if shape.is_text()
        }
        bridge = db.Path([labels["vro"], labels["vprog"]], 200)
        top.shapes(self.layout.layer(36, 0)).insert(bridge)
        self.assert_fault("Positive supplies are joined")

    def test_shared_deep_nwell_between_shifter_supplies(self):
        shifter = self.layout.cell("isolated_shifter")
        wells = shifter.shapes(self.layout.layer(12, 0))
        # Connect the two deep wells below the metal. The metal-only graph stays open.
        left, right = sorted(
            (poly.bbox() for poly in db.Region(wells).merged().each()),
            key=lambda box: box.left,
        )
        wells.insert(
            db.Box(
                left.right - 100, left.bottom + 100, right.left + 100, left.bottom + 300
            )
        )
        self.assert_fault("Positive supplies are joined")

    def test_two_voltage_classes_inside_one_deep_nwell(self):
        core = self.layout.cell("isolated_12t")
        comp = db.Region(core.shapes(self.layout.layer(22, 0)))
        poly = db.Region(core.shapes(self.layout.layer(30, 0)))
        gate = next((comp & poly).each())
        core.shapes(self.layout.layer(55, 0)).insert(gate)
        self.assert_fault("one gate voltage class")
