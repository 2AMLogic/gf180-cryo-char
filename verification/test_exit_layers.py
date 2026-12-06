"""The exit-layer order trial of issue #330: its placements, drivers, script and record."""

import gzip
import hashlib
import json
from pathlib import Path
import sys
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
from decoder_first import BEFORE, CLOSED, ORDER
from exit_layers import AGAIN, CHAINS, FIRST, chain_of, named, placed, run_of
from place_specimens import blockages
from specimen_banks import EXITS
import earlier_selection
from trial_route import digest

DEVICE = FLOW / "device-carrier"
IMAGE = "openroad/orfs@sha256:bb7f31697fb8466ab61852fc796376cc16d9df38f762ccb733218b8a5e55824b"
CORRIDOR = [1767.0, 3419.8, 2096.0, 4459.8]
SPAN = [490.0, 3419.8, 3376.8, 4459.8]
LOW, PAIR = "metal2_and_metal3", "metal3_and_metal4"
FOUR = "-4-threads"
CUT = {
    "Metal2": [[1785.0, 3665.8, 2075.8, 3707.8], [1785.0, 3665.8, 2075.8, 3705.8]],
    "Metal3": [[1787.8, 3664.8, 2075.8, 3707.8], [1787.8, 3664.8, 2075.8, 3705.8]],
}
CUT_DECODER = "decoder-mim-452-cut"
RUNS = {
    "isolated-fets-first": (FIRST, CUT_DECODER, CUT_DECODER + AGAIN),
    "decoder-first": (CUT_DECODER, FIRST, FIRST + AGAIN),
}


def sha(data):
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def closes(row):
    """Whether a stage ended with every net routed and the detailed router reporting nothing."""
    return (row["left_open"], row["router_drc_findings"]) == ([], 0)


def outcome(row):
    return (
        sorted(row["left_open"]),
        row["router_drc_findings"],
        row["detailed_route_iterations"],
    )


