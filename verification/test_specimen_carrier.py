"""Exercise the serialized specimen masters, physical contacts and carrier netlist."""

import gzip
import hashlib
import json
import math
import os
import re
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
import unittest.mock

import klayout.db as db

from layout.gds import write_gds
from layout import netlist
from layout.selection import bus_interface

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/shuttle-stream"
sys.path[:0] = [str(FLOW), str(ROOT / "verification")]
from assemble import stream
import earlier_selection
import test_isolated_bank_generator as generator
from place_specimens import (
    add_keepouts,
    blockages,
    drop_keepouts,
    pins_to_route,
    specimen_keepouts,
)
from place_specimens import exits_placement as with_exits
from probe_carrier import (
    dut_owners,
    extract,
    remove_ring_isolation,
    ring_return,
    ring_return_paths,
)
from specimen_banks import (
    ARCHIVE,
    CLEARANCE,
    EXITS,
    GENERATED,
    LEADS,
    METALS,
    RING,
    WIRE_SPACE,
    build_views,
    check_placed,
    clear_pins,
    crowded_pins,
    drop_dummy,
    fill_clearance,
    mask_path,
    sealed_pins,
    write_views,
)
from specimen_supply import grid_stripes
from receiver_mode import fix_receiver_routes
from prepare_carrier import section
from measure_bank_receiver import current_harmonics

DEVICE = FLOW / "device-carrier"
PARENT = FLOW / "selection-carrier"
ISOLATED = ROOT / "design/ro-isolation/return-trial/bank"
# These banks' dummy-metal clearance extends beyond the macro outline.
OVERHANGING = {
    "dut_area_diode_bank",
    "dut_isofet_bank",
    "dut_meander_via_bank",
    "dut_moscap_bank",
    "dut_pres_bank",
    "dut_ro_bank",
}


def read_gz(path):
    with gzip.open(path, "rb") as f:
        return f.read()


def lef_obstructions(path):
    """The OBS geometry of a one-macro LEF by metal name, in nanometres."""
    body = path.read_text().split("  OBS\n", 1)[1].split("  END\n", 1)[0]
    blocked = {}
    metal = None
    for line in body.splitlines():
        words = line.split()
        if words[0] == "LAYER":
            metal = words[1]
            blocked[metal] = db.Region()
            continue
        values = [round(float(v) * 1000) for v in words[1:-1]]
        if words[0] == "RECT":
            blocked[metal].insert(db.Box(*values))
        elif words[0] == "POLYGON":
            points = [db.Point(x, y) for x, y in zip(values[::2], values[1::2])]
            blocked[metal].insert(db.Polygon(points))
        else:
            raise ValueError(f"Unsupported LEF obstruction: {line}")
    return blocked


def generated_mask(here, change=None):
    """The generator's `ro_bank.gds` of the recorded digest, in a scratch build folder.

    On the recording platform `generate.py` writes the committed archive's
    content, which `test_isolated_bank_generator.Record` holds to the build
    record. `change` edits the stream before it is written."""
    here.mkdir(parents=True, exist_ok=True)
    data = read_gz(ARCHIVE)
    path = here / "ro_bank.gds"
    path.write_bytes(data if change is None else change(data))
    return path


