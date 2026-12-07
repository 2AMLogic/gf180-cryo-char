"""Check the oscillator Kelvin paths, their routed enable nets, the start-up bench and the readback."""

import copy
import csv
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
import measure_ring_kelvin  # noqa: E402
import specimen_banks  # noqa: E402
from assemble import stream  # noqa: E402
from check_packing import measure, minimum_enclosure_area
from check_ring_controls import ARCHIVE, STAGE, check_controls, control_faults, nets, refusal, run
from check_ring_return import check_paths, cut, model_controls
from layout.gds import write_gds
from layout.selection import switch_banks
from measure_ring_kelvin import CODES, RECORD, accept, check_bodies, placed_bank, selector_pin

WHERE = FLOW / "isolated-ring"
PARENT = json.loads((FLOW / "device-carrier/package-power.json").read_text())
DECODER = json.loads(STAGE.read_text())
BANK_RECORD = json.loads(RECORD.read_text())
CONTROLS = ["ben", "ben_b", *(f"men{i:02d}" for i in range(16)), *(f"men_b{i:02d}" for i in range(16))]


def record(name):
    return json.loads((WHERE / name).read_text())


def committed_models():
    """The two selector masters of the oscillator addresses, from the committed model."""
    switches = json.loads(switch_banks.MODEL.read_text())["switches"]
    models = {}
    for bank in sorted({code // 16 for code in CODES}):
        own = [s for s in switches
               if s["control"] == f"ben{bank}" or f"_B{bank}" in s["a"] + s["b"]]
        models[bank] = [{**s, "control": "ben" if s["control"] == f"ben{bank}" else s["control"]}
                        for s in own]
    return models


class CarrierKelvinStartup(unittest.TestCase):
    def test_only_the_addressed_complementary_gates_switch(self):
        # The member enables are routed as one net to the same pin of both banks, so the
        # addressed member (and its complement) takes the same level on both; only the
        # bank enable selects a bank.
        for code in CODES:
            for bank in (30, 62):
                for pin in ["ben", *(f"men{i:02d}" for i in range(16))]:
                    if pin == "ben":
                        selected = bank == code // 16
                    else:
                        selected = pin == f"men{code % 16:02d}"
                    complement = "ben_b" if pin == "ben" else pin.replace("men", "men_b")
                    self.assertEqual(selector_pin(bank, code, pin, sequenced=True),
                                     "selection" if selected else "0")
                    self.assertEqual(selector_pin(bank, code, complement, sequenced=True),
                                     "selection_b" if selected else "vc")

    def test_shared_member_nets_agree_on_both_banks_and_bank_enables_stay_independent(self):
        for code in CODES:
            for sequenced in (False, True):
                for i in range(16):
                    for pin in (f"men{i:02d}", f"men_b{i:02d}"):
                        self.assertEqual(selector_pin(30, code, pin, sequenced=sequenced),
                                         selector_pin(62, code, pin, sequenced=sequenced),
                                         f"{pin} differs between banks at address {code}")
            # The unaddressed bank's member pin follows the shared net, never a tie-off.
            other = 62 if code // 16 == 30 else 30
            member = f"men{code % 16:02d}"
            self.assertEqual(selector_pin(other, code, member, sequenced=True), "selection")
            self.assertEqual(selector_pin(other, code, member.replace("men", "men_b"),
                                          sequenced=True), "selection_b")
            # The bank enable still selects only the addressed bank.
            self.assertEqual(selector_pin(other, code, "ben", sequenced=True), "0")
            self.assertEqual(selector_pin(other, code, "ben_b", sequenced=True), "vc")
            self.assertEqual(selector_pin(code // 16, code, "ben", sequenced=True), "selection")

    def test_records_describe_the_parent_stream(self):
        self.assertEqual(record("return-paths.json")["gds_sha256"], PARENT["gds_sha256"])
        antenna = record("antenna.json")["package_power_stream"]
        self.assertEqual((antenna["gds_sha256"], antenna["def_sha256"]),
                         (PARENT["gds_sha256"], PARENT["def_sha256"]))
        superseded = record("superseded.json")
        self.assertEqual(superseded["current_stream"]["gds_sha256"], PARENT["gds_sha256"])
        self.assertEqual(superseded["current_stream"]["def_sha256"], PARENT["def_sha256"])
        # The oscillator pickups are the parent probe's record, not this directory's.
        pickups = PARENT["physical_interfaces"]["oscillator_return"]["bank_pickups"]
        self.assertEqual((pickups["intact"]["local_pickups"], pickups["intact"]["substrate_pickups"]),
                         (1188, 4208))
        self.assertEqual(PARENT["physical_interfaces"]["oscillator_supply"]["terminals"],
                         {"ring_vro": 9, "ring_vss": 9})

    def test_bench_record_describes_the_decoder_stream_and_the_committed_bank(self):
        saved = record("kelvin-injection.json")
        # The member enables the bench's wiring stands for are routed in the decoder stage, so
        # the bench reads that stage's stream. Its oscillator supply and return equal the parent's.
        self.assertEqual(saved["carrier_sha256"], DECODER["gds_sha256"])
        self.assertEqual(DECODER["physical_interfaces"]["oscillator_supply"],
                         PARENT["physical_interfaces"]["oscillator_supply"])
        self.assertEqual(record("routed-controls.json")["gds_sha256"], saved["carrier_sha256"])
        self.assertEqual(saved["bank_gds_sha256"], BANK_RECORD["gds_sha256"])
        # The two masters extract as they did on the parent stream.
        self.assertEqual(saved["selector_lvs"], record("return-paths.json")["selector_lvs"])
        self.assertEqual(saved["selector_controls"],
                         "ideal complementary levels; member enables shared by both selector "
                         "banks, bank enables per bank")
        self.assertRegex(saved["ngspice"], r"^ngspice-\d+$")
        self.assertTrue(saved["klayout_tools"])

    def test_bench_switches_the_pins_the_routed_enable_nets_reach(self):
        for code, row in record("routed-controls.json")["controls"].items():
            bank_pins = {"ben", "ben_b"}
            member_pins = {f"men{int(code) % 16:02d}", f"men_b{int(code) % 16:02d}"}
            self.assertEqual(set(row), bank_pins | member_pins)
            for bank in (30, 62):
                switched = {pin for pin in CONTROLS
                            if selector_pin(bank, int(code), pin, sequenced=True).startswith("selection")}
                # A member net reaches the same pin of both masters; a bank enable, its own.
                self.assertEqual(switched, set(row) if bank == int(code) // 16 else member_pins,
                                 f"bank {bank} at address {code}")

    def test_earlier_bench_record_is_kept_whole(self):
        kept = record("superseded.json")["records"]["kelvin-injection.json"]
        # The file as committed at dfcd76a, measured with the unaddressed bank's member pins
        # tied off, on the parent stream, with ngspice-46.
        self.assertEqual(kept["superseded_sha256"],
                         "092eaeca15f9bd852bd24641a5838809dfb0a46f29f6f97175d8e56b436746b0")
        self.assertEqual(kept["superseded_carrier_sha256"], PARENT["gds_sha256"])
        earlier = kept["superseded"]
        self.assertEqual(earlier["carrier_sha256"], PARENT["gds_sha256"])
        accept(earlier["startup"]["select_then_bias"]["selected"])
        for mode in ("simultaneous_ramp", "select_then_bias"):
            self.assertEqual([len(rows) for rows in earlier["startup"][mode]["selected"].values()], [3] * 8)
        for code in (994, 995, 996, 999):
            row = earlier["startup"]["simultaneous_ramp"]["selected"][str(code)][0]
            self.assertEqual((round(row["dut_voltage_v"], 5), round(row["force_return_a"] * 1e6, 2)),
                             (0.81505, 61.35))

    def test_sequenced_start_is_accepted_and_the_simultaneous_ramp_is_refused(self):
        saved = record("kelvin-injection.json")
        sequenced = saved["startup"]["select_then_bias"]
        accept(sequenced["selected"])
        self.assertEqual(sequenced["not_settled"], {})
        ramp = saved["startup"]["simultaneous_ramp"]
        with self.assertRaisesRegex(ValueError, r"Address 994 settles at 0\.81486 V, not the 1\.4 V fixture bias"):
            accept(ramp["selected"])
        for code in (994, 996, 999):
            row = ramp["selected"][str(code)][0]
            self.assertLess(row["dut_voltage_v"], 0.82)
            self.assertGreater(row["force_return_a"], 60e-6)
        # In this order ngspice-47 gives up on 995 at 1.88 µs, with the bank already in that state.
        self.assertEqual(ramp["not_settled"], {
            "995": "tran aborted: Timestep too small; time = 1.88061e-06, timestep = 7.5e-20: "
                   "cause unrecorded."})
        self.assertIsNone(ramp["selected"]["995"])
        with self.assertRaisesRegex(ValueError, "Address 995 did not settle"):
            accept({**sequenced["selected"], "995": None})
        for code in (482, 483, 484, 487):
            accept({**sequenced["selected"], str(code): ramp["selected"][str(code)]})

    def test_acceptance_refuses_each_altered_reading(self):
        sequenced = record("kelvin-injection.json")["startup"]["select_then_bias"]["selected"]
        for field, change, message in (
            ("force_return_a", 1e-9, "Address 483 force_return_a misses the injected current by 9.085e-10 A"),
            ("force_high_a", -1e-9, "Address 483 force_high_a misses the injected current by -1.105e-09 A"),
            ("sense_high_error_v", 1e-6, "Address 483 sense_high_error_v is 1.032e-06 V"),
            ("sense_return_error_v", -1e-6, "Address 483 sense_return_error_v is -8.499e-07 V"),
        ):
            altered = copy.deepcopy(sequenced)
            altered["483"][1][field] += change
            with self.assertRaisesRegex(ValueError, message):
                accept(altered)
        missing = {code: rows for code, rows in sequenced.items() if code != "999"}
        with self.assertRaisesRegex(ValueError, "Expected all eight oscillator addresses"):
            accept(missing)
        short = copy.deepcopy(sequenced)
        short["482"].pop()
        with self.assertRaisesRegex(ValueError, "Address 482 lacks the 0, \\+1 and -1 µA phases"):
            accept(short)

    def test_bench_refuses_an_extraction_with_bodies_on_the_guard(self):
        counts = {}
        for master in json.loads(RECORD.read_text())["body_connections"].values():
            for key, n in master.items():
                counts[key] = counts.get(key, 0) + n
        self.assertEqual(counts, {"nfet_vss": 1208, "pfet_vro": 1176, "pfet_vprog": 16})

        def devices(by_rail):
            return [{"class": key.split("_")[0], "nets": {"b": key.split("_")[1]}}
                    for key, n in by_rail.items() for _ in range(n)]

        check_bodies(devices(counts))
        # Observed from the suite's own extractor on the parent stream.
        moved = {"nfet_vss": 316, "nfet_vsub": 892, "pfet_vprog": 16, "pfet_vro": 1176}
        with self.assertRaisesRegex(
            ValueError,
            r"Extracted bank bodies \{'nfet_vss': 316, 'nfet_vsub': 892, 'pfet_vprog': 16, "
            r"'pfet_vro': 1176\} differ from the bank record \{'nfet_vss': 1208, "
            r"'pfet_vprog': 16, 'pfet_vro': 1176\}",
        ):
            check_bodies(devices(moved))


class BenchInputs(unittest.TestCase):
    """What the bench reads off a stream: one cell per view, and the committed bank."""

    def test_cut_writes_the_named_cell_with_its_children_and_no_other(self):
        with tempfile.TemporaryDirectory() as scratch:
            layout = db.Layout()
            layout.dbu = 0.001
            top = layout.create_cell("chip_top")
            leaf = layout.create_cell("sw_tg")
            leaf.shapes(layout.layer(36, 0)).insert(db.Box(0, 0, 100, 100))
            bank = layout.create_cell("dut_ro_bank")
            bank.shapes(layout.layer(34, 0)).insert(db.Text("vro", 50, 50))
            bank.insert(db.CellInstArray(leaf.cell_index(), db.Trans(10, 10)))
            selector = layout.create_cell("sw_bank_30")
            selector.insert(db.CellInstArray(leaf.cell_index(), db.Trans(20, 20)))
            for cell in (bank, selector):
                top.insert(db.CellInstArray(cell.cell_index(), db.Trans()))
            view = cut(layout, "dut_ro_bank", Path(scratch) / "bank.gds")
            saved = db.Layout()
            saved.read(str(view))
            self.assertEqual([cell.name for cell in saved.top_cells()], ["dut_ro_bank"])
            self.assertEqual(saved.cell("dut_ro_bank").child_cells(), 1)
            self.assertIsNotNone(saved.cell("sw_tg"))
            self.assertIsNone(saved.cell("sw_bank_30"))
            self.assertIsNone(saved.cell("chip_top"))

    def test_placed_bank_accepts_the_placement_view_and_refuses_another(self):
        views, _, _ = specimen_banks.build_views()
        with tempfile.TemporaryDirectory() as scratch:
            saved = stream(write_gds(views, Path(scratch) / "views.gds"))
            self.assertEqual(placed_bank(saved), BANK_RECORD["gds_sha256"])
            extra = saved.dup()
            extra.cell("ro_bank").shapes(extra.layer(36, 0)).insert(db.Box(1000, 1000, 2000, 2000))
            with self.assertRaisesRegex(ValueError, "Different physical masks for ro_bank / ro_bank"):
                placed_bank(extra)
            leadless = saved.dup()
            leadless.cell("dut_ro_bank").shapes(leadless.layer(36, 0)).clear()
            with self.assertRaisesRegex(ValueError, "Unexpected serialized hierarchy in dut_ro_bank"):
                placed_bank(leadless)
            missing = saved.dup()
            missing.delete_cell(missing.cell("dut_ro_bank").cell_index())
            with self.assertRaisesRegex(ValueError, "The stream has no dut_ro_bank cell"):
                placed_bank(missing)

    def test_bench_refuses_another_simulator_before_it_reads_the_stream(self):
        with tempfile.TemporaryDirectory() as scratch:
            other = Path(scratch) / "ngspice"
            other.write_text('#!/bin/sh\necho "** ngspice-46 : Circuit level simulation program"\n')
            other.chmod(0o755)
            with self.assertRaisesRegex(ValueError,
                                        "The recorded start-up bench uses ngspice-47, not ngspice-46"):
                measure_ring_kelvin.run(Path(scratch) / "absent.gds", Path(scratch), Path(scratch), str(other), 1)


class OscillatorKelvinPaths(unittest.TestCase):
    def test_committed_selector_model_gives_the_recorded_paths(self):
        models = committed_models()
        self.assertEqual({bank: len(s) for bank, s in models.items()}, {30: 28, 62: 20})
        saved = record("return-paths.json")
        self.assertEqual(check_paths(models), saved["kelvin"])
        self.assertEqual(saved["kelvin"]["independent_branch_removals"], 32)
        self.assertEqual({bank: counts["devices"]["matched"] for bank, counts in saved["selector_lvs"].items()},
                         {"30": 56, "62": 40})

    def test_each_switch_fault_is_refused_as_recorded(self):
        saved = record("return-paths.json")["refused_controls"]
        observed = model_controls(committed_models())
        self.assertEqual(observed, saved["switch_list"])
        self.assertEqual(sorted(observed.values()), [
            "Disabled oscillator 482 reaches a measurement bus",
            "Expected two transmission gates between F1 and ring_vro at 482",
            "Opening 482 F1 also compromised its Kelvin partner",
            "Shorted oscillator supply at 482",
        ])
        self.assertRegex(saved["strapped_master"]["lvs"], r"^LVS mismatch \{'nets': \{'layout': 39, 'reference': 40")

    def test_a_sound_model_is_not_reported_as_a_refused_control(self):
        models = committed_models()
        from check_ring_return import refusal
        with self.assertRaisesRegex(ValueError, "A faulty selector passed the Kelvin path check"):
            refusal(check_paths, models)


class RoutedSelectorControls(unittest.TestCase):
    """The decoder stage's routed enable nets, tied to the masters whose gates the path check closed."""

    def test_every_address_is_selected_by_four_enable_nets_routed_to_its_master(self):
        saved = record("routed-controls.json")
        decoder = json.loads(STAGE.read_text())
        self.assertEqual(run(ARCHIVE, STAGE), saved)
        self.assertEqual((saved["routes_sha256"], saved["def_sha256"], saved["gds_sha256"]),
                         (decoder["routes_sha256"], decoder["def_sha256"], decoder["gds_sha256"]))
        self.assertEqual(saved["nets"], 582)
        models = committed_models()
        self.assertEqual(sorted(map(int, saved["controls"])), sorted(CODES))
        for code, row in saved["controls"].items():
            bank, member = divmod(int(code), 16)
            gates = {s["control"] for s in models[bank]}
            # The pins the nets reach are the gates of the switches the path check closed, both polarities.
            self.assertEqual(set(row), {"ben", "ben_b", f"men{member:02d}", f"men_b{member:02d}"})
            self.assertLessEqual({"ben", f"men{member:02d}"}, gates)
        self.assertEqual(saved["controls"]["482"], {
            "ben": "bank_enable[30]", "ben_b": "bank_enable_b[30]",
            "men02": "member_enable[2]", "men_b02": "member_enable_b[2]"})
        self.assertEqual(saved["controls"]["999"]["ben"], "bank_enable[62]")
        # The masters and the return conductor are the parent stream's on the decoder stage too.
        self.assertEqual(decoder["physical_interfaces"]["oscillator_supply"],
                         PARENT["physical_interfaces"]["oscillator_supply"])
        self.assertEqual(decoder["physical_interfaces"]["oscillator_return"],
                         PARENT["physical_interfaces"]["oscillator_return"])

    def test_each_netlist_fault_is_refused_as_recorded(self):
        saved = record("routed-controls.json")["refused_controls"]
        self.assertEqual(control_faults(gzip.decompress(ARCHIVE.read_bytes()).decode()), saved)
        self.assertEqual(sorted(saved.values()), [
            "bank_enable_b[62] carries no route for address 994",
            "member_enable[2] does not leave the controller for address 482",
            "member_enable[3] does not reach sw_bank_30.men03 for address 483",
            "member_enable[7] does not reach sw_bank_30.men07 for address 487",
        ])

    def test_a_sound_netlist_is_not_reported_as_a_refused_control(self):
        found = nets(gzip.decompress(ARCHIVE.read_bytes()).decode())
        self.assertEqual(check_controls(found), record("routed-controls.json")["controls"])
        with self.assertRaisesRegex(ValueError, "A faulty netlist passed the routed-controls check"):
            refusal(check_controls, found)

    def test_another_archive_is_refused(self):
        with tempfile.TemporaryDirectory() as scratch:
            other = Path(scratch) / ARCHIVE.name
            other.write_bytes(ARCHIVE.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "Decoder route archive .* is not the recorded 54924d9f6031f779"):
                run(other, STAGE)


class AntennaRecord(unittest.TestCase):
    def test_the_run_is_recorded_as_failing_on_one_net(self):
        saved = record("antenna.json")
        for stream in ("package_power_stream", "passive_bank_stream"):
            run = saved[stream]
            self.assertEqual((run["status"], run["categories"], run["markers"]),
                             ("fail", 24, {"ANT.16_i_ANT.4": 13}))
            self.assertEqual(len(run["locations"]), 13)
            self.assertEqual({net for m in run["locations"] for net in m["nets"]}, {"F1_424"})
            self.assertEqual(sum(1 for m in run["locations"] if m["nets"]), 3)
        self.assertEqual(saved["passive_bank_stream"]["gds_sha256"], PARENT["parent_gds_sha256"])
        self.assertEqual(saved["passive_bank_stream"]["locations"],
                         saved["package_power_stream"]["locations"])


class SupersededPacking(unittest.TestCase):
    def test_packing_record_describes_the_superseded_stream_only(self):
        superseded = record("superseded.json")
        packing = record("packing.json")
        self.assertEqual(packing["carrier_gds_sha256"], superseded["superseded_stream"]["gds_sha256"])
        self.assertNotEqual(packing["carrier_gds_sha256"], PARENT["gds_sha256"])
        with (WHERE / "packed-footprints.csv").open() as f:
            rows = {row["id"]: row for row in csv.DictReader(f)}
        self.assertEqual(len(rows), 45)
        # The file carries the LEF outline of the bank. The parent draws it 350 nm narrower.
        left, bottom, right, top = json.loads(
            (FLOW / "device-carrier/placement.json").read_text())["placements_nm"]["dut_ro_bank"]
        bank = rows["dut_ro_bank"]
        self.assertEqual((int(bank["width_nm"]), int(bank["height_nm"])), (right - left, top - bottom))
        self.assertEqual((right - left, top - bottom), (310410, 421560))
        self.assertEqual(superseded["records"]["packing.json"]["refusal_on_current_stream"],
                         "Incorrect or duplicated placed footprint dut_ro_bank")

    def test_checker_refuses_a_footprint_that_is_not_the_drawn_one(self):
        import tempfile
        with tempfile.TemporaryDirectory() as scratch:
            layout = db.Layout()
            layout.dbu = 0.001
            top = layout.create_cell("chip_top")
            names = ["cryo_char_ctrl", *(f"sw_bank_{i:02d}" for i in range(44))]
            lines = ["id,x_nm,y_nm,width_nm,height_nm"]
            for i, name in enumerate(names):
                cell = layout.create_cell(name)
                cell.shapes(layout.layer(36, 0)).insert(db.Box(0, 0, 10000, 10000))
                top.insert(db.CellInstArray(cell.cell_index(), db.Trans(db.Point(30000 * i, 0))))
                lines.append(f"{name},{14000 * i},0,10000,10000")
            gds = Path(scratch) / "die.gds"
            layout.write(str(gds))
            good = Path(scratch) / "good.csv"
            good.write_text("\n".join(lines) + "\n")
            result = measure(gds, good, 4000)
            self.assertEqual((result["macros"], result["minimum_gap_nm"]), (45, 4000))
            with self.assertRaisesRegex(ValueError, "Minimum rectilinear clearance is 4000 nm"):
                measure(gds, good, 4001)
            with self.assertRaisesRegex(ValueError, "Clearance must be nonnegative"):
                measure(gds, good, -1)
            wide = Path(scratch) / "wide.csv"
            wide.write_text("\n".join(lines).replace("sw_bank_07,112000,0,10000", "sw_bank_07,112000,0,10350") + "\n")
            with self.assertRaisesRegex(ValueError, "Incorrect or duplicated placed footprint sw_bank_07"):
                measure(gds, wide, 4000)

    def test_enclosure_bound_is_met_by_an_exact_packing_and_never_exceeds_one(self):
        def box(w, h):
            return db.Box(0, 0, w, h)

        # One block needs exactly its own area.
        self.assertEqual(minimum_enclosure_area([box(7, 3)], 2), 21)
        # Four 10 x 10 blocks at clearance 2 fit a 22 x 22 square; the bound is below it.
        bound = minimum_enclosure_area([box(10, 10)] * 4, 2)
        self.assertLessEqual(bound, 22 * 22)
        # (W + 2)(H + 2) >= 4 * 144 with W >= 10 gives W * H >= 10 * 46.
        self.assertEqual(bound, 460)
        # Without clearance the bound is the summed area when it exceeds the largest block.
        self.assertEqual(minimum_enclosure_area([box(10, 10)] * 4, 0), 400)


if __name__ == "__main__":
    unittest.main()
