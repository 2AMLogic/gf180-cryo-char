"""Check the oscillator Kelvin paths, the start-up bench and their recorded readback."""

import copy
import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
import check_ring_return
import measure_ring_kelvin
from check_packing import measure, minimum_enclosure_area
from check_ring_return import check_paths, model_controls
from layout import klt
from layout.gds import save_options
from layout.selection import route, switch_banks
from measure_ring_kelvin import CODES, RECORD, accept, check_bodies, selector_pin

WHERE = FLOW / "isolated-ring"
PARENT = json.loads((FLOW / "device-carrier/package-power.json").read_text())


class ExtractionReached(Exception):
    """Stop a carrier replay at the shared extraction call, before LVS or simulation."""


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
    def test_bank_extraction_preserves_the_bench_pin_order(self):
        bank = measure_ring_kelvin.BANK
        layout = db.Layout()
        layout.create_cell(bank)
        pdk = Path("/pdk/gf180mcuD")
        pins = [*(f"en_{code}" for code in CODES), *(f"ro_clk_{code}" for code in CODES),
                "read", "read_b", "vro", "vss", "vsub", "vprog"]
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            gds = work / "carrier.gds"
            layout.write(str(gds))
            # The stacked base already lacks the carrier scripts' route.options helper.
            with (mock.patch.object(route, "options", save_options, create=True),
                  mock.patch.object(measure_ring_kelvin, "extract_selectors"),
                  mock.patch.object(klt, "extract", side_effect=ExtractionReached) as extract,
                  self.assertRaises(ExtractionReached)):
                measure_ring_kelvin.run(gds, pdk, work, "ngspice", 1)
            extract.assert_called_once_with(work / "bank.gds", bank, work / (bank + ".spi"),
                                            pdk=pdk, pins=pins, cwd=switch_banks.HERE)

    def test_only_the_addressed_complementary_gates_switch(self):
        for code in CODES:
            for bank in (30, 62):
                for pin in ["ben", *(f"men{i:02d}" for i in range(16))]:
                    selected = bank == code // 16 and (pin == "ben" or pin == f"men{code % 16:02d}")
                    complement = "ben_b" if pin == "ben" else pin.replace("men", "men_b")
                    self.assertEqual(selector_pin(bank, code, pin, sequenced=True),
                                     "selection" if selected else "0")
                    self.assertEqual(selector_pin(bank, code, complement, sequenced=True),
                                     "selection_b" if selected else "vc")

    def test_records_describe_the_parent_stream(self):
        self.assertEqual(record("kelvin-injection.json")["carrier_sha256"], PARENT["gds_sha256"])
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

    def test_sequenced_start_is_accepted_and_the_simultaneous_ramp_is_refused(self):
        startup = record("kelvin-injection.json")["startup"]
        sequenced = startup["select_then_bias"]["selected"]
        accept(sequenced)
        with self.assertRaisesRegex(ValueError, r"Address 994 settles at 0\.81505 V, not the 1\.4 V fixture bias"):
            accept(startup["simultaneous_ramp"]["selected"])
        for code in (994, 995, 996, 999):
            row = startup["simultaneous_ramp"]["selected"][str(code)][0]
            self.assertLess(row["dut_voltage_v"], 0.82)
            self.assertGreater(row["force_return_a"], 60e-6)
        for code in (482, 483, 484, 487):
            accept({**sequenced, str(code): startup["simultaneous_ramp"]["selected"][str(code)]})

    def test_acceptance_refuses_each_altered_reading(self):
        sequenced = record("kelvin-injection.json")["startup"]["select_then_bias"]["selected"]
        for field, change, message in (
            ("force_return_a", 1e-9, "Address 483 force_return_a misses the injected current by 9.086e-10 A"),
            ("force_high_a", -1e-9, "Address 483 force_high_a misses the injected current by -1.104e-09 A"),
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


class OscillatorKelvinPaths(unittest.TestCase):
    def test_selector_and_strap_extractions_use_the_schematic_pin_order(self):
        layout = db.Layout()
        layout.read(str(switch_banks.GDS))
        name = "sw_bank_30"
        pins = measure_ring_kelvin.pins(switch_banks.REFERENCE, name)
        pdk = Path("/pdk/gf180mcuD")
        for check, stem in ((check_ring_return.extract_selectors, name),
                            (check_ring_return.strap_control, "strapped")):
            with self.subTest(check=check.__name__), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                with (mock.patch.object(route, "options", save_options, create=True),
                      mock.patch.object(klt, "extract", side_effect=ExtractionReached) as extract,
                      self.assertRaises(ExtractionReached)):
                    check(layout, work, pdk)
                extract.assert_called_once_with(work / (stem + ".gds"), name, work / (stem + ".spi"),
                                                pdk=pdk, pins=pins, cwd=switch_banks.HERE)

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
