"""Exercise the serialized specimen masters, physical contacts and carrier netlist."""

import gzip
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

import klayout.db as db

from layout import netlist

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
from assemble import stream
from place_specimens import pins_to_route
from probe_carrier import extract
from specimen_banks import write_views
from specimen_supply import grid_stripes


class SpecimenCarrier(unittest.TestCase):
    def test_bias_routes_select_only_segments_connected_to_their_own_ring(self):
        layout = db.Layout()
        top = layout.create_cell("grid")
        m5 = top.shapes(layout.layer(81, 0))
        m5.insert(db.Box(0, 0, 10000, 2000))
        m5.insert(db.Box(20000, 0, 30000, 2000))
        m5.insert(db.Box(0, 10000, 10000, 12000))
        top.shapes(layout.layer(46, 0)).insert(db.Box(4000, 0, 6000, 8000))
        top.shapes(layout.layer(41, 0)).insert(db.Box(4500, 500, 5500, 1500))
        entries = {
            "VSS": "Metal5 50000 + SHAPE RING ( 0 2000 ) ( 20000 2000 )\n"
            "Metal4 10000 + SHAPE STRIPE ( 10000 2000 ) ( 10000 14000 )\n"
            "Metal5 10000 + SHAPE STRIPE ( 40000 2000 ) ( 60000 2000 )",
            "VDD": "Metal5 50000 + SHAPE RING ( 0 22000 ) ( 20000 22000 )\n"
            "Metal5 10000 + SHAPE STRIPE ( 4000 22000 ) ( 18000 22000 )",
        }
        self.assertEqual(
            dict(grid_stripes(top, entries)),
            {
                "VSS": [(46, 5000, 1000, 5000, 7000)],
                "VDD": [(81, 2000, 11000, 9000, 11000)],
            },
        )
        m5.insert(db.Box(1000, 1000, 2000, 11000))
        with self.assertRaisesRegex(ValueError, "Invalid outer VDD ring"):
            grid_stripes(top, entries)

    def test_physical_interface_record_matches_the_placed_stream(self):
        root = FLOW / "device-carrier"
        report = json.loads((root / "physical-interfaces.json").read_text())
        record = json.loads((root / "placement.json").read_text())
        self.assertEqual(report["gds_sha256"], record["gds_sha256"])
        self.assertTrue(report["placement_preview"])
        self.assertEqual(report["placed_instances"], 1489)
        self.assertEqual(report["specimen_banks"], 11)
        self.assertEqual(report["specimen_contacts"], 1274)
        self.assertEqual(report["specimen_bias_contacts"], 11)
        self.assertEqual(report["grounded_diode_selection_contacts"], 2)
        self.assertEqual(report["signal_nets"], record["signal_nets"])
        self.assertEqual(report["signal_nets_physically_connected"], 0)
        self.assertEqual(report["power_bonds"], {"VDD": 8, "VSS": 10})
        self.assertEqual(report["analog_pads"], 9)
        self.assertEqual(report["bank_supply_contacts"], 87)
        self.assertEqual(report["bank_bus_contacts"], 184)
        self.assertEqual(report["isolated_capacitor_plates"], 8)

    def test_routing_views_preserve_all_eleven_source_masters_and_expose_their_contacts(
        self,
    ):
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            gds = here / "devices.gds"
            views = write_views(gds, here / "lef")
            self.assertEqual(len(views), 11)
            ro_lef = (here / "lef/dut_ro_bank.lef").read_text()
            for pin in ("vro", "vss"):
                self.assertIn(
                    f"PIN {pin}\n    DIRECTION INOUT ;\n    USE SIGNAL", ro_lef
                )
            self.assertEqual(sum(len(m["pins"]) for m in views.values()), 1274)
            self.assertEqual(len(stream(gds).top_cells()), 11)
            self.assertEqual(
                views["dut_isofet_bank"]["pins"]["F4_401"]["source_label"], "c401_b"
            )
            self.assertEqual(
                views["dut_pres_bank"]["pins"]["S1_969"]["source_label"], "d457_1_S1"
            )
            self.assertEqual(
                views["dut_array_nthin"]["pins"]["F1_001"]["source_label"], "c001_D"
            )
            self.assertEqual(
                views["dut_moscap_bank"]["pins"]["VSS"]["source_label"], "sub"
            )
            with gds.open("rb") as f:
                digest = hashlib.file_digest(f, "sha256").hexdigest()
            record = json.loads((FLOW / "device-carrier/placement.json").read_text())
            self.assertEqual(digest, record["specimen_views_sha256"])

    def test_carrier_contains_all_specimen_banks_and_the_declared_selection_connections(
        self,
    ):
        root = FLOW / "device-carrier"
        record = json.loads((root / "placement.json").read_text())
        with gzip.open(root / "input.def.gz", "rb") as f:
            text = f.read()
        self.assertEqual(hashlib.sha256(text).hexdigest(), record["def_sha256"])
        design = netlist.read_def(text.decode())
        self.assertEqual(len(design["components"]), 1489)
        for n, box in record["placements_nm"].items():
            self.assertEqual(design["positions"][n], (box[0] * 2, box[1] * 2))
        for name in ("F1_001", "F4_401", "S1_969", "S2_466"):
            pins = design["nets"][name]
            self.assertEqual(len(pins), 2)
            self.assertEqual(pins[0], (f"sw_bank_{int(name[-3:]) // 16:02d}", name))
        self.assertEqual(len(design["nets"]["ring_vro"]), 9)
        self.assertIn(("dut_ro_bank", "en_999"), design["nets"]["ring_enable[7]"])
        self.assertIn(("dut_area_diode_bank", "F1_445"), design["nets"]["VSS"])
        self.assertEqual(len(record["unpopulated_selector_contacts"]), 12)
        self.assertFalse(
            set(record["unpopulated_selector_contacts"]) & set(design["nets"])
        )
        self.assertEqual(record["unassigned_ring_mode_pins"], ["read", "read_b"])
        with self.assertRaisesRegex(ValueError, "Unexpected differences"):
            pins_to_route({}, {})

    @staticmethod
    def _ids(layout, top, probes, **options):
        graph, metal = extract(layout, top, **options)
        return [graph.probe_net(metal[n], db.Point(*xy)).cluster_id for n, xy in probes]

    def test_probe_cuts_kelvin_resistor_bodies_but_still_catches_a_bridge(self):
        layout = db.Layout()
        top = layout.create_cell("meander")
        top.shapes(layout.layer(34, 0)).insert(db.Box(0, 0, 9000, 500))
        for lo, hi in ((2000, 3000), (4000, 5000), (6000, 7000)):
            top.shapes(layout.layer(110, 11)).insert(db.Box(lo, 0, hi, 500))
        ports = [(34, (x, 250)) for x in (1000, 3500, 5500, 8000)]
        self.assertEqual(len(set(self._ids(layout, top, ports))), 4)
        # Without the device cuts the body reads as one wire.
        bare = db.Layout()
        bare_top = bare.create_cell("meander")
        bare_top.shapes(bare.layer(34, 0)).insert(db.Box(0, 0, 9000, 500))
        self.assertEqual(len(set(self._ids(bare, bare_top, ports))), 1)
        # A Metal2 strap from the first to the third port bypasses the Kelvin branch.
        for x in (500, 5500):
            top.shapes(layout.layer(35, 0)).insert(db.Box(x, 100, x + 300, 400))
        top.shapes(layout.layer(36, 0)).insert(db.Box(500, 100, 5800, 400))
        ids = self._ids(layout, top, ports)
        self.assertEqual(ids[0], ids[2])
        self.assertEqual(len(set(ids)), 3)

    def test_substrate_aware_trace_joins_p_taps_but_not_well_taps(self):
        layout = db.Layout()
        top = layout.create_cell("taps")
        for x in (0, 5000, 10000):
            top.shapes(layout.layer(34, 0)).insert(db.Box(x, 0, x + 1000, 1000))
            top.shapes(layout.layer(22, 0)).insert(db.Box(x, 0, x + 1000, 1000))
            top.shapes(layout.layer(31, 0)).insert(db.Box(x, 0, x + 1000, 1000))
            top.shapes(layout.layer(33, 0)).insert(
                db.Box(x + 300, 300, x + 700, 700)
            )
        top.shapes(layout.layer(21, 0)).insert(db.Box(9500, -500, 12000, 1500))
        ports = [(34, (x + 500, 500)) for x in (0, 5000, 10000)]
        metal_only = self._ids(layout, top, ports)
        self.assertEqual(len(set(metal_only)), 3)
        ids = self._ids(layout, top, ports, substrate=True)
        self.assertEqual(ids[0], ids[1])
        self.assertNotEqual(ids[0], ids[2])


if __name__ == "__main__":
    unittest.main()
