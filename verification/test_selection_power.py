"""Replay the 29-bank power hookup from the physical masks and measure two faults."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

FLOW = Path(__file__).resolve().parents[1] / "flow"
STREAM = FLOW / "shuttle-stream"
DATA = STREAM / "selection-power"


class SelectionPower(unittest.TestCase):
    def test_saved_stream_reaches_both_supplies_and_rejects_open_and_bridge(self):
        expected = json.loads((DATA / "record.json").read_text())
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            subprocess.run(
                [
                    sys.executable,
                    str(STREAM / "selection_power.py"),
                    "build",
                    str(STREAM / "populated-selection.gds.gz"),
                    str(FLOW / "readout/cryo_char_ctrl.gds"),
                    str(DATA / "core-mesh.gds.gz"),
                    str(output / "powered.gds"),
                    str(output / "record.json"),
                ],
                check=True,
            )
            actual = json.loads((output / "record.json").read_text())
        self.assertEqual(expected, actual)
        power = actual["as_built"]
        self.assertEqual(power["controller_contacts"], {"VDD": 2, "VSS": 3})
        self.assertEqual(power["connected_supply_contacts"], 87)
        self.assertFalse(power["rails_bridged"])
        self.assertEqual(power["signal_contacts"], 2479)
        self.assertEqual(power["signal_faults"], [])
        opened = actual["opened_bank_03_vdd"]
        self.assertEqual(opened["missing"], [["sw_bank_03", "vdd"]])
        self.assertEqual(opened["connected_supply_contacts"], 86)
        self.assertTrue(actual["bridged_mesh"]["rails_bridged"])