def bypass_fixture():
    """A die whose oscillator return reaches a grounded specimen tap and package VSS
    once the oscillator's isolation wells are gone, and nothing while they remain."""
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("chip_top")
    stack = (34, 35, 36, 38, 42, 40, 46, 41, 81)

    def tap(cell, upto):
        for n, d in ((22, 0), (31, 0)):
            cell.shapes(layout.layer(n, d)).insert(db.Box(0, 0, 1000, 1000))
        cell.shapes(layout.layer(33, 0)).insert(db.Box(300, 300, 700, 700))
        for n in stack[: stack.index(upto) + 1]:
            cell.shapes(layout.layer(n, 0)).insert(db.Box(0, 0, 1000, 1000))

    ring = layout.create_cell("dut_ro_bank")
    core = layout.create_cell("isolated_core")
    tap(core, 36)
    for well in ((12, 0), (204, 0)):
        core.shapes(layout.layer(*well)).insert(db.Box(-500, -500, 1500, 1500))
    ring.insert(db.CellInstArray(core.cell_index(), db.Trans()))
    ring.shapes(layout.layer(36, 10)).insert(db.Text("vss", 500, 500))
    bank = layout.create_cell("dut_moscap_bank")
    tap(bank, 81)
    bank.shapes(layout.layer(36, 10)).insert(db.Text("VSS", 500, 500))
    top.insert(db.CellInstArray(ring.cell_index(), db.Trans()))
    top.insert(db.CellInstArray(bank.cell_index(), db.Trans(10000, 0)))
    top.shapes(layout.layer(81, 10)).insert(db.Text("VSS", 10500, 500))
    return layout, top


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

    def test_superseded_pad_receiver_measurements_bind_the_parasitics_and_both_fixture_modes(
        self,
    ):
        carrier = FLOW / "device-carrier"
        record = json.loads((carrier / "receiver-measurements-superseded.json").read_text())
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
        bare = states["bare"]["average_vro_current_ua"]
        self.assertAlmostEqual(
            record["released_minus_bare_ua"],
            states["released"]["average_vro_current_ua"] - bare,
        )
        self.assertLess(abs(record["released_minus_bare_ua"]), 0.100)

    def test_superseded_pad_eight_ring_fixture_compares_matched_currents_and_periodic_activity(self):
        carrier = FLOW / "device-carrier"
        record = json.loads((carrier / "bank-receiver-measurements-superseded.json").read_text())
        nominal = json.loads((carrier / "receiver-measurements-superseded.json").read_text())
        self.assertEqual(record["reference_sha256"], nominal["reference_sha256"])
        self.assertEqual(record["spef_sha256"], nominal["spef_sha256"])
        bank = ROOT / "design/bank/ro_bank.spice"
        self.assertEqual(record["source_bank_sha256"], hashlib.sha256(bank.read_bytes()).hexdigest())
        mask = hashlib.sha256(read_gz(ISOLATED / "ro_bank.gds.gz")).hexdigest()
        for entry in (record, nominal):
            self.assertEqual(entry["bank_gds_sha256"], mask)
            self.assertRegex(entry["bank_pex_sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(record["bank_pex_sha256"], nominal["bank_pex_sha256"])
        self.assertEqual((record["selected_code"], record["idle_rings"]), (482, 7))
        self.assertEqual(record["enable_high_v"], record["logic_v"])
        points = record["states"]
        self.assertEqual(set(points), {"released", "bare", "high", "stopped"})
        witness_record = json.loads((carrier / "bank-current-spectrum-superseded.json").read_text())
        self.assertEqual(points, {k: witness_record["states"][k] for k in points})
        self.assertEqual(record["reference_sha256"], witness_record["reference_sha256"])
        for key in ("bank_gds_sha256", "bank_pex_sha256"):
            self.assertEqual(record[key], witness_record[key])
        for state in ("high", "released", "bare"):
            self.assertEqual(points[state], nominal["states"][state])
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

    def test_superseded_pad_fixture_release_measures_all_sixteen_bank_gates_on_the_placed_sources(self):
        carrier = FLOW / "device-carrier"
        record = json.loads((carrier / "bank-fixture-release-superseded.json").read_text())
        reference = json.loads((carrier / "fixture-release-superseded.json").read_text())
        self.assertEqual(record["receiver_reference_sha256"], reference["reference_sha256"])
        self.assertEqual(record["spef_sha256"], reference["spef_sha256"])
        # The placed bank is the isolated-return mask, not design/bank/ro_bank.gds.
        placed = json.loads((ISOLATED / "evidence.json").read_text())["gds_sha256"]
        self.assertEqual(
            hashlib.sha256(read_gz(ISOLATED / "ro_bank.gds.gz")).hexdigest(), placed
        )
        self.assertEqual(record["bank_gds_sha256"], placed)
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
        self.assertEqual(report["specimen_contacts"], 1287)
        self.assertEqual(report["specimen_bias_contacts"], 12)
        self.assertEqual(report["grounded_diode_selection_contacts"], 2)
        self.assertEqual(report["signal_nets"], record["signal_nets"])
        self.assertEqual(report["signal_nets_physically_connected"], 0)
        self.assertEqual(report["power_bonds"], {"VDD": 8, "VSS": 10})
        self.assertEqual(report["analog_pads"], 9)
        self.assertEqual(report["bank_supply_contacts"], 87)
        self.assertEqual(report["bank_bus_contacts"], 184)
        self.assertEqual(report["isolated_capacitor_plates"], 8)

    def test_saved_die_keeps_the_oscillator_return_off_the_common_substrate(self):
        report = json.loads((DEVICE / "physical-interfaces.json").read_text())
        record = json.loads((DEVICE / "placement.json").read_text())
        self.assertEqual(report["gds_sha256"], record["gds_sha256"])
        check = report["oscillator_return"]
        self.assertEqual(
            check["substrate_paths"],
            {"grounded_specimen_contacts": [], "package_nets": []},
        )
        # The same trace on the die without the bank's isolation wells finds
        # the bypass at package VSS and at all seven grounded specimen banks.
        self.assertEqual(check["grounded_specimen_contacts_checked"], 7)
        fault = check["without_isolation_wells"]
        self.assertEqual(fault["package_nets"], ["VSS"])
        self.assertEqual(
            fault["grounded_specimen_contacts"],
            [
                f"dut_{bank}.VSS"
                for bank in (
                    "area_diode_bank",
                    "array_nnative",
                    "array_nthick",
                    "array_nthin",
                    "isofet_bank",
                    "moscap_bank",
                    "pres_bank",
                )
            ],
        )
        bank = json.loads((ISOLATED / "evidence.json").read_text())
        self.assertEqual(check["bank_pickups"]["intact"], bank["substrate"])
        self.assertEqual(
            check["bank_pickups"]["without_isolation_wells"], bank["removed_wells"]
        )
        self.assertEqual(bank["substrate"]["local_pickups"], 1188)
        self.assertEqual(bank["removed_wells"]["substrate_pickups"], 5396)

    def test_substrate_trace_reports_a_return_bypass_once_the_wells_are_removed(self):
        layout, top = bypass_fixture()

        clear = {"grounded_specimen_contacts": [], "package_nets": []}
        self.assertEqual(
            ring_return_paths(layout, top), (clear, ["dut_moscap_bank.VSS"])
        )
        self.assertEqual(remove_ring_isolation(layout, top), 2)
        bypass, _ = ring_return_paths(layout, top)
        self.assertEqual(
            bypass,
            {
                "grounded_specimen_contacts": ["dut_moscap_bank.VSS"],
                "package_nets": ["VSS"],
            },
        )
        with self.assertRaisesRegex(ValueError, "no isolation wells"):
            remove_ring_isolation(layout, top)

    def test_oscillator_return_check_traces_the_opened_layout_without_reading_a_stream(self):
        layout, top = bypass_fixture()
        pickups = {"intact": "kept", "without_isolation_wells": "removed"}
        with unittest.mock.patch.object(
            db.Layout, "read", side_effect=AssertionError("the carrier stream was read again")
        ), unittest.mock.patch("probe_carrier.ring_pickups", return_value=pickups) as window:
            check = ring_return(layout, top)
        self.assertEqual(
            check,
            {
                "substrate_paths": {"grounded_specimen_contacts": [], "package_nets": []},
                "grounded_specimen_contacts_checked": 1,
                "without_isolation_wells": {
                    "grounded_specimen_contacts": ["dut_moscap_bank.VSS"],
                    "package_nets": ["VSS"],
                },
                "bank_pickups": pickups,
            },
        )
        window.assert_called_once()
        self.assertIs(window.call_args.args[0], layout)
        self.assertIs(window.call_args.args[1], top)
        with self.assertRaisesRegex(ValueError, "no isolation wells"):
            remove_ring_isolation(layout, top)

    def test_oscillator_return_check_refuses_a_bypass_before_cutting_the_pickup_window(self):
        layout, top = bypass_fixture()
        remove_ring_isolation(layout, top)
        with unittest.mock.patch("probe_carrier.ring_pickups") as window:
            with self.assertRaisesRegex(ValueError, "bypasses the pair-2 selector"):
                ring_return(layout, top)
        window.assert_not_called()

    def test_routing_views_preserve_all_eleven_source_masters_and_expose_their_contacts(
        self,
    ):
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            gds = here / "devices.gds"
            views = write_views(gds, here / "lef", masks=earlier_selection.mask_path)
            self.assertEqual(len(views), 11)
            ro_lef = (here / "lef/dut_ro_bank.lef").read_text()
            for pin, use in (
                ("vro", "SIGNAL"),
                ("vss", "SIGNAL"),
                ("vprog", "POWER"),
                ("vsub", "GROUND"),
            ):
                self.assertIn(
                    f"PIN {pin}\n    DIRECTION INOUT ;\n    USE {use}", ro_lef
                )
            self.assertEqual(sum(len(m["pins"]) for m in views.values()), 1287)
            self.check_isolated_oscillator_view(stream(gds), views["dut_ro_bank"])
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
            # Four banks had dummy closer to a pin window than 2 µm plus one
            # wire spacing. Their views cut it back on the pin's layer.
            self.assertEqual(
                {n: v["dummy_removed_at_pins_nm2"] for n, v in views.items()
                 if "dummy_removed_at_pins_nm2" in v},
                {
                    "dut_area_diode_bank": {"Metal2": 90400},
                    "dut_isofet_bank": {"Metal3": 48893800},
                    "dut_moscap_bank": {"Metal3": 10556800},
                    "dut_pres_bank": {"Metal2": 160000},
                },
            )
            layout = stream(gds)
            for name, view in views.items():
                if name == "dut_ro_bank":
                    continue
                cell = layout.cell(name)
                windows = [(p["layer"], db.Box(*p["rect_nm"])) for p in view["pins"].values()]
                with self.subTest(bank=name):
                    self.assertEqual(crowded_pins(cell, windows), {})
            # The moscap pin the router could not leave: its Metal3 window now
            # keeps a wire spacing from the clearance beyond the outline.
            pin = db.Box(*views["dut_moscap_bank"]["pins"]["F2_424"]["rect_nm"])
            self.assertEqual(pin.right, views["dut_moscap_bank"]["width_nm"])
            beyond = db.Region()
            for box in views["dut_moscap_bank"]["exterior_keepouts_nm"]["Metal3"]:
                beyond.insert(db.Box(*box))
            self.assertTrue((beyond & db.Region(pin).sized(WIRE_SPACE[42])).is_empty())

    def test_dummy_within_a_wire_spacing_of_the_pin_clearance_is_cut_back(self):
        layout = db.Layout()
        layout.dbu = 0.001
        bank = layout.create_cell("bank")
        fill = layout.create_cell("bank__density_fill")
        bank.insert(db.CellInstArray(fill.cell_index(), db.Trans()))
        dummy = fill.shapes(layout.layer(42, 4))
        # One band exactly 2 µm under the first pin and one far below the second.
        dummy.insert(db.Box(0, 0, 20000, 8000))
        near, far = db.Box(19500, 10000, 20000, 10500), db.Box(500, 20000, 1000, 20500)
        windows = [(42, near), (42, far)]
        zones = crowded_pins(bank, windows)
        self.assertEqual(list(zones), [42])
        self.assertEqual([p.bbox() for p in zones[42].each()], [near])
        removed = clear_pins(bank, zones)
        reach = CLEARANCE + WIRE_SPACE[42]
        # The notch spans the pin widened by the reach and is one spacing deep.
        self.assertEqual(removed, {"Metal3": (500 + reach) * WIRE_SPACE[42]})
        self.assertEqual(crowded_pins(bank, windows), {})
        left = db.Region(bank.begin_shapes_rec(layout.layer(42, 4)))
        self.assertTrue((left & db.Region(near).sized(reach)).is_empty())
        self.assertEqual(left.area(), 20000 * 8000 - removed["Metal3"])
        # Dummy drawn on the bank itself, outside its one fill cell, is refused.
        bank.shapes(layout.layer(42, 4)).insert(db.Box(18000, 8000, 20000, 9000))
        with self.assertRaisesRegex(ValueError, "one dummy-metal cell"):
            clear_pins(bank, crowded_pins(bank, windows))

    def sealed_bank(self):
        """A 20 µm bank with one Metal3 pin in a hole of the Metal3 dummy.

        Every other routing layer is under dummy across the whole bank."""
        layout = db.Layout()
        layout.dbu = 0.001
        bank = layout.create_cell("bank")
        fill = layout.create_cell("bank__density_fill")
        bank.insert(db.CellInstArray(fill.cell_index(), db.Trans()))
        pad = db.Box(9700, 9700, 10300, 10300)
        bank.shapes(layout.layer(42, 0)).insert(pad)
        fill.shapes(layout.layer(42, 4)).insert(db.Box(-500, -500, 20500, 3500))
        fill.shapes(layout.layer(42, 4)).insert(db.Box(-500, 3500, 3500, 16500))
        fill.shapes(layout.layer(42, 4)).insert(db.Box(16500, 3500, 20500, 16500))
        fill.shapes(layout.layer(42, 4)).insert(db.Box(-500, 16500, 20500, 20500))
        fill.shapes(layout.layer(46, 4)).insert(db.Box(-500, -500, 20500, 20500))
        for layer in (34, 36, 81):
            fill.shapes(layout.layer(layer, 4)).insert(db.Box(-500, -500, 20500, 20500))
        data = {
            "width_nm": 20000,
            "height_nm": 20000,
            "pins": {
                "F1_401": {
                    "layer": 42,
                    "rect_nm": [pad.left, pad.bottom, pad.right, pad.top],
                }
            },
        }
        return layout, bank, data

    def test_a_pin_is_sealed_until_a_neighbouring_layer_leaves_the_bank(self):
        layout, bank, data = self.sealed_bank()
        self.assertEqual(sealed_pins(bank, data), ["F1_401"])
        self.assertEqual(drop_dummy(bank, (46,)), {"Metal4": 21000 * 21000})
        self.assertEqual(sealed_pins(bank, data), [])
        self.assertTrue(
            db.Region(bank.begin_shapes_rec(layout.layer(46, 4))).is_empty()
        )
        bank.shapes(layout.layer(42, 4)).insert(db.Box(0, 0, 100, 100))
        with self.assertRaisesRegex(ValueError, "one dummy-metal cell at the origin"):
            drop_dummy(bank, (42,))

    def test_the_committed_isofet_view_seals_exactly_the_64_nets_the_trial_left_open(
        self,
    ):
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            gds = here / "devices.gds"
            views = write_views(gds, here / "lef")
            layout = stream(gds)
            trial = json.loads((DEVICE / "trial-routing.json").read_text())
            stage = {s["stage"]: s for s in trial["stages"]}
            sealed = sealed_pins(
                layout.cell("dut_isofet_bank"), views["dut_isofet_bank"]
            )
            self.assertEqual(len(sealed), 64)
            self.assertEqual(sealed, stage["isolated-fets"]["left_open"])
            self.assertEqual(
                views["dut_isofet_bank"]["exterior_keepouts_nm"].keys(),
                {"Metal1", "Metal2", "Metal3", "Metal4", "Metal5"},
            )
            view = views["dut_isofet_bank"]
            frame = db.Region(
                db.Box(0, 0, view["width_nm"], view["height_nm"])
            ).area()
            blocked = lef_obstructions(here / "lef/dut_isofet_bank.lef")
            share = {m: round(100 * r.merged().area() / frame, 2) for m, r in blocked.items()}
            self.assertEqual(
                share,
                {
                    "Metal1": 66.55,
                    "Metal2": 70.39,
                    "Metal3": 87.05,
                    "Metal4": 99.98,
                    "Metal5": 99.98,
                },
            )
            for name in ("dut_area_diode_bank", "dut_pres_bank", "dut_moscap_bank"):
                with self.subTest(bank=name):
                    self.assertEqual(sealed_pins(layout.cell(name), views[name]), [])
            self.assertEqual(stage["passives"]["left_open"], [])

    def test_exits_open_metal3_and_metal4_through_the_isofet_bank_and_unseal_its_pins(
        self,
    ):
        self.assertEqual(EXITS, {"dut_isofet_bank": (42, 46)})
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            gds, committed = here / "devices.gds", here / "committed.gds"
            views = write_views(gds, here / "lef", exits=True)
            before = write_views(committed, here / "committed-lef")
            view = views["dut_isofet_bank"]
            self.assertEqual(
                view["dummy_dropped_for_exits_nm2"],
                {"Metal3": 7402390000, "Metal4": 9968280000},
            )
            self.assertNotIn("dummy_removed_at_pins_nm2", view)
            self.assertEqual(
                view["exterior_keepouts_nm"].keys(), {"Metal1", "Metal2", "Metal5"}
            )
            self.assertEqual(
                {n: v for n, v in views.items() if n != "dut_isofet_bank"},
                {n: v for n, v in before.items() if n != "dut_isofet_bank"},
            )
            saved = stream(gds)
            self.assertEqual(sealed_pins(saved.cell("dut_isofet_bank"), view), [])
            body = (here / "lef/dut_isofet_bank.lef").read_text().split("  OBS\n", 1)[1]
            self.assertEqual(
                re.findall(r"^    LAYER (\S+) ;$", body, re.M),
                ["Metal1", "Metal2", "Metal5"],
            )
            pins = (here / "lef/dut_isofet_bank.lef").read_text().split("  OBS\n", 1)[0]
            self.assertEqual(pins.count("      LAYER Metal3 ;"), 64)

        with unittest.mock.patch("specimen_banks.EXITS", {"dut_isofet_bank": (81,)}):
            with self.assertRaisesRegex(ValueError, "still seals 64 pins"):
                build_views(exits=True)

    def test_the_exits_trial_record_routes_the_64_nets_the_committed_view_seals(self):
        record = json.loads((DEVICE / "isofet-exits-trial.json").read_text())
        placement = json.loads((DEVICE / "placement.json").read_text())
        trial = json.loads((DEVICE / "trial-routing.json").read_text())
        self.assertEqual(record["placement_def_sha256"], placement["def_sha256"])
        self.assertEqual(
            (record["driver_sha256"], record["route_script_sha256"]),
            (trial["driver_sha256"], trial["route_script_sha256"]),
        )
        self.assertNotEqual(record["router_image"], trial["router_image"])
        self.assertEqual(
            (record["blockages"], record["keepouts_removed"]),
            (trial["blockages"] - 8, {"Metal3": 4, "Metal4": 4}),
        )
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            views = write_views(
                here / "devices.gds", here / "lef", masks=earlier_selection.mask_path
            )
            layout = stream(here / "devices.gds")
            sealed = sealed_pins(
                layout.cell("dut_isofet_bank"), views["dut_isofet_bank"]
            )
            self.assertEqual(
                {k: len(v) for k, v in views["dut_isofet_bank"]["exterior_keepouts_nm"].items()},
                {"Metal1": 4, "Metal2": 3, "Metal3": 4, "Metal4": 4, "Metal5": 4},
            )
            write_views(
                here / "exits.gds", here / "exit-lef", exits=True,
                masks=earlier_selection.mask_path,
            )
            with (here / "exits.gds").open("rb") as f:
                digest = hashlib.file_digest(f, "sha256").hexdigest()
            self.assertEqual(digest, record["specimen_views_sha256"])
        stage = record["stage"]
        self.assertEqual(
            (
                stage["nets"],
                stage["router_drc_findings"],
                stage["left_open"],
                stage["global_route_overflow_h_v_total"],
            ),
            (64, 0, [], [0, 0, 0]),
        )
        self.assertEqual(stage["routed"], sealed)
        self.assertEqual(
            {name: row["nets"] for name, row in record["stages_before"].items()},
            {"pad-controls": 257, "oscillators-and-kelvin": 66, "passives": 103, "package": 16},
        )
        for name, row in record["stages_before"].items():
            with self.subTest(stage=name):
                self.assertEqual((row["router_drc_findings"], row["left_open"]), (0, []))

    def test_the_lef_does_not_separate_metal4_alone_from_the_pair_of_exit_layers(self):
        for layers, dropped in (
            ((42,), {"Metal3": 7402390000}),
            ((46,), {"Metal4": 9968280000}),
            ((42, 46), {"Metal3": 7402390000, "Metal4": 9968280000}),
        ):
            with self.subTest(layers=layers), tempfile.TemporaryDirectory() as tmp:
                here = Path(tmp)
                with unittest.mock.patch(
                    "specimen_banks.EXITS", {"dut_isofet_bank": layers}
                ):
                    views = write_views(here / "devices.gds", here / "lef", exits=True)
                view = views["dut_isofet_bank"]
                self.assertEqual(view["dummy_dropped_for_exits_nm2"], dropped)
                self.assertEqual(
                    view["exterior_keepouts_nm"].keys(),
                    set(METALS.values()) - set(dropped),
                )
                saved = stream(here / "devices.gds")
                self.assertEqual(sealed_pins(saved.cell("dut_isofet_bank"), view), [])

    def exits_placement(self, committed, views, opened):
        """The committed placement DEF as a rebuild with these `--exits` views carries it."""
        x, y = json.loads((DEVICE / "placement.json").read_text())["placements_nm"][
            "dut_isofet_bank"
        ][:2]
        return with_exits(committed, "dut_isofet_bank", views, opened, (x, y))

    def test_metal4_alone_routes_fewer_isolated_fets_than_both_exit_layers(self):
        record = json.loads((DEVICE / "isofet-exits-layers.json").read_text())
        pair = json.loads((DEVICE / "isofet-exits-trial.json").read_text())
        trial = json.loads((DEVICE / "trial-routing.json").read_text())
        committed = read_gz(DEVICE / "input.def.gz").decode()
        self.assertEqual(
            (
                record["placement_def_sha256"],
                record["router_image"],
                record["openroad"],
            ),
            (
                hashlib.sha256(committed.encode()).hexdigest(),
                pair["router_image"],
                pair["openroad"],
            ),
        )
        self.assertEqual(
            (record["driver_sha256"], record["route_script_sha256"]),
            (
                hashlib.sha256((FLOW / "trial_route.py").read_bytes()).hexdigest(),
                hashlib.sha256((DEVICE / "trial-route.tcl").read_bytes()).hexdigest(),
            ),
        )
        alone, both = record["metal4_only"], record["metal3_and_metal4"]
        self.assertEqual((alone["exits"], both["exits"]), ([46], [42, 46]))
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            views = write_views(
                here / "devices.gds", here / "lef", masks=earlier_selection.mask_path
            )
            layout = stream(here / "devices.gds")
            sealed = sealed_pins(
                layout.cell("dut_isofet_bank"),
                views["dut_isofet_bank"],
            )
            self.assertEqual(len(sealed), 64)
            for name, run, layers in (
                ("alone", alone, (46,)),
                ("both", both, (42, 46)),
            ):
                with self.subTest(layers=layers):
                    with unittest.mock.patch(
                        "specimen_banks.EXITS", {"dut_isofet_bank": layers}
                    ):
                        view = write_views(
                            here / f"{name}.gds", here / f"{name}-lef", exits=True,
                            masks=earlier_selection.mask_path,
                        )["dut_isofet_bank"]
                    with (here / f"{name}.gds").open("rb") as f:
                        digest = hashlib.file_digest(f, "sha256").hexdigest()
                    self.assertEqual(digest, run["specimen_views_sha256"])
                    dropped = view["dummy_dropped_for_exits_nm2"]
                    self.assertEqual(run["dummy_dropped_for_exits_nm2"], dropped)
                    self.assertEqual(
                        run.get("dummy_removed_at_pins_nm2"),
                        view.get("dummy_removed_at_pins_nm2"),
                    )
                    state, removed = self.exits_placement(
                        committed, views["dut_isofet_bank"], view
                    )
                    self.assertEqual(
                        hashlib.sha256(state.encode()).hexdigest(),
                        run["exits_placement_def_sha256"],
                    )
                    self.assertEqual((run["keepouts_removed"], removed), (removed,) * 2)
                    self.assertEqual(
                        (blockages(committed)[0], blockages(state)[0]),
                        (trial["blockages"], run["blockages"]),
                    )
                    before, after = blockages(committed)[1], blockages(state)[1]
                    self.assertEqual(
                        {m for m, r in before.items() if not (r - after[m]).is_empty()},
                        set(dropped),
                    )
                    self.assertEqual(
                        set(run["routed_metal_inside_blockages_nm2"].values()), {0}
                    )
        stripe = [
            [float(v) / 2000 for v in rect]
            for rect in re.findall(
                r"\+ RECT Metal3 \( ([\d-]+) ([\d-]+) \) \( ([\d-]+) ([\d-]+) \)",
                section(committed, "SPECIALNETS")["F2_454"],
            )
        ]
        self.assertEqual(len(stripe), 6)
        for run in (alone, both):
            self.assertEqual(
                {name: row["nets"] for name, row in run["stages_before"].items()},
                {
                    "pad-controls": 257,
                    "oscillators-and-kelvin": 66,
                    "passives": 103,
                    "package": 16,
                },
            )
            for row in run["stages_before"].values():
                self.assertEqual(
                    (row["router_drc_findings"], row["left_open"]), (0, [])
                )
            stage = run["stage"]
            self.assertEqual((stage["nets"], stage["iteration_limit"]), (64, 48))
            self.assertEqual(sorted(stage["routed"] + stage["left_open"]), sealed)
            shorts = [f for f in stage["first_findings"] if f["type"] == "Short"]
            self.assertTrue(shorts)
            for short in shorts:
                self.assertIn("F2_454", short["nets"])
                self.assertEqual(short["layer"], "Metal3")
                x1, y1, x2, y2 = short["box_um"]
                self.assertTrue(
                    any(
                        a <= x1 and x2 <= c and b <= y1 and y2 <= d
                        for a, b, c, d in stripe
                    ),
                    short,
                )
        alone, both = alone["stage"], both["stage"]
        self.assertEqual(
            (
                alone["left_open"],
                alone["router_drc_findings"],
                alone["global_route_overflow_h_v_total"],
            ),
            (["F3_411", "F4_409"], 3, [9, 5, 397]),
        )
        self.assertEqual(
            (
                both["left_open"],
                both["router_drc_findings"],
                both["global_route_overflow_h_v_total"],
            ),
            (["F1_401"], 1, [0, 0, 0]),
        )
        repeated = record["metal3_and_metal4"]["stage_repeated_on_four_threads"]
        volatile = ("threads", "runtime_s")
        self.assertEqual(repeated["threads"], 4)
        self.assertEqual(
            {k: v for k, v in repeated.items() if k not in volatile},
            {k: v for k, v in both.items() if k not in volatile},
        )
        self.assertEqual(
            (pair["stage"]["left_open"], pair["stage"]["router_drc_findings"]), ([], 0)
        )

    def check_isolated_oscillator_view(self, layout, view):
        """The view holds the recorded isolated mask and keeps its original socket."""
        bank = json.loads((ISOLATED / "evidence.json").read_text())
        self.assertEqual(view["source"], ISOLATED.relative_to(ROOT).as_posix() + "/ro_bank.gds.gz")
        self.assertEqual(
            hashlib.sha256(read_gz(ISOLATED / "ro_bank.gds.gz")).hexdigest(),
            bank["gds_sha256"],
        )
        self.assertEqual((view["width_nm"], view["height_nm"]), (310410, 421560))
        self.assertEqual(len(view["pins"]), 22)
        # Its 21 earlier contacts sit where the selector-facing socket had them.
        socket = json.loads((ROOT / "design/bank/ro_bank.socket.json").read_text())
        old = db.Layout()
        old.read(str(ROOT / "design/bank/ro_bank.gds"))
        origin = old.top_cell().bbox().p1
        for pin in socket["pins"]:
            at = [round(pin[k] * 1000) - o for k, o in (("x", origin.x), ("y", origin.y))]
            self.assertEqual(view["pins"][pin["name"]]["center_nm"], at, pin["name"])
        cell = layout.cell("dut_ro_bank")
        leads = db.Region()
        for pin in ("vprog", "vro", "vss", "vsub"):
            window, lead = (db.Box(*view["pins"][pin][k]) for k in ("rect_nm", "lead_nm"))
            self.assertEqual((lead.left, lead.right), (window.left, window.right))
            self.assertEqual((lead.bottom, lead.top), (window.top, view["height_nm"]))
            leads.insert(lead)
        fill = db.Region(cell.begin_shapes_rec(layout.layer(36, 4)))
        self.assertTrue((fill & leads.sized(2000)).is_empty())
        # The recorded cut of the bank's own Metal2 dummy: 128.22 µm².
        self.assertEqual(view["dummy_metal2_removed_nm2"], 128220000)

        def nets(names):
            graph, metal = extract(layout, cell, substrate=True)
            return [
                graph.probe_net(
                    metal[36], db.Point(*view["pins"][name]["center_nm"])
                ).cluster_id
                for name in names
            ]

        # Substrate guard, local return and both positive supplies are separate.
        self.assertEqual(len(set(nets(("vsub", "vss", "vro", "vprog")))), 4)
        top = layout.create_cell("fault_top")
        top.insert(db.CellInstArray(cell.cell_index(), db.Trans()))
        self.assertGreater(remove_ring_isolation(layout, top), 0)
        guard, local = nets(("vsub", "vss"))
        self.assertEqual(guard, local)

    def readback(self, generated):
        """The saved views hold the oscillator bank as cut from `generated`, or from
        the archive when it is None, and refuse that comparison source once one
        polygon outside the lead keepouts is moved."""
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            with unittest.mock.patch.dict(os.environ, {GENERATED: str(generated or "")}):
                self.assertEqual(mask_path(RING), generated or ARCHIVE)
                layout, sources, record = build_views()
            gds = here / "devices.gds"
            write_gds(layout, gds)
            saved = stream(gds)
            view, source = record["dut_ro_bank"], sources["dut_ro_bank"]
            check_placed(saved, "dut_ro_bank", source, view)
            self.assertEqual(view["dummy_metal2_removed_nm2"], 128220000)
            leads = db.Region()
            for pin in LEADS:
                leads.insert(db.Box(*view["pins"][pin]["lead_nm"]))
            keepout = leads.sized(CLEARANCE)
            # Move one drawn Metal3 polygon that the lead cut leaves untouched.
            cell = source.top_cell()
            moved = 0
            for shape in cell.shapes(source.layer(42, 0)).each():
                if (
                    not shape.is_text()
                    and (db.Region(shape.bbox()) & keepout).is_empty()
                ):
                    shape.transform(db.Trans(10, 0))
                    moved += 1
                    break
            self.assertEqual(moved, 1)
            changed = here / "changed.gds"
            write_gds(source, changed)
            with self.assertRaisesRegex(ValueError, "Different physical masks"):
                check_placed(saved, "dut_ro_bank", stream(changed), view)

    def test_placement_comparison_rejects_a_changed_polygon_outside_the_lead_keepouts(
        self,
    ):
        """The readback compares the placed bank with its source, shape for shape,
        from the committed archive and from the generator's stream alike."""
        with tempfile.TemporaryDirectory() as tmp:
            for generated in (None, generated_mask(Path(tmp) / "ro-bank")):
                with self.subTest(generated=generated):
                    self.readback(generated)

    def test_the_carrier_takes_the_generated_oscillator_mask_at_its_recorded_digest(
        self,
    ):
        """`RO_BANK_GDS` names the generator's `ro_bank.gds`; only the recorded digest is the mask."""
        bank = json.loads((ISOLATED / "evidence.json").read_text())
        placement = json.loads((DEVICE / "placement.json").read_text())
        with unittest.mock.patch.dict(os.environ, {GENERATED: ""}):
            self.assertEqual(mask_path(RING), ARCHIVE)
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            built = generated_mask(here / "ro-bank")
            self.assertEqual(
                hashlib.sha256(built.read_bytes()).hexdigest(), bank["gds_sha256"]
            )
            zipped = built.with_name("ro_bank.gds.gz")
            zipped.write_bytes(gzip.compress(built.read_bytes(), mtime=0))
            for supplied in (built, zipped):
                with self.subTest(supplied=supplied.name), unittest.mock.patch.dict(
                    os.environ, {GENERATED: str(supplied)}
                ):
                    self.assertEqual(mask_path(RING), supplied)

            def altered(data):
                data = bytearray(data)
                data[-100] ^= 1
                return bytes(data)

            other = generated_mask(here / "other", altered)
            with unittest.mock.patch.dict(os.environ, {GENERATED: str(other)}):
                with self.assertRaisesRegex(
                    ValueError,
                    re.escape(
                        f"{other} is not the recorded oscillator mask: SHA-256 "
                    )
                    + r"[0-9a-f]{64}, evidence.json holds "
                    + bank["gds_sha256"],
                ):
                    mask_path(RING)

            # The entry point cuts the views from the generated stream alone,
            # and they are the saved placement's views.
            reads = here / "reads.json"
            done = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "verification/stream_reads.py"),
                    str(reads),
                    str(FLOW / "specimen_banks.py"),
                    str(here / "devices.gds"),
                    str(here / "lef"),
                    str(here / "contacts.json"),
                ],
                text=True,
                capture_output=True,
                env={
                    **os.environ,
                    "PYTHONPATH": f"{ROOT}{os.pathsep}{FLOW}",
                    GENERATED: str(built),
                    earlier_selection.ENV: "1",
                },
            )
            self.assertEqual(done.returncode, 0, done.stderr)
            opened = json.loads(reads.read_text())
            self.assertIn(str(built), opened)
            self.assertNotIn(str(ARCHIVE), opened)
            with (here / "devices.gds").open("rb") as f:
                digest = hashlib.file_digest(f, "sha256").hexdigest()
            self.assertEqual(digest, placement["specimen_views_sha256"])
            views = json.loads((here / "contacts.json").read_text())
            self.check_isolated_oscillator_view(
                stream(here / "devices.gds"), views["dut_ro_bank"]
            )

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
        self.assertEqual(
            record["placements_nm"]["dut_ro_bank"], [1870000, 1900000, 2180410, 2321560]
        )
        self.assertEqual(len(design["nets"]["ring_vro"]), 9)
        # Pair 2 carries the local return. Only the guard joins package ground.
        codes = (482, 483, 484, 487, 994, 995, 996, 999)
        self.assertEqual(
            set(design["nets"]["ring_vss"]),
            {("dut_ro_bank", "vss")}
            | {(f"sw_bank_{code // 16:02d}", f"F2_{code}") for code in codes},
        )
        self.assertIn(("dut_ro_bank", "vsub"), design["nets"]["VSS"])
        self.assertNotIn(("dut_ro_bank", "vss"), design["nets"]["VSS"])
        self.assertIn(("dut_ro_bank", "vprog"), design["nets"]["VDD"])
        self.assertEqual(
            [(r["pin"], r["rail"]) for r in record["bias_routes"] if r["instance"] == "dut_ro_bank"],
            [("vprog", "VDD"), ("vsub", "VSS")],
        )
        self.assertEqual(len(record["bias_routes"]), 12)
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
        self.assertEqual(len(design["nets"]["S2_481"]), 2)
        self.assertEqual(record["unassigned_ring_mode_pins"], ["read", "read_b"])
        with self.assertRaisesRegex(ValueError, "Unexpected differences"):
            pins_to_route({}, {})

    def test_native_report_for_the_oscillator_view_is_complete_and_empty(self):
        # The report does not name its input. The view it covers is rebuilt
        # and compared with its source by the routing-view test.
        report = (DEVICE / "oscillator-view-drc.lyrdb").read_text()
        self.assertIn("<top-cell>dut_ro_bank</top-cell>", report)
        names = re.findall(r"<category>\s*<name>([^<]+)</name>", report)
        self.assertEqual(len(names), 763)
        self.assertEqual(len(set(names)), 763)
        self.assertLessEqual({"DM2.3", "M2.2a", "V1.1", "DN.1", "LPW.1_MV"}, set(names))
        self.assertRegex(report, r"<items>\s*</items>")
        self.assertNotIn("<item>", report)

    def test_native_reports_for_the_four_views_cut_at_their_pins_are_complete_and_empty(self):
        # The same deck on each view whose dummy the pin rule cuts back.
        for bank in ("moscap", "isofet", "area-diode", "pres"):
            with self.subTest(bank=bank):
                report = (DEVICE / f"{bank}-view-drc.lyrdb").read_text()
                top = "dut_" + bank.replace("-", "_") + "_bank"
                self.assertIn(f"<top-cell>{top}</top-cell>", report)
                names = re.findall(r"<category>\s*<name>([^<]+)</name>", report)
                self.assertEqual((len(names), len(set(names))), (763, 763))
                self.assertLessEqual({"DM2.3", "DM3.3", "M3.2a", "MT.4"}, set(names))
                self.assertRegex(report, r"<items>\s*</items>")
                self.assertNotIn("<item>", report)

    def test_native_reports_for_the_exit_views_add_only_the_dropped_layers_rules(
        self,
    ):
        committed = (DEVICE / "isofet-view-drc.lyrdb").read_text()
        declared = set(re.findall(r"<category>\s*<name>([^<]+)</name>", committed))
        self.assertEqual(len(declared), 763)
        for report, added in (
            ("isofet-metal4-view-drc.lyrdb", ["M4.4"]),
            ("isofet-exits-view-drc.lyrdb", ["M3.4", "M4.4"]),
            ("isofet-metal2-metal3-view-drc.lyrdb", ["M2.4", "M3.4"]),
        ):
            with self.subTest(report=report):
                text = (DEVICE / report).read_text()
                self.assertIn("<top-cell>dut_isofet_bank</top-cell>", text)
                names = re.findall(r"<category>\s*<name>([^<]+)</name>", text)
                self.assertEqual((len(names), len(set(names))), (763 + len(added),) * 2)
                self.assertEqual(set(names) ^ declared, set(added))
                self.assertEqual(
                    re.findall(r"<item>\s*<tags/>\s*<category>'([^']+)'", text), added
                )
                self.assertEqual(
                    re.findall(
                        r"<cell>dut_isofet_bank</cell>.*?<value>([^<]+)</value>",
                        text,
                        re.S,
                    ),
                    ["polygon: (0,0;0,90.89;121.8,90.89;121.8,0)"] * len(added),
                )

    def test_only_a_declared_grounded_contact_may_share_the_supply_rail(self):
        interface = {
            "addressing": {"bank_shift": 4},
            "codes": {"diode": {"pins": {"445": ["F1_445", "F2_445"]}}},
        }
        components = {
            ("sw_bank_27", "F1_445"): {7},
            ("sw_bank_27", "vss"): {7},
            ("sw_bank_27", "F2_445"): {9},
        }
        with self.assertRaisesRegex(ValueError, "expects sw_bank_27.F1_445"):
            dut_owners(interface, components, {})
        self.assertEqual(
            dut_owners(interface, components, {}, {("sw_bank_27", "F1_445")}),
            {9: {"sw_bank_27.F2_445"}},
        )

    def test_partial_and_complete_oscillator_rails_reject_a_cross_rail_bridge(self):
        design = netlist.read_def(read_gz(DEVICE / "input.def.gz").decode())
        rails = {name: design["nets"][name] for name in ("ring_vro", "ring_vss")}
        interface = bus_interface.load()
        interface["codes"] = {
            code: entry
            for code, entry in interface["codes"].items()
            if entry.get("class") == "ro"
        }

        # One row of Metal2 pads per rail, including the oscillator socket.
        layout = db.Layout()
        top = layout.create_cell("rails")
        metal = top.shapes(layout.layer(36, 0))
        points = {}
        for row, pins in enumerate(rails.values()):
            self.assertEqual(len(pins), 9)
            for col, pin in enumerate(pins):
                point = db.Point(col * 1000, row * 1000)
                metal.insert(db.Box(point, point).enlarged(100))
                points[pin] = point

        def check_components():
            ids = self._ids(layout, top, [(36, (p.x, p.y)) for p in points.values()])
            groups = dict(zip(points, ids))
            bank = {
                pin: {net} for pin, net in groups.items() if pin[0].startswith("sw_bank_")
            }
            owners = dut_owners(interface, bank, rails)
            for pin in bank:
                self.assertIn(".".join(pin), owners[groups[pin]])
            return groups

        # Leave four contacts open on each rail, then finish both routes.
        for y in (0, 1000):
            metal.insert(db.Box(0, y - 100, 4000, y + 100))
        groups = check_components()
        for pins in rails.values():
            self.assertEqual(len({groups[pin] for pin in pins}), 5)
        for y in (0, 1000):
            metal.insert(db.Box(4000, y - 100, 8000, y + 100))
        groups = check_components()
        for pins in rails.values():
            self.assertEqual(len({groups[pin] for pin in pins}), 1)
        self.assertNotEqual(groups["dut_ro_bank", "vro"], groups["dut_ro_bank", "vss"])

        metal.insert(db.Box(3900, 0, 4100, 1000))
        with self.assertRaisesRegex(ValueError, r"found .*F1_482.*F2_482"):
            check_components()

    def test_device_def_starts_from_the_committed_parent_and_keeps_its_blockages(self):
        record = json.loads((DEVICE / "placement.json").read_text())
        parent = read_gz(PARENT / "carrier-input.def.gz")
        staged = json.loads((PARENT / "preparation.json").read_text())
        self.assertEqual(
            hashlib.sha256(parent).hexdigest(), staged["carrier_input_def_sha256"]
        )
        self.assertEqual(
            record["parent_def_sha256"], staged["carrier_input_def_sha256"]
        )
        inherited, before = blockages(parent.decode())
        total, after = blockages(read_gz(DEVICE / "input.def.gz").decode())
        self.assertEqual(inherited, staged["dummy_keepouts"])
        self.assertEqual(record["inherited_dummy_keepouts"], inherited)
        self.assertEqual(total, inherited + record["specimen_dummy_keepouts"])
        self.assertEqual(set(before), set(METALS.values()))
        for metal in METALS.values():
            with self.subTest(metal=metal):
                self.assertFalse(before[metal].is_empty())
                self.assertTrue((before[metal] - after[metal]).is_empty())

    def test_keepouts_are_appended_without_dropping_an_inherited_blockage(self):
        parent = (
            "END COMPONENTS\nBLOCKAGES 2 ;\n"
            "- LAYER Metal1\n  RECT ( 0 0 ) ( 10 10 ) ;\n"
            "- LAYER Metal3\n  RECT ( 20 0 ) ( 30 10 ) ;\n"
            "END BLOCKAGES\nNETS 0 ;\n"
        )
        masters = {"dut_a": {"exterior_keepouts_nm": {"Metal1": [[-2, 0, 0, 4]]}}}
        rows = specimen_keepouts(masters, {"dut_a": db.Box(100, 200, 110, 210)})
        self.assertEqual(
            rows, ["- LAYER Metal1\n  RECT ( 196 400 ) ( 200 408 ) ;"]
        )
        count, blocked = blockages(add_keepouts(parent, rows))
        self.assertEqual(count, 3)
        self.assertEqual(blocked["Metal1"].area(), 100 + 32)
        self.assertEqual(blocked["Metal3"].area(), 100)
        with self.assertRaisesRegex(ValueError, "must be preserved"):
            add_keepouts("NETS 0 ;\n", rows)
        with self.assertRaisesRegex(ValueError, "Unsupported DEF routing blockage"):
            blockages(parent.replace("RECT ( 20 0 )", "RECT ( 20 0 ) ( 5 5 )"))

    def test_dropped_keepouts_leave_the_placement_a_rebuild_without_them_carries(self):
        parent = (
            "END COMPONENTS\nBLOCKAGES 2 ;\n"
            "- LAYER Metal1\n  RECT ( 0 0 ) ( 10 10 ) ;\n"
            "- LAYER Metal3\n  RECT ( 20 0 ) ( 30 10 ) ;\n"
            "END BLOCKAGES\nNETS 0 ;\n"
        )
        masters = {"dut_a": {"exterior_keepouts_nm": {"Metal1": [[-2, 0, 0, 4]]}}}
        rows = specimen_keepouts(masters, {"dut_a": db.Box(100, 200, 110, 210)})
        self.assertEqual(drop_keepouts(add_keepouts(parent, rows), rows), parent)
        with self.assertRaisesRegex(ValueError, "exactly once"):
            drop_keepouts(parent, rows)
        with self.assertRaisesRegex(ValueError, "exactly once"):
            drop_keepouts(add_keepouts(parent, rows + rows), rows)
        with self.assertRaisesRegex(ValueError, "must be preserved"):
            drop_keepouts("NETS 0 ;\n", rows)

    def test_lef_and_def_together_cover_the_placed_fill_clearance_on_every_metal(self):
        record = json.loads((DEVICE / "placement.json").read_text())
        _, parent = blockages(read_gz(PARENT / "carrier-input.def.gz").decode())
        _, blocked = blockages(read_gz(DEVICE / "input.def.gz").decode())
        to_def = db.ICplxTrans(2)
        overhanging = set()
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            write_views(here / "devices.gds", here / "lef", masks=earlier_selection.mask_path)
            layout = stream(here / "devices.gds")
            for name, box in record["placements_nm"].items():
                cell = layout.cell(name)
                lef = lef_obstructions(here / "lef" / (name + ".lef"))
                place = db.Trans(box[0], box[1])
                outline = db.Region(db.Box(*box))
                for number, metal in METALS.items():
                    with self.subTest(bank=name, metal=metal):
                        needed = fill_clearance(cell, number).transformed(place)
                        # The five transistor arrays carry no dummy metal.
                        self.assertEqual(needed.is_empty(), name not in OVERHANGING)
                        macro = lef.get(metal, db.Region()).transformed(place)
                        # A LEF obstruction cannot reach beyond its macro.
                        self.assertTrue((macro - outline).is_empty())
                        beyond = (needed - macro).transformed(to_def)
                        self.assertTrue((beyond - blocked[metal]).is_empty())
                        if name in OVERHANGING:
                            # The parent's blockages alone leave this exposed.
                            self.assertFalse((beyond - parent[metal]).is_empty())
                        if not beyond.is_empty():
                            overhanging.add(name)
        self.assertEqual(overhanging, OVERHANGING)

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


class GeneratedMask(generator.Built):
    """The flow's own `ro_bank.gds` at the carrier's `mask_path`, where the tools are."""

    def test_the_generators_stream_is_taken_only_at_the_recorded_digest(self):
        """A build on the recording platform feeds the carrier; one of another fill
        order, layout-identical, is refused by digest."""
        out, done = self.generate("carrier")
        self.assertEqual(done.returncode, 0, done.stdout)
        built = out / "ro_bank.gds"
        with unittest.mock.patch.dict(os.environ, {GENERATED: str(built)}):
            if hashlib.sha256(built.read_bytes()).hexdigest() == generator.MASK:
                self.assertEqual(mask_path(RING), built)
            else:
                with self.assertRaisesRegex(
                    ValueError, "is not the recorded oscillator mask"
                ):
                    mask_path(RING)


if __name__ == "__main__":
    unittest.main()
