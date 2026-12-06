"""The array trial of issue #330: its driver, script and record."""

import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
from array_trial import (
    COLUMN,
    COVERED,
    DETAILED,
    FIXED,
    GLOBAL,
    ITERATIONS,
    OPEN,
    STAGES,
    binned,
    collected,
    one_build,
    place_of,
    read_run,
    region_of,
    regions,
)
from trial_route import digest, router_input

DEVICE = FLOW / "device-carrier"
IMAGE = "openroad/orfs@sha256:bb7f31697fb8466ab61852fc796376cc16d9df38f762ccb733218b8a5e55824b"
BUILD = "26Q3-1510-g6cb3f2b704"
MIMS = {
    "spec_452": [1787.0, 3575.8, 2073.8, 3705.8],
    "spec_453": [1787.0, 3419.8, 2073.8, 3549.8],
    "spec_454": [490.0, 3419.8, 1767.0, 4456.0],
    "spec_455": [2096.0, 3419.8, 3376.8, 4459.8],
}
NETS = {"array-nnative": 120, "array-nthick": 168, "array-pthick": 224, "array-nthin": 240, "array-pthin": 288}
OVERFLOW = {
    "array-nnative": [9, 3, 1543],
    "array-nthick": [9, 3, 1754],
    "array-pthick": [18, 1, 4257],
    "array-nthin": [15, 5, 3285],
    "array-pthin": [0, 0, 0],
}
ENDS = {
    "array-nnative": {OPEN: 24, COVERED: 96, COLUMN: 0},
    "array-nthick": {OPEN: 0, COVERED: 117, COLUMN: 51},
    "array-pthick": {OPEN: 100, COVERED: 0, COLUMN: 124},
    "array-nthin": {OPEN: 3, COVERED: 93, COLUMN: 144},
    "array-pthin": {OPEN: 224, COVERED: 0, COLUMN: 64},
}
REGION_NAMES = [
    "south of the MIM band",
    "west of spec_454",
    "under spec_454",
    "corridor between spec_454 and spec_452",
    "under spec_452 and spec_453",
    "channel between spec_453 and spec_455",
    "north of spec_452, to spec_455",
    "under spec_455",
    "east of spec_455",
    "above the band, below the selector banks",
    "selector banks",
    "north of the selector banks",
]
# A stand-in floorplan in the shape of the carrier, in micrometres: two large
# specimens with a corridor between them, two small ones in the corridor's south
# end, and banks in the corridor and in two rows above the band, the lower one
# with its contacts under the upper one.
PLAN = {
    "mim": {
        "spec_452": [20.0, 30.0, 40.0, 32.0],
        "spec_453": [20.0, 24.0, 40.0, 26.0],
        "spec_454": [4.0, 24.0, 18.0, 80.0],
        "spec_455": [42.0, 24.0, 90.0, 80.0],
    },
    "banks": {
        "sw_bank_00": [20.0, 60.0, 22.0, 70.0],
        "sw_bank_01": [20.0, 40.0, 22.0, 50.0],
        "sw_bank_02": [30.0, 90.0, 60.0, 96.0],
        "sw_bank_03": [30.0, 84.0, 60.0, 90.0],
    },
    "band": [0.0, 24.0, 0.0, 80.0],
    "selector_top": 96.0,
    "die": [100.0, 100.0],
}


def row(stage, mode, **changes):
    """A run's row as the record keeps it, with the fields the checks read."""
    base = {
        "stage": stage,
        "mode": mode,
        "nets": NETS[stage],
        "openroad": BUILD,
    }
    return {**base, **changes}


