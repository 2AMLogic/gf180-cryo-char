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
from layout.records import sha256_file
from verification.held_layouts import held, stated
from selection_power import ROUTING_DUMMY, check_via_cuts, clear_routing_dummy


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

    def test_clearing_routing_dummy_leaves_the_other_metals_and_needs_fill_to_remove(self):
        layout = db.Layout()
        top = layout.create_cell("selection_top")
        bank = layout.create_cell("sw_bank_00")
        fill = layout.create_cell("sw_bank_00__density_fill")
        bank.insert(db.CellInstArray(fill.cell_index(), db.Trans()))
        top.insert(db.CellInstArray(bank.cell_index(), db.Trans(1000, 2000)))
        for number, size in ((34, 100), (36, 200), (42, 300), (46, 400), (81, 500)):
            fill.shapes(layout.layer(number, 4)).insert(db.Box(0, 0, size, size))
        self.assertEqual(
            clear_routing_dummy(layout, top), {"sw_bank_00": {"36": 40000, "42": 90000}}
        )
        left = {
            n: db.Region(top.begin_shapes_rec(layout.layer(n, 4))).area()
            for n in (34, 36, 42, 46, 81)
        }
        self.assertEqual(left, {34: 10000, 36: 0, 42: 0, 46: 160000, 81: 250000})
        # A bank whose routing-layer fill is already gone is not the recorded input.
        with self.assertRaisesRegex(ValueError, "no dummy fill on 36/4"):
            clear_routing_dummy(layout, top)

    def test_saved_stream_reaches_both_supplies_and_rejects_open_and_bridge(self):
        native = ET.parse(DATA / "via-drc.lyrdb")
        self.assertEqual(native.findtext("top-cell"), "powered_selection")
        self.assertEqual(
            {n.text for n in native.findall("./categories/category/name")},
            {f"V{n}.{rule}" for n in (2, 3, 4) for rule in ("1", "2a", "2b")},
        )
        self.assertEqual(native.findall("./items/item"), [])
        expected = json.loads((DATA / "record.json").read_text())
        # Either layout may need a broker. Check all Git-held inputs before
        # requesting either stream, so a skipped replay cannot hide drift.
        controller = FLOW / "readout/cryo_char_ctrl.gds"
        self.assertEqual(sha256_file(controller), expected["sources"]["controller"])
        self.assertEqual(sha256_file(controller.with_suffix(".lef")), expected["controller_lef_sha256"])
        self.assertEqual(sha256_file(DATA / "connections.csv"), expected["connections_sha256"])
        stated("power-selection")
        stated("power-mesh")
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            subprocess.run(
                [
                    sys.executable,
                    str(STREAM / "selection_power.py"),
                    "build",
                    str(held("power-selection").path),
                    str(controller),
                    str(held("power-mesh").path),
                    str(output / "powered.gds"),
                    str(output / "record.json"),
                ],
                check=True,
            )
            actual = json.loads((output / "record.json").read_text())
            saved = db.Layout()
            saved.read(str(output / "powered.gds"))
        self.assertEqual(expected, actual)
        self.assertEqual(
            actual["gds_sha256"],
            "1a74e0974271cea1f336900408c9f31985cc813af205fbda3c9bdf4c656b55fb",
        )
        # Every bank gives up its Metal2 and Metal3 dummy fill and keeps the
        # other three metals', so the carrier inherits no keepout on the two
        # layers its signals leave the banks on.
        cleared = actual["cleared_routing_dummy_nm2"]
        self.assertEqual(len(cleared), 29)
        self.assertEqual({tuple(sorted(areas)) for areas in cleared.values()}, {("36", "42")})
        self.assertEqual(
            {n: sum(areas[n] for areas in cleared.values()) for n in ("36", "42")},
            {"36": 221952658000, "42": 148755453000},
        )
        top = saved.top_cell()
        banks = [i for i in top.each_inst() if i.cell.name.startswith("sw_bank_")]
        self.assertEqual(len(banks), 29)
        for inst in banks:
            fill = saved.cell(inst.cell.name + "__density_fill")
            for number in ROUTING_DUMMY:
                self.assertTrue(
                    db.Region(inst.cell.begin_shapes_rec(saved.layer(number, 4))).is_empty()
                )
            for number in (34, 46, 81):
                self.assertFalse(fill.shapes(saved.layer(number, 4)).is_empty())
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
