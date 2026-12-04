"""Exercise the serialized specimen masters, physical contacts and carrier netlist."""

import gzip
import hashlib
import json
import math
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
from specimen_banks import write_views
from specimen_supply import grid_stripes
from receiver_mode import fix_receiver_routes
from prepare_carrier import section
from measure_bank_receiver import current_harmonics


class SpecimenCarrier(unittest.TestCase):
    def test_receiver_routes_and_measured_revision(self):
        carrier = FLOW / "device-carrier"
        routes = carrier / "receiver-routes.def"
        fixture = section(routes.read_text(), "NETS")
        nets = {
            name: route.split(" + USE SIGNAL")[0] + " + USE SIGNAL"
            for name, route in fixture.items()
        }
        self.assertEqual(fix_receiver_routes(nets, routes), 9)
        self.assertTrue(all(" + FIXED " in net for net in nets.values()))
        self.assertIn(
            "( pad802 Y ) ( ro_mode_inv I ) ( dut_ro_bank read )", nets["ro_read"]
        )
        self.assertIn("( ro_mode_inv ZN ) ( dut_ro_bank read_b )", nets["ro_read_b"])
        for pin in ["IE", "PD", "OE", "PU", "A", "CS", "SL"]:
            output = "Z" if pin in {"IE", "PD"} else "ZN"
            self.assertIn(
                f"( tie_pad802_{pin} {output} ) ( pad802 {pin} )",
                nets[f"static_pad802_{pin}"],
            )
        evidence = json.loads((carrier / "receiver-routing.json").read_text())
        self.assertEqual(
            evidence["routes_sha256"], hashlib.sha256(routes.read_bytes()).hexdigest()
        )
        physical = json.loads((carrier / "receiver-interfaces.json").read_text())
        self.assertEqual(physical["gds_sha256"], evidence["gds_sha256"])
        self.assertEqual(
            physical["receiver_mode"]["isolated_routed_nets"], sorted(nets)
        )
        self.assertEqual(physical["signal_nets_physically_connected"], 9)
        with self.assertRaisesRegex(ValueError, "Router terminals differ"):
            fix_receiver_routes(dict.fromkeys(nets, ""), routes)

    def test_nominal_receiver_measurements_bind_the_parasitics_and_both_fixture_modes(
        self,
    ):
        carrier = FLOW / "device-carrier"
        record = json.loads((carrier / "receiver-measurements.json").read_text())
        self.assertEqual(
            record["spef_sha256"],
            hashlib.sha256((carrier / "receiver.spef").read_bytes()).hexdigest(),
        )
        self.assertEqual(record["enable_high_v"], record["logic_v"])
        states = record["states"]
        for fixture in ("low", "released", "high"):
            point = states[fixture]
            self.assertGreater(point["capture_windows"], 0)
            self.assertEqual(point["divider_transitions"], point["windows_with_one_toggle"])
            self.assertEqual(
                point["windows_with_one_toggle"],
                point["capture_windows"] if fixture == "high" else 0,
            )
        bare = (
            states["bare"]["average_vro_current_ua"]
            - states["bare"]["shifter_ring_supply_ua"]
        )
        self.assertAlmostEqual(
            record["released_minus_bare_ua"],
            states["released"]["average_vro_current_ua"] - bare,
        )
        self.assertLess(abs(record["released_minus_bare_ua"]), 0.100)

    def test_eight_ring_fixture_compares_matched_currents_and_periodic_activity(self):
        carrier = FLOW / "device-carrier"
        record = json.loads((carrier / "bank-receiver-measurements.json").read_text())
        nominal = json.loads((carrier / "receiver-measurements.json").read_text())
        self.assertEqual(record["reference_sha256"], nominal["reference_sha256"])
        self.assertEqual(record["spef_sha256"], nominal["spef_sha256"])
        bank = ROOT / "design/bank/ro_bank.spice"
        self.assertEqual(record["source_bank_sha256"], hashlib.sha256(bank.read_bytes()).hexdigest())
        self.assertEqual((record["selected_code"], record["idle_rings"]), (482, 7))
        self.assertEqual(record["enable_high_v"], record["logic_v"])
        points = record["states"]
        self.assertEqual(set(points), {"released", "bare", "high", "stopped"})
        witness_record = json.loads((carrier / "bank-current-spectrum.json").read_text())
        self.assertEqual(points, {k: witness_record["states"][k] for k in points})
        self.assertEqual(record["reference_sha256"], witness_record["reference_sha256"])
        points = witness_record["states"]
        self.assertEqual(set(points), {"released", "bare", "high", "stopped", "feedback_stalled"})
        for state in ("released", "bare", "high"):
            self.assertGreater(points[state]["rising_edges"], 0)
            self.assertGreater(points[state]["capture_windows"], 0)
            toggles = points[state]["capture_windows"] if state == "high" else 0
            self.assertEqual(points[state]["windows_with_one_toggle"], toggles)
            self.assertEqual(points[state]["divider_transitions"], toggles)
        for state in ("stopped", "feedback_stalled"):
            self.assertEqual(points[state]["divider_transitions"], 0)
        current = {state: data["average_vro_current_ua"] for state, data in points.items()}
        self.assertAlmostEqual(record["released_minus_stopped_ua"], current["released"] - current["stopped"])
        self.assertAlmostEqual(record["released_minus_paired_ua"], current["released"] - current["bare"])
        self.assertGreater(record["released_minus_stopped_ua"], 20)
        self.assertLess(abs(record["released_minus_paired_ua"]), 0.100)

        self.assertGreater(current["feedback_stalled"], current["stopped"])
        spectrum = witness_record["current_spectrum"]
        self.assertAlmostEqual(spectrum["reference_hz"], points["high"]["frequency_mhz"] * 1e6)
        peak = spectrum["peak_ua_by_cycle"]
        self.assertEqual(len(peak["released"]), 3)
        for running, stalled, stopped in zip(peak["released"], peak["feedback_stalled"], peak["stopped"]):
            self.assertGreater(running[1], 0.3)
            self.assertLess(max(stopped[1], stalled[1]), 0.001)

    def test_supply_spectrum_recovers_peak_current_independently_of_dc(self):
        frequency = 12e6
        rows = [(k / 12e9, 19 + 0.4 * math.sin(4 * math.pi * frequency * k / 12e9))
                for k in range(7000)]
        for first, second in current_harmonics(rows, frequency):
            self.assertAlmostEqual(first, 0, places=6)
            self.assertAlmostEqual(second, 0.4, places=4)
        with self.assertRaisesRegex(ValueError, "cover three reference cycles"):
            current_harmonics(rows[:1000], frequency)

    def test_fixture_release_measures_all_sixteen_bank_gates_on_the_placed_sources(self):
        carrier = FLOW / "device-carrier"
        record = json.loads((carrier / "bank-fixture-release.json").read_text())
        reference = json.loads((carrier / "fixture-release.json").read_text())
        self.assertEqual(record["receiver_reference_sha256"], reference["reference_sha256"])
        self.assertEqual(record["spef_sha256"], reference["spef_sha256"])
        bank = ROOT / "design/bank/ro_bank.gds"
        self.assertEqual(record["bank_gds_sha256"], hashlib.sha256(bank.read_bytes()).hexdigest())
        self.assertEqual(len(set(record["transistor_gates"])), 16)
        points = {(row["corner"], row["temperature_c"]) for row in record["cases"]}
        self.assertEqual(points, {(corner,temp) for corner in ("typical","ss","ff")
                                  for temp in (-40,25,125)})
        self.assertTrue(all(0 < row["all_gates_valid_after_release_us"] < 17 for row in record["cases"]))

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
        self.assertEqual(report["specimen_contacts"], 1286)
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
            self.assertEqual(sum(len(m["pins"]) for m in views.values()), 1286)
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
        self.assertEqual(record["unpopulated_selector_contacts"], [])
        for code in (468, 474, 481):
            for bus in ("F1", "S1", "F2", "S2"):
                name = f"{bus}_{code}"
                self.assertCountEqual(
                    design["nets"][name],
                    [
                        (f"sw_bank_{code // 16:02d}", name),
                        ("dut_meander_via_bank", name),
                    ],
                )
        self.assertEqual(record["unassigned_ring_mode_pins"], ["read", "read_b"])
        with self.assertRaisesRegex(ValueError, "Unexpected differences"):
            pins_to_route({}, {})


if __name__ == "__main__":
    unittest.main()
