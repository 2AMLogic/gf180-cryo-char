"""Check the oscillator Kelvin paths, their routed enable nets, the start-up bench and the readback."""

import copy
import csv
import gzip
import json
import re
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
import measure_ring_kelvin  # noqa: E402
import driven_controls  # noqa: E402
import specimen_banks  # noqa: E402
from assemble import digest, stream  # noqa: E402
from check_packing import measure, minimum_enclosure_area
from check_ring_controls import ARCHIVE, STAGE, check_controls, control_faults, nets, refusal, run
from check_ring_return import check_paths, cut, extract_selectors, model_controls, strap_control
from driven_controls import CONTROL_NETS, MASTERS, asbuilt, canon, die_rc, port_node  # noqa: E402
from layout import klt
from layout.gds import write_gds
from layout.selection import switch_banks
from measure_ring_kelvin import (ALLOCATION, CODES, FAULTS, RECORD, accept, accept_driven, bank_pin,
                                 check_bodies, check_levels, check_tracking, compare, driven_bank_pin,
                                 driven_pin, placed_bank, selector_pin)

WHERE = FLOW / "isolated-ring"
PARENT = json.loads((FLOW / "device-carrier/package-power.json").read_text())
DECODER = json.loads(STAGE.read_text())
BANK_RECORD = json.loads(RECORD.read_text())
CONTROLS = ["ben", "ben_b", *(f"men{i:02d}" for i in range(16)), *(f"men_b{i:02d}" for i in range(16))]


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
        layout, _, _ = specimen_banks.build_views()
        pdk = Path("/pdk/gf180mcuD")
        pins = [*(f"en_{code}" for code in CODES), *(f"ro_clk_{code}" for code in CODES),
                "read", "read_b", "vro", "vss", "vsub", "vprog"]
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            gds = write_gds(layout, work / "carrier.gds")
            with (mock.patch.object(measure_ring_kelvin, "extract_selectors", return_value=({}, {})),
                  mock.patch.object(klt, "extract", side_effect=ExtractionReached) as extract,
                  self.assertRaises(ExtractionReached)):
                measure_ring_kelvin.extract(gds, pdk, work)
            extract.assert_called_once_with(work / "bank.gds", bank, work / (bank + ".spi"),
                                            pdk=pdk, pins=pins, cwd=switch_banks.HERE)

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

    def test_simulator_failure_reports_the_exit_status(self):
        with tempfile.TemporaryDirectory() as scratch:
            simulator = Path(scratch) / "ngspice"
            simulator.write_text("#!/bin/sh\nexit 1\n")
            simulator.chmod(0o755)
            with self.assertRaisesRegex(ValueError, "ngspice ended with status 1 for 482"):
                measure_ring_kelvin.simulate(["* test deck"], Path(scratch) / "run", str(simulator),
                                             {"s2": "v(S2)"}, stop=1e-6, code=482)

    def test_simulator_cpu_limit_reports_an_unfinished_run(self):
        for signal_name in ("XCPU", "KILL"):
            with self.subTest(signal=signal_name), tempfile.TemporaryDirectory() as scratch:
                simulator = Path(scratch) / "ngspice"
                simulator.write_text(f"#!/bin/sh\nkill -s {signal_name} $$\n")
                simulator.chmod(0o755)
                result = measure_ring_kelvin.simulate(["* test deck"], Path(scratch) / "run", str(simulator),
                                                      {"s2": "v(S2)"}, stop=1e-6, code=482)
                reason = f"unfinished after {measure_ring_kelvin.CPU_SECONDS} CPU-seconds"
                self.assertEqual(result, (None, None, reason))


