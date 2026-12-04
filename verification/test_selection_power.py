"""Replay the 29-bank power hookup from the physical masks and measure two faults."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

import klayout.db as db

FLOW = Path(__file__).resolve().parents[1] / "flow"
STREAM = FLOW / "shuttle-stream"
DATA = STREAM / "selection-power"
sys.path.insert(0, str(STREAM))
from selection_power import check_via_cuts


class SelectionPower(unittest.TestCase):
    def test_overlapping_and_close_mesh_cuts_fail_after_hierarchical_merge(self):
        for distance, symptom in [(250, "1 malformed"), (350, "spacing edge pairs")]:
            with self.subTest(distance=distance):
                layout = db.Layout()
                top = layout.create_cell("strap")
                mesh = layout.create_cell("mesh")
                layer = layout.layer(41, 0)
                mesh.shapes(layer).insert(db.Box(0, 0, 260, 260))
                top.insert(db.CellInstArray(mesh.cell_index(), db.Trans()))
                top.shapes(layer).insert(db.Box(distance, 0, distance + 260, 260))
                with self.assertRaisesRegex(ValueError, symptom):
                    check_via_cuts(layout, top)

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
        self.assertEqual(
            actual["gds_sha256"],
            "4a573f2a5f04136fd550f20afd5805924d854ab3d562b2fc65f8871e6aebf89e",
        )
        native = ET.parse(DATA / "via-drc.lyrdb")
        self.assertEqual(native.findtext("top-cell"), "powered_selection")
        self.assertEqual(
            {n.text for n in native.findall("./categories/category/name")},
            {f"V{n}.{rule}" for n in (2, 3, 4) for rule in ("1", "2a", "2b")},
        )
        self.assertEqual(native.findall("./items/item"), [])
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