class ArrayTrial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((DEVICE / "array-trial.json").read_text())
        cls.repaired = json.loads((DEVICE / "decoder-antenna.json").read_text())
        cls.trial = {
            stage["stage"]: stage
            for stage in json.loads((DEVICE / "trial-routing.json").read_text())["stages"]
        }

    def test_the_record_is_bound_to_the_repaired_carrier_and_the_committed_drivers(self):
        record = self.record
        self.assertEqual(
            (record["schema"], record["parent_def_sha256"], record["parent_gds_sha256"]),
            (
                "gf180-cryo-char.flow/carrier-array-trial/1",
                self.repaired["def_sha256"],
                self.repaired["gds_sha256"],
            ),
        )
        self.assertEqual((record["blockages"], record["fixed_nets"]), (6255, FIXED))
        self.assertEqual(
            (
                record["driver_sha256"],
                record["route_script_sha256"],
                record["trial_driver_sha256"],
            ),
            tuple(
                digest(path)
                for path in (FLOW / "trial_route.py", DEVICE / "trial-route.tcl", FLOW / "array_trial.py")
            ),
        )
        self.assertEqual((record["router_image"], record["openroad"]), (IMAGE, BUILD))
        first = json.loads((DEVICE / "decoder-first-trial.json").read_text())
        exits = json.loads((DEVICE / "isofet-exits-carrier.json").read_text())
        self.assertEqual(
            record["lef_sha256"],
            {"mim.lef": first["lef_sha256"]["mim.lef"], "dut_isofet_bank.lef": exits["exit_lef_sha256"]},
        )
        self.assertEqual(record["stage_order"], list(STAGES))

    def test_the_floorplan_is_the_committed_placement(self):
        record = self.record
        plan = record["floorplan_um"]
        self.assertEqual(plan["mim"], MIMS)
        self.assertEqual(plan["band"], [0.0, 3419.8, 0.0, 4459.8])
        self.assertEqual(plan["die"], [3932.0, 5122.0])
        self.assertEqual(plan["selector_top"], max(bank[3] for bank in plan["banks"].values()))
        placed = json.loads((DEVICE / "placement.json").read_text())["placements_nm"]
        self.assertEqual(len(plan["banks"]), 29)
        self.assertEqual([name for name, _ in record["regions_um"]], REGION_NAMES)
        for name, box in plan["banks"].items():
            with self.subTest(bank=name):
                self.assertEqual(box[0] < box[2] < plan["die"][0], True)
                self.assertLess(box[3], plan["die"][1])
        arrays = {name: box for name, box in placed.items() if name.startswith("dut_array_")}
        self.assertEqual(len(arrays), 5)
        for name, (x0, _, x1, y1) in arrays.items():
            with self.subTest(array=name):
                self.assertLessEqual(y1 / 1000, plan["band"][1])
                self.assertGreater(x0 / 1000, plan["mim"]["spec_454"][0])
                self.assertLess(x1 / 1000, plan["mim"]["spec_455"][2])

    def test_every_stage_runs_alone_on_the_parent_with_the_committed_driver(self):
        stages = self.record["stages"]
        self.assertEqual(
            {place: sum(ends[place] for ends in ENDS.values()) for place in (OPEN, COVERED, COLUMN)},
            {OPEN: 351, COVERED: 306, COLUMN: 383},
        )
        for stage in STAGES:
            runs = stages[stage]
            with self.subTest(stage=stage):
                self.assertIn(GLOBAL, runs)
                self.assertEqual(tuple(runs), tuple(mode for mode in (DETAILED, GLOBAL) if mode in runs))
                for mode, run in runs.items():
                    self.assertEqual(
                        (
                            run["stage"],
                            run["mode"],
                            run["nets"],
                            run["fixed_nets_before"],
                            run["threads"],
                            run["iteration_limit"],
                            run["openroad"],
                            run["detailed_routed"],
                        ),
                        (stage, mode, NETS[stage], FIXED, 2, ITERATIONS, BUILD, mode == DETAILED),
                    )
                    self.assertEqual(run["nets"], self.trial[stage]["nets"])
                    self.assertEqual(run["ends"]["nets"], ENDS[stage])
                    self.assertEqual(sum(run["ends"]["nets"].values()), run["nets"])
                    self.assertEqual(sum(bank["nets"] for bank in run["ends"]["banks"].values()), run["nets"])
                    for bank, facts in run["ends"]["banks"].items():
                        self.assertIn(facts["place"], (OPEN, COVERED, COLUMN))
                        self.assertEqual(facts["at_um"], self.record["floorplan_um"]["banks"][bank][:2])
                        self.assertEqual(ENDS[stage][facts["place"]] >= facts["nets"], True)
                    if mode == GLOBAL:
                        self.assertNotIn("detail_findings_by_region", run)
                        self.assertNotIn("routed", run)
                if DETAILED in runs:
                    self.assertEqual(runs[DETAILED]["router_input_sha256"], runs[GLOBAL]["router_input_sha256"])
                    self.assertEqual(runs[DETAILED]["ends"], runs[GLOBAL]["ends"])

    def test_the_global_route_leaves_four_stages_in_overflow_and_names_where(self):
        for stage in STAGES:
            run = self.record["stages"][stage][GLOBAL]
            with self.subTest(stage=stage):
                self.assertEqual(run["global_route_overflow_h_v_total"], OVERFLOW[stage])
                table = run["global_route_congestion"]
                self.assertEqual(tuple(table), ("Metal1", "Metal2", "Metal3", "Metal4", "Metal5"))
                self.assertEqual(
                    [sum(metal[key] for metal in table.values()) for key in ("max_h", "max_v", "total")],
                    OVERFLOW[stage],
                )
                self.assertEqual(table["Metal1"]["total"], 0)
                if sum(OVERFLOW[stage]):
                    spots = run["global_route_hot_spots"]
                    for spot in spots.values():
                        self.assertGreaterEqual(spot["congestion"], spot["findings"])
                    self.assertLessEqual(
                        sum(spot["findings"] for spot in spots.values()), OVERFLOW[stage][2]
                    )
                    for name in spots:
                        self.assertIn(name, REGION_NAMES)
                else:
                    self.assertNotIn("global_route_hot_spots", run)

    def test_the_detailed_control_does_not_close_the_stage_at_the_cap(self):
        ran = [stage for stage, modes in self.record["stages"].items() if DETAILED in modes]
        self.assertEqual(ran, ["array-nnative"])
        run = self.record["stages"]["array-nnative"][DETAILED]
        self.assertEqual(
            (
                len(run["routed"]),
                len(run["left_open"]),
                run["router_drc_findings"],
                run["detailed_route_iterations"],
            ),
            (80, 40, 267, ITERATIONS),
        )
        self.assertEqual(
            run["findings_by_type_and_layer"],
            {
                "Metal Spacing Metal1": 12,
                "Metal Spacing Metal2": 14,
                "Metal Spacing Metal3": 20,
                "Metal Spacing Metal4": 3,
                "Metal Spacing Metal5": 6,
                "Short Metal1": 116,
                "Short Metal2": 31,
                "Short Metal3": 61,
                "Short Metal4": 2,
                "Short Metal5": 2,
            },
        )
        self.assertEqual(
            {name: region["findings"] for name, region in run["detail_findings_by_region"].items()},
            {
                "west of spec_454": 109,
                "channel between spec_453 and spec_455": 68,
                "north of spec_452, to spec_455": 32,
                "selector banks": 28,
                "south of the MIM band": 25,
                "above the band, below the selector banks": 5,
            },
        )
        self.assertEqual(
            run["left_open_by_bank"], {"sw_bank_22": 13, "sw_bank_23": 18, "sw_bank_24": 8, "sw_bank_25": 1}
        )
        self.assertEqual(
            [
                sum(bank["nets"] for bank in run["ends"]["banks"].values() if bank["place"] == place)
                for place in (OPEN, COVERED, COLUMN)
            ],
            [24, 96, 0],
        )
        committed = self.trial["array-nnative"]
        self.assertEqual(
            (len(committed["routed"]), len(committed["left_open"]), committed["iteration_limit"]),
            (81, 39, 16),
        )

    def test_the_detailed_control_is_read_as_the_committed_driver_reads_it(self):
        for stage, runs in self.record["stages"].items():
            if DETAILED not in runs:
                continue
            run = runs[DETAILED]
            with self.subTest(stage=stage):
                self.assertLessEqual(run["detailed_route_iterations"], run["iteration_limit"])
                self.assertEqual(len(run["routed"]) + len(run["left_open"]), run["nets"])
                self.assertEqual(sum(run["left_open_by_bank"].values()), len(run["left_open"]))
                self.assertEqual(set(run["left_open_by_bank"]), set(run["ends"]["banks"]))
                self.assertEqual(run["router_drc_findings"], sum(run["findings_by_type_and_layer"].values()))
                self.assertEqual(
                    run["router_drc_findings"],
                    sum(region["findings"] for region in run["detail_findings_by_region"].values()),
                )
                self.assertTrue(run["left_open"])
                self.assertEqual(len(run["first_findings"]), 12)
                for finding in run["first_findings"]:
                    self.assertTrue(set(finding["nets"]) & set(run["routed"] + run["left_open"]))

    def test_the_places_of_a_contact_are_read_from_the_floorplan(self):
        self.assertEqual(place_of("sw_bank_00", 21.0, PLAN), COLUMN)
        self.assertEqual(place_of("sw_bank_01", 21.0, PLAN), COLUMN)
        self.assertEqual(place_of("sw_bank_02", 31.0, PLAN), OPEN)
        self.assertEqual(place_of("sw_bank_03", 31.0, PLAN), COVERED)
        self.assertEqual(place_of("sw_bank_03", 61.0, PLAN), OPEN)
        touching = {**PLAN, "banks": {**PLAN["banks"], "sw_bank_03": [30.0, 84.0, 60.0, 89.0]}}
        self.assertEqual(place_of("sw_bank_03", 31.0, touching), COVERED)
        row = {**PLAN, "banks": {**PLAN["banks"], "sw_bank_02": [30.0, 95.0, 60.0, 101.0]}}
        self.assertEqual(place_of("sw_bank_03", 31.0, row), COVERED)
        apart = {**PLAN, "banks": {**PLAN["banks"], "sw_bank_02": [30.0, 95.5, 60.0, 101.5]}}
        self.assertEqual(place_of("sw_bank_03", 31.0, apart), OPEN)

    def test_the_regions_are_the_first_rectangle_a_report_lies_in(self):
        table = regions(PLAN)
        self.assertEqual([name for name, _ in table], REGION_NAMES)
        for point, name in (
            ((10.0, 10.0), "south of the MIM band"),
            ((2.0, 50.0), "west of spec_454"),
            ((10.0, 50.0), "under spec_454"),
            ((19.0, 60.0), "corridor between spec_454 and spec_452"),
            ((30.0, 28.0), "under spec_452 and spec_453"),
            ((41.0, 28.0), "channel between spec_453 and spec_455"),
            ((41.0, 60.0), "north of spec_452, to spec_455"),
            ((60.0, 50.0), "under spec_455"),
            ((95.0, 50.0), "east of spec_455"),
            ((50.0, 82.0), "above the band, below the selector banks"),
            ((50.0, 86.0), "selector banks"),
            ((50.0, 98.0), "north of the selector banks"),
        ):
            with self.subTest(point=point):
                x, y = point
                self.assertEqual(region_of([x, y, x, y], table), name)
        self.assertEqual(region_of([-1.0, -1.0, -1.0, -1.0], table), "off the die")
        boxes = [
            {"box_um": [30.0, 84.5, 31.0, 85.5]},
            {"box_um": [30.0, 84.5, 31.0, 85.5]},
            {"box_um": [95.0, 50.0, 96.0, 51.0]},
        ]
        self.assertEqual(
            binned(boxes, table, [3, 4, 1]),
            {
                "selector banks": {"findings": 2, "congestion": 7},
                "east of spec_455": {"findings": 1, "congestion": 1},
            },
        )
        self.assertEqual(
            binned(boxes[:1], table), {"selector banks": {"findings": 1, "congestion": 1}}
        )

    def test_a_stage_is_kept_only_with_runs_that_agree(self):
        runs = [row("array-nnative", DETAILED), row("array-nnative", GLOBAL)]
        self.assertEqual(collected(runs), {DETAILED: runs[0], GLOBAL: runs[1]})
        self.assertEqual(collected(runs[:1]), {DETAILED: runs[0]})
        with self.assertRaisesRegex(ValueError, "No run of the stage"):
            collected([])
        with self.assertRaisesRegex(ValueError, "Two detailed runs of one stage"):
            collected([runs[0], row("array-nnative", DETAILED)])
        with self.assertRaisesRegex(ValueError, "not given the same nets"):
            collected([runs[0], row("array-nnative", GLOBAL, nets=119)])
        self.assertEqual(one_build({"array-nnative": {DETAILED: runs[0]}}), BUILD)
        with self.assertRaisesRegex(ValueError, "more than one OpenROAD build"):
            one_build(
                {
                    "array-nnative": {DETAILED: runs[0]},
                    "array-nthin": {GLOBAL: row("array-nthin", GLOBAL, openroad="26Q3-0000")},
                }
            )

    def test_a_run_is_refused_that_read_another_input_or_did_not_finish(self):
        subset = "NETS 1 ;\nEND NETS\n"
        with tempfile.TemporaryDirectory() as scratch:
            out = Path(scratch)
            with self.assertRaisesRegex(ValueError, "saved no router input"):
                read_run("", "array-nnative", out, None, None, subset=subset, new=["F1_361"])
            (out / "input.def").write_text(subset + "\n")
            with self.assertRaisesRegex(ValueError, "router input is not the one prepared"):
                read_run("", "array-nnative", out, None, None, subset=subset, new=["F1_361"])
            (out / "input.def").write_text(subset)
            with self.assertRaisesRegex(ValueError, "left no run.json and route.log"):
                read_run("", "array-nnative", out, None, None, subset=subset, new=["F1_361"])
            (out / "run.json").write_text('{"nets": 2, "global_only": true}')
            (out / "route.log").write_text("OpenROAD " + BUILD + "\n")
            with self.assertRaisesRegex(ValueError, "another set of nets"):
                read_run("", "array-nnative", out, None, None, subset=subset, new=["F1_361"])