class ExitLayers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((DEVICE / "isofet-exits-order.json").read_text())
        cls.committed = gzip.decompress((DEVICE / "input.def.gz").read_bytes()).decode()
        cls.sealed = sorted(
            next(
                row
                for row in json.loads((DEVICE / "trial-routing.json").read_text())[
                    "stages"
                ]
                if row["stage"] == "isolated-fets"
            )["left_open"]
        )

    def test_each_placement_is_the_committed_one_with_its_pair_of_exit_layers(self):
        sets = self.record["layers"]
        self.assertEqual(tuple(sets), (LOW, PAIR))
        self.assertEqual(len(self.sealed), 64)
        for name, row in sets.items():
            with self.subTest(layers=name):
                layers = row["exits"]
                self.assertEqual(named(Path(f"{layers[0]}-{layers[1]}")), name)
                with unittest.mock.patch(
                    "specimen_banks.mask_path", earlier_selection.mask_path
                ):
                    state, facts = placed(self.committed, layers)
                self.assertEqual(sha(state), row["exits_placement_def_sha256"])
                for key, value in facts.items():
                    self.assertEqual(row[key], value)
                self.assertEqual(row["blockages"], blockages(state)[0])
        pair, low = sets[PAIR], sets[LOW]
        self.assertEqual(pair["exits"], list(next(iter(EXITS.values()))))
        first = json.loads((DEVICE / "decoder-first-trial.json").read_text())
        for key in (
            "exits_placement_def_sha256",
            "specimen_views_sha256",
            "keepouts_removed",
            "blockages",
        ):
            self.assertEqual(pair[key], first[key])
        self.assertEqual(
            pair["lef_sha256"],
            {"dut_isofet_bank.lef": first["lef_sha256"]["dut_isofet_bank.lef"]},
        )
        self.assertEqual(
            (low["exits"], low["keepouts_removed"], low["blockages"]),
            ([36, 42], {"Metal2": 3, "Metal3": 4}, 6255),
        )
        self.assertEqual(
            low["dummy_dropped_for_exits_nm2"], {"Metal2": 3742000000, "Metal3": 7402390000}
        )
        self.assertNotEqual(
            low["exits_placement_def_sha256"], pair["exits_placement_def_sha256"]
        )
        self.assertNotEqual(low["lef_sha256"], pair["lef_sha256"])

    def test_the_record_binds_the_committed_drivers_and_the_router(self):
        record = self.record
        self.assertEqual(
            (
                record["driver_sha256"],
                record["route_script_sha256"],
                record["order_driver_sha256"],
                record["order_script_sha256"],
                record["exit_driver_sha256"],
            ),
            tuple(
                digest(path)
                for path in (
                    FLOW / "trial_route.py",
                    DEVICE / "trial-route.tcl",
                    FLOW / "decoder_first.py",
                    DEVICE / "decoder-first.tcl",
                    FLOW / "exit_layers.py",
                )
            ),
        )
        self.assertEqual(
            (record["router_image"], record["openroad"]),
            (IMAGE, "26Q3-1510-g6cb3f2b704"),
        )
        self.assertEqual(record["stage_order"], list(ORDER))
        self.assertEqual((record["corridor_um"], record["keepout_um"]), (CORRIDOR, SPAN))
        placement = json.loads((DEVICE / "placement.json").read_text())
        self.assertEqual(record["placement_def_sha256"], placement["def_sha256"])

    def test_run_and_chain_folders_are_named_after_the_stage_they_route(self):
        for name, expected in (
            (FIRST, ("isolated-fets", FIRST, False)),
            (FIRST + AGAIN, ("isolated-fets", FIRST, True)),
            (CUT_DECODER, ("decoder", CUT_DECODER, False)),
            (CUT_DECODER + AGAIN, ("decoder", CUT_DECODER, True)),
        ):
            with self.subTest(run=name):
                self.assertEqual(run_of(name), expected)
        for name, kind in (
            ("isolated-fets-first", "isolated-fets-first"),
            ("decoder-first" + FOUR, "decoder-first"),
            ("pad-controls", None),
        ):
            with self.subTest(folder=name):
                self.assertEqual(chain_of(name), kind)
        with self.assertRaisesRegex(ValueError, "Unknown decoder run"):
            run_of("decoder-mim-453-cut")
        with self.assertRaisesRegex(ValueError, "Unknown run folder"):
            run_of("array-nnative")

    def test_every_run_starts_from_the_state_its_chain_names(self):
        for layers, row in self.record["layers"].items():
            before = sum(stage["nets"] for stage in row["stages_before"].values())
            self.assertEqual(tuple(row["stages_before"]), BEFORE)
            self.assertEqual(before, 442)
            expected = {
                LOW: (
                    "isolated-fets-first",
                    "isolated-fets-first" + FOUR,
                    "decoder-first",
                    "decoder-first" + FOUR,
                ),
                PAIR: ("isolated-fets-first",),
            }[layers]
            self.assertEqual(tuple(row["chains"]), expected)
            cuts = {}
            for chain, runs in row["chains"].items():
                kind = chain_of(chain)
                threads = 4 if chain.endswith(FOUR) else 2
                self.assertEqual(tuple(runs), RUNS[kind][: 2 if threads == 4 else 3])
                # The first stage of a chain follows the package stage with 64 or 90
                # nets of its own fixed after it, and a repeated run the run it repeats.
                fixed = (
                    {"isolated-fets": before, "decoder": before + 64}
                    if kind == "isolated-fets-first"
                    else {"decoder": before, "isolated-fets": before + 90}
                )
                for name, run in runs.items():
                    stage, _, again = run_of(name)
                    first = runs[name.removesuffix(AGAIN)]
                    with self.subTest(layers=layers, chain=chain, run=name):
                        self.assertEqual(
                            (run["stage"], run["threads"], run["iteration_limit"]),
                            (stage, threads, 64),
                        )
                        self.assertEqual(
                            run["fixed_nets_before"],
                            first["fixed_nets_before"] + len(first["routed"])
                            if again
                            else fixed[stage],
                        )
                        self.assertEqual(
                            run["nets"],
                            len(first["left_open"])
                            if again
                            else {"isolated-fets": 64, "decoder": 90}[stage],
                        )
                        self.assertEqual(
                            len(first["routed"]) + len(first["left_open"]),
                            64 if stage == "isolated-fets" else 90,
                        )
                        if again:
                            cuts[f"{chain}/{name}"] = None
                        if stage == "isolated-fets":
                            self.assertEqual(
                                (run["corridor_adjustment"], run["keepout_um"]),
                                (CLOSED, SPAN),
                            )
                            self.assertEqual(run["through_corridor"], [])
                            self.assertEqual(
                                sorted(first["routed"] + first["left_open"]), self.sealed
                            )
                        else:
                            self.assertIsNone(run["corridor_adjustment"])
                            if not again:
                                cuts[f"{chain}/{name}"] = CUT
            self.assertEqual(row["mim_452_cut_um"], cuts)

    def test_the_committed_order_closes_on_metal2_and_metal3_after_one_more_pass(self):
        low = self.record["layers"][LOW]["chains"]
        first = low["isolated-fets-first"]
        self.assertTrue(closes(first[FIRST]))
        self.assertEqual(
            (
                first[FIRST]["detailed_route_iterations"],
                first[FIRST]["global_route_overflow_h_v_total"],
            ),
            (10, [11, 3, 914]),
        )
        self.assertEqual(outcome(first[CUT_DECODER]), (["bank_enable_b[15]"], 1, 60))
        self.assertEqual(
            first[CUT_DECODER]["findings_by_type_and_layer"], {"Short Metal3": 1}
        )
        again = first[CUT_DECODER + AGAIN]
        self.assertTrue(closes(again))
        self.assertEqual(
            (
                again["nets"],
                again["routed"],
                again["fixed_nets_before"],
                again["detailed_route_iterations"],
                again["global_route_overflow_h_v_total"],
            ),
            (1, ["bank_enable_b[15]"], 595, 6, [0, 0, 0]),
        )
        second = low["decoder-first"]
        self.assertTrue(closes(second[CUT_DECODER]))
        self.assertEqual(
            (
                second[CUT_DECODER]["detailed_route_iterations"],
                len(second[CUT_DECODER]["through_corridor"]),
            ),
            (32, 49),
        )
        self.assertEqual(outcome(second[FIRST]), (["F1_414"], 1, 62))
        self.assertEqual(
            second[FIRST]["findings_by_type_and_layer"], {"Metal Spacing Metal5": 1}
        )
        self.assertEqual(outcome(second[FIRST + AGAIN]), (["F1_414"], 1, 60))

    def test_the_committed_pair_leaves_two_decoder_nets_open_after_the_isolated_fets(self):
        pair = self.record["layers"][PAIR]["chains"]["isolated-fets-first"]
        first = json.loads((DEVICE / "decoder-first-trial.json").read_text())
        self.assertTrue(closes(pair[FIRST]))
        self.assertEqual(
            (
                pair[FIRST]["detailed_route_iterations"],
                pair[FIRST]["global_route_overflow_h_v_total"],
                pair[FIRST]["router_input_sha256"],
            ),
            (
                18,
                [0, 0, 0],
                first["isolated_fets"]["before-decoder"]["closed"]["router_input_sha256"],
            ),
        )
        self.assertEqual(
            outcome(pair[CUT_DECODER]), (["bank_enable[22]", "member_enable[7]"], 2, 62)
        )
        self.assertEqual(
            outcome(pair[CUT_DECODER + AGAIN]), (["member_enable[7]"], 4, 60)
        )
        self.assertEqual(pair[CUT_DECODER + AGAIN]["routed"], ["bank_enable[22]"])

    def test_four_threads_gave_the_same_routes_as_two(self):
        row = self.record["layers"][LOW]["chains"]
        for chain in ("isolated-fets-first", "decoder-first"):
            for name, run in row[chain].items():
                if name.endswith(AGAIN):
                    continue
                with self.subTest(run=f"{chain}/{name}"):
                    other = row[chain + FOUR][name]
                    for key in set(run) - {"runtime_s", "threads"}:
                        self.assertEqual(run[key], other[key], key)


if __name__ == "__main__":
    unittest.main()