class OscillatorKelvinPaths(unittest.TestCase):
    def test_selector_and_strap_extractions_use_the_schematic_pin_order(self):
        layout = db.Layout()
        layout.read(str(switch_banks.GDS))
        name = "sw_bank_30"
        pins = measure_ring_kelvin.pins(switch_banks.REFERENCE, name)
        pdk = Path("/pdk/gf180mcuD")
        for check, stem in ((extract_selectors, name), (strap_control, "strapped")):
            with self.subTest(check=check.__name__), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                with (mock.patch.object(klt, "extract", side_effect=ExtractionReached) as extract,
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

    def test_intact_selectors_check_pin_aliases_and_device_count_and_cannot_prove_a_short(self):
        layout = stream(switch_banks.GDS)
        extracted = {"nets": [], "devices": []}

        def matched_report(path, name, pins, reference, codes=(0,)):
            sizes = {"pins": len(pins), "nets": len(pins), "devices": 0}
            return {
                "status": "match",
                "counts": {row: dict.fromkeys(("layout", "reference", "matched"), n) for row, n in sizes.items()},
                "net_correspondence": [{"layout": pin + "|alias", "reference": pin, "pin": True} for pin in pins],
            }

        with (tempfile.TemporaryDirectory() as tmp,
              mock.patch.object(klt, "extract", return_value=extracted),
              mock.patch.object(switch_banks, "lvs", side_effect=matched_report) as lvs):
            work = Path(tmp)
            pdk = work / "gf180mcuD"
            _, counts = extract_selectors(layout, work, pdk)
            self.assertEqual(set(counts), {30, 62})
            with self.assertRaisesRegex(ValueError, "expected an LVS mismatch"):
                strap_control(layout, work, pdk)
            self.assertEqual(lvs.call_args.kwargs["codes"], (0, 3))

            extracted["devices"].append({})
            with self.assertRaisesRegex(ValueError, r"rows \['devices'\]"):
                extract_selectors(layout, work, pdk)
            with self.assertRaisesRegex(ValueError, "expected an LVS mismatch"):
                strap_control(layout, work, pdk)

    def test_strap_requires_complete_lvs_evidence_for_the_force_to_sense_short(self):
        layout = stream(switch_banks.GDS)
        saved = record("return-paths.json")
        intact = saved["selector_lvs"]["30"]
        counts = copy.deepcopy(intact)
        counts["nets"].update(layout=39, matched=34)
        counts["pins"]["layout"] = 35
        counts["devices"]["matched"] = 54
        finding = {"category": "net.merged", "severity": "error", "net": {"reference": "S1"}}
        extracted = {"devices": [{}] * 56, "nets": [{}] * 39, "merged_net_labels": [{"labels": ["F1", "S1"]}]}
        pins = next(line.split()[2:] for line in switch_banks.REFERENCE.read_text().splitlines()
                    if line.startswith(".subckt sw_bank_30 "))
        pairs = [{"layout": pin, "reference": pin.upper(), "pin": True} for pin in pins
                 if pin not in {"F1", "S1", "ben", "ben_b", "vdd", "vss"}]
        pairs.extend({"layout": bus + "_B30", "reference": bus + "_B30", "pin": False}
                     for bus in ("F1", "S1", "F2", "S2"))
        report = {
            "status": "mismatch",
            "counts": counts,
            "mismatches": [finding],
            "net_correspondence": pairs,
        }
        with (tempfile.TemporaryDirectory() as tmp,
              mock.patch.object(klt, "extract", return_value=extracted),
              mock.patch.object(switch_banks, "lvs", return_value=report) as lvs):
            work = Path(tmp)
            pdk = work / "gf180mcuD"
            self.assertEqual(strap_control(layout, work, pdk), saved["refused_controls"]["strapped_master"])
            for field, broken in (
                ("match missing correspondence", {"status": "match", "counts": intact}),
                ("missing nets", report | {"counts": {k: v for k, v in counts.items() if k != "nets"}}),
                ("missing matched side", report | {"counts": counts | {"nets": {"layout": 39, "reference": 40}}}),
                ("missing correspondence", {k: v for k, v in report.items() if k != "net_correspondence"}),
                ("truncated correspondence", report | {"net_correspondence": report["net_correspondence"][:-1]}),
                ("intact counts", report | {"counts": intact}),
                ("different merged pin", report | {"mismatches": [finding | {"net": {"reference": "F2"}}]}),
            ):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    lvs.return_value = broken
                    strap_control(layout, work, pdk)

            lvs.return_value = report
            extracted["merged_net_labels"] = [{"labels": ["F1", "F2"]}]
            with self.assertRaisesRegex(ValueError, "F1–S1 merge"):
                strap_control(layout, work, pdk)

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


SMALL_SPEF = """*SPEF "ieee 1481-1999"
*C_UNIT 1 PF
*R_UNIT 1 OHM

*NAME_MAP
*1 ctrl
*2 sw_bank_30
*3 bank_enable[30]
*4 bank_enable_b[30]
*5 another_net
*9 another_master

*D_NET *3 0.5
*CONN
*I *1:bank_enable[30] O *D cryo_char_ctrl
*I *2:ben I *D sw_bank_30
*CAP
1 *2:ben 0.01
2 *3:7 0.02
3 *2:ben *2:ben_b 0.03
4 *3:7 *5:9 0.04
5 *3:8 0
*RES
1 *1:bank_enable[30] *3:7 10
2 *3:7 *3:8 20
3 *3:8 *2:ben 30
*END

*D_NET *4 0.6
*CONN
*I *1:bank_enable_b[30] O *D cryo_char_ctrl
*I *2:ben_b I *D sw_bank_30
*CAP
1 *2:ben_b 0.05
2 *2:ben_b *2:ben 0.03
*RES
1 *1:bank_enable_b[30] *2:ben_b 5
*END

*D_NET *5 0.1
*CONN
*I *9:x I *D another_master
*CAP
1 *5:9 0.1
*RES
*END
"""


class DrivenSelectorControls(unittest.TestCase):
    """The controller's outputs through the decoder stage's extracted wiring, and the bench that drives them."""

    def wiring(self):
        text = gzip.decompress((WHERE / "driven-controls.spef.gz").read_bytes()).decode()
        alias = {("ctrl", net): port_node(net) for net in CONTROL_NETS}
        return text, die_rc(text, CONTROL_NETS, alias)

    def test_a_small_extraction_becomes_resistances_and_capacitances(self):
        alias = {("ctrl", "bank_enable[30]"): "be30", ("ctrl", "bank_enable_b[30]"): "beb30"}
        rc = die_rc(SMALL_SPEF, ["bank_enable[30]", "bank_enable_b[30]"], alias)
        # The controller's port is aliased to its own node; the selector pin keeps one. The
        # coupling the two nets list twice is kept once, and the one to another net is grounded.
        self.assertEqual(rc["cards"], [
            "Rw3_1 be30 n3_7 10", "Rw3_2 n3_7 n3_8 20", "Rw3_3 n3_8 t2_ben 30",
            "Cw3_1 t2_ben 0 0.01p", "Cw3_2 n3_7 0 0.02p",
            "Rw4_1 beb30 t2_ben_b 5", "Cw4_1 t2_ben_b 0 0.05p",
            "Cw_c0 t2_ben t2_ben_b 0.03p", "Cw_f0 n3_7 0 0.04p"])
        self.assertEqual(rc["terminals"], {
            ("ctrl", "bank_enable[30]"): ("be30", "bank_enable[30]"),
            ("sw_bank_30", "ben"): ("t2_ben", "bank_enable[30]"),
            ("ctrl", "bank_enable_b[30]"): ("beb30", "bank_enable_b[30]"),
            ("sw_bank_30", "ben_b"): ("t2_ben_b", "bank_enable_b[30]")})
        self.assertEqual(rc["nets"]["bank_enable[30]"], {
            "index": 3, "capacitance_pf": 0.5, "resistance_segments": 3, "ground_capacitances": 2,
            "couplings_kept": 1, "couplings_to_other_nets": 1})
        alone = die_rc(SMALL_SPEF, ["bank_enable[30]"], alias)
        self.assertEqual([c for c in alone["cards"] if c.startswith("Cw_")],
                         ["Cw_f0 n3_7 0 0.04p", "Cw_f1 t2_ben 0 0.03p"])
        with self.assertRaisesRegex(ValueError, "The die extraction has no member_enable\\[2\\] net"):
            die_rc(SMALL_SPEF, ["member_enable[2]"], alias)
        with self.assertRaisesRegex(ValueError, "Expected nominal OpenRCX pF and ohm units"):
            die_rc(SMALL_SPEF.replace("*C_UNIT 1 PF", "*C_UNIT 1 FF"), ["bank_enable[30]"], alias)

    def test_control_wiring_derives_from_the_committed_extraction(self):
        saved = record("driven-kelvin.json")["control_rc"]
        self.assertEqual(digest(WHERE / "driven-controls.spef.gz"), saved["spef_sha256"])
        text, rc = self.wiring()
        self.assertEqual(rc["nets"], saved["nets"])
        self.assertEqual(len(rc["cards"]), saved["cards"])
        self.assertEqual(len(rc["nets"]), 36)
        self.assertEqual((saved["openroad"], saved["design"]), ("26Q3-1510-g6cb3f2b704", "cryo_grid_trial"))
        # Every control pin of the two masters is a terminal of the net the netlist check named.
        routed = record("routed-controls.json")["controls"]
        for code, row in routed.items():
            master = f"sw_bank_{int(code) // 16}"
            for pin, net in row.items():
                self.assertEqual(rc["terminals"][master, pin][1], net, f"{master}.{pin}")
                self.assertEqual(rc["terminals"]["ctrl", net][1], net)
        shared = [len([m for m in range(16) if rc["terminals"].get((master, f"men{m:02d}"))]) for master in MASTERS]
        self.assertEqual(shared, [6, 4])
        for (master, pin), (node, net) in rc["terminals"].items():
            if pin.startswith("men"):
                self.assertEqual(net, f"member_enable{'_b' if '_b' in pin else ''}[{int(pin[-2:])}]")
                self.assertEqual(rc["terminals"]["ctrl", net][1], net)
        self.assertEqual(rc["terminals"]["ctrl", "bank_enable[30]"], ("be30", "bank_enable[30]"))
        self.assertEqual(rc["terminals"]["sw_bank_62", "ben"][1], "bank_enable[62]")
        # A wire of about a millimetre: hundreds of ohms and half a picofarad for one bank enable.
        self.assertGreater(rc["nets"]["bank_enable[30]"]["resistance_segments"], 10)
        self.assertTrue(0.3 < rc["nets"]["bank_enable[30]"]["capacitance_pf"] < 1)
        self.assertTrue(1 < rc["nets"]["member_enable[2]"]["capacitance_pf"] < 3)

    def test_asbuilt_netlist_and_port_nodes(self):
        saved = record("driven-kelvin.json")["controller"]
        ports, instances = asbuilt(driven_controls.ASBUILT.read_text())
        self.assertEqual((len(ports), len(instances), len({c for c, _, _ in instances})), (192, 690, 55))
        self.assertEqual((saved["instances"], saved["cells"], saved["nets"]), (690, 55, 701))
        self.assertEqual(saved["netlist_sha256"], digest(driven_controls.ASBUILT))
        self.assertEqual(saved["macro_spef_sha256"], digest(driven_controls.MACRO_SPEF))
        for net, node in (("bank_enable[30]", "be30"), ("bank_enable_b[62]", "beb62"),
                          ("member_enable[2]", "me02"), ("member_enable_b[7]", "meb07"),
                          ("ring_enable[5]", "re5"), ("ro_clk[3]", "roc3"), ("addr[9]", "a9"), ("clk", "clk")):
            self.assertEqual(port_node(net), node)
        self.assertEqual(canon("\\ring[4].count [9]"), "ring[4].count[9]")
        driver = [pins for cell, name, pins in instances if pins.get("Q") == "bank_enable[30]"]
        self.assertEqual(len(driver), 1)
        self.assertEqual(driver[0]["CLK"], "clknet_3_5__leaf_clk")
        complement = [pins for _, _, pins in instances if pins.get("ZN") == "bank_enable_b[30]"]
        self.assertEqual(complement, [{"I": "bank_enable[30]", "ZN": "bank_enable_b[30]"}])
        # A clock-tree dummy load leaves its output unconnected.
        self.assertIn({"I": "clknet_3_0__leaf_clk"}, [pins for _, name, pins in instances if name == "clkload0"])

    def test_driven_pins_join_the_masters_and_the_bank_to_the_wiring(self):
        terminals = self.wiring()[1]["terminals"]
        for pin in ("ben", "ben_b", "men02", "men_b07"):
            self.assertEqual(driven_pin(terminals, 30, pin), terminals["sw_bank_30", pin][0])
            self.assertEqual(driven_pin(terminals, 62, pin), terminals["sw_bank_62", pin][0])
        self.assertEqual([driven_pin(terminals, 30, p) for p in ("vdd", "vss", "F1", "F1_482", "F2_483", "F1_480")],
                         ["vc", "0", "F1", "local_vro", "local_vss", "unused_30_F1_480"])
        self.assertEqual(driven_pin(terminals, 30, "S2", direct=True), "direct_30_S2")
        # The ring enables and clocks reach the controller; the ideal bench holds both at zero.
        self.assertEqual([driven_bank_pin(p) for p in ("en_482", "en_999", "ro_clk_487", "vro", "vsub", "vprog")],
                         ["re0", "re7", "roc3", "local_vro", "0", "vc"])
        self.assertEqual([bank_pin(p) for p in ("en_482", "ro_clk_487")], ["0", "ro_clk_487"])
        self.assertEqual(selector_pin(30, 482, "ben", sequenced=True), "selection")

    def test_driven_record_is_accepted_and_refuses_each_altered_reading(self):
        saved = record("driven-kelvin.json")
        self.assertEqual((saved["carrier_sha256"], saved["def_sha256"]), (DECODER["gds_sha256"], DECODER["def_sha256"]))
        self.assertEqual(saved["bank_gds_sha256"], BANK_RECORD["gds_sha256"])
        self.assertEqual(saved["selector_lvs"], record("return-paths.json")["selector_lvs"])
        self.assertEqual(saved["allocation_a"], 100e-9)
        self.assertEqual(saved["return_conductor"], {"net": "ring_vss", "ring_vro": 9, "ring_vss": 9})
        self.assertEqual(saved["loads"]["selector_masters"], ["sw_bank_30", "sw_bank_62"])
        selected = saved["driven"]["selected"]
        accept_driven(selected)
        self.assertEqual(saved["driven"]["not_settled"], {})
        self.assertEqual(saved["numerical_tolerance"]["settling_tolerance_a"], 0.5e-9)
        ideal = record("kelvin-injection.json")["startup"]["select_then_bias"]["selected"]
        for code, rows in selected.items():
            for driven, level in zip(rows["phases"], ideal[code]):
                for pin in ("force_high_a", "force_return_a"):
                    self.assertLess(abs(driven[pin] - level[pin]), ALLOCATION, f"{code} {pin}")
                self.assertLess(abs(driven["sense_return_error_v"] - level["sense_return_error_v"]), 1e-6)
                self.assertLess(abs(driven["dut_voltage_v"] - level["dut_voltage_v"]), 1e-3)
        altered = copy.deepcopy(selected)
        altered["482"]["phases"][0]["levels_v"]["sw_bank_30_ben"] = 0.0
        with self.assertRaisesRegex(ValueError, r"Address 482: sw_bank_30 ben at 0\.000 V, not the selected level"):
            accept_driven(altered)
        altered = copy.deepcopy(selected)
        altered["994"]["phases"][0]["levels_v"]["sw_bank_30_ben"] = 3.3
        with self.assertRaisesRegex(ValueError, r"Address 994: sw_bank_30 ben at 3\.300 V, not the unselected level"):
            accept_driven(altered)
        altered = copy.deepcopy(selected)
        altered["483"]["phases"][0]["levels_v"]["sw_bank_30_men_b03"] = 2.0
        with self.assertRaisesRegex(ValueError, r"Address 483: sw_bank_30 men_b03 at 2\.000 V, not the unselected level"):
            accept_driven(altered)
        altered = copy.deepcopy(selected)
        altered["487"]["phases"][0]["levels_v"]["ready"] = 0.1
        with self.assertRaisesRegex(ValueError, "Address 487: READY stays low"):
            accept_driven(altered)
        altered = copy.deepcopy(selected)
        altered["999"]["phases"][0]["levels_v"]["ring_enable_sum"] = 3.3
        with self.assertRaisesRegex(ValueError, "Address 999: a ring enable is high"):
            accept_driven(altered)
        altered = copy.deepcopy(selected)
        altered["484"]["phases"][1]["force_return_a"] += 3e-8
        with self.assertRaisesRegex(ValueError, r"Address 484 force_return_a misses the injected current by [23]\.\d+e-08 A"):
            accept_driven(altered)
        altered = copy.deepcopy(selected)
        for row in altered["484"]["direct"]:
            row["force_return_a"] -= 2 * ALLOCATION
        with self.assertRaisesRegex(ValueError, r"Address 484 return_difference_a is 2\.00\de-07 A, over the 100 nA allocation"):
            accept_driven(altered)
        with self.assertRaisesRegex(ValueError, "Expected all eight oscillator addresses"):
            accept_driven({code: rows for code, rows in selected.items() if code != "482"})

    def test_each_open_control_route_is_flagged_as_recorded(self):
        saved = record("driven-kelvin.json")["refused_opens"]
        self.assertEqual(tuple(saved), tuple(name for name, *_ in FAULTS))
        _, rc = self.wiring()
        for name, net, terminal, code in FAULTS:
            node, _ = rc["terminals"][terminal]
            index = rc["nets"][net]["index"]
            cut = {card for card in rc["cards"] if card.split()[0].startswith(f"Rw{index}_") and node in card.split()[1:3]}
            self.assertEqual(saved[name]["resistors_removed"], len(cut))
            self.assertGreaterEqual(len(cut), 1)
            self.assertEqual(saved[name]["address"], code)
            self.assertIsNone(saved[name]["simulation"])
            self.assertRegex(saved[name]["selection"], rf"Address {code}: sw_bank_30 {terminal[1]} at [-\d.]+ V, not the selected level")
            self.assertRegex(saved[name]["current"], rf"Address {code} sense_high_error_v is -\d\.\d+e-0\d V")

    def test_selection_reaches_each_master_after_the_selecting_clock_edge(self):
        selected = record("driven-kelvin.json")["driven"]["selected"]
        for code, row in selected.items():
            bank, member = divmod(int(code), 16)
            other = 62 if bank == 30 else 30
            delays = row["selection"]["delays_from_selecting_edge_s"]
            self.assertAlmostEqual(row["selection"]["timing_s"]["t_select_edge"], 0.8005e-6, places=13)
            # Every control pin of both masters stands at its selected or unselected level.
            levels = row["selection"]["levels_v"]
            gates = {master: sorted({s["control"] for s in switches}) for master, switches in committed_models().items()}
            for master, gates_ in gates.items():
                here = master == bank
                for gate in gates_:
                    complement = "ben_b" if gate == "ben" else gate.replace("men", "men_b")
                    selected = gate == f"men{member:02d}" or gate == "ben" and here
                    for pin, high in ((gate, selected), (complement, not selected)):
                        v = levels[f"sw_bank_{master}_{pin}"]
                        if high:
                            self.assertGreater(v, 0.9 * 3.3, f"{code} sw_bank_{master} {pin}")
                        else:
                            self.assertLess(v, 0.1 * 3.3, f"{code} sw_bank_{master} {pin}")
            # The wire adds its delay to the controller's output; each complement follows its enable.
            self.assertLess(delays["t_bank_enable"], delays[f"t_sw_bank_{bank}_ben"])
            self.assertLess(delays["t_member_enable"], delays[f"t_sw_bank_{bank}_men{member:02d}"])
            self.assertLess(delays[f"t_sw_bank_{bank}_ben"], delays[f"t_sw_bank_{bank}_ben_b"])
            self.assertLess(delays[f"t_sw_bank_{bank}_men{member:02d}"], delays[f"t_sw_bank_{bank}_men_b{member:02d}"])
            # Every control has settled long before the fixture bias begins to rise at 1.2 µs.
            for pin, delay in delays.items():
                self.assertTrue(0 < delay < 0.4e-6, f"{code} {pin}")
            self.assertLess(abs(delays[f"t_sw_bank_{bank}_men{member:02d}"] - delays[f"t_sw_bank_{other}_men{member:02d}"]), 5e-9)
            # The other bank's enable never moves, so it has no crossing to time.
            self.assertNotIn(f"t_sw_bank_{other}_ben", row["selection"]["timing_s"])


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