@unittest.skipUnless(
    os.environ.get("ARRAY_TRIAL_PARENT") and os.environ.get("CARRIER_LEFS") and os.environ.get("PDK_ROOT"),
    "needs the repaired carrier, the exit LEFs and the PDK",
)
class ArrayTrialOnTheCarrier(unittest.TestCase):
    def test_the_committed_driver_prepares_the_inputs_the_runs_read(self):
        parent = Path(os.environ["ARRAY_TRIAL_PARENT"])
        lefs = Path(os.environ["CARRIER_LEFS"])
        tech = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
        record = json.loads((DEVICE / "array-trial.json").read_text())
        self.assertEqual(digest(parent / "candidate.def"), record["parent_def_sha256"])
        text = (parent / "candidate.def").read_text()
        for stage in STAGES:
            with self.subTest(stage=stage):
                subset, new = router_input(text, stage, lefs, tech)
                self.assertEqual(len(new), NETS[stage])
                prepared = hashlib.sha256(subset.encode()).hexdigest()
                self.assertEqual(record["stages"][stage][GLOBAL]["router_input_sha256"], prepared)
                if DETAILED in record["stages"][stage]:
                    self.assertEqual(record["stages"][stage][DETAILED]["router_input_sha256"], prepared)


if __name__ == "__main__":
    unittest.main()
