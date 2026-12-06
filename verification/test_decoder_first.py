"""The decoder-first trial of issue #330: its corridor, cut, driver, script and record."""

import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
import unittest.mock

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
from decoder_first import (
    BEFORE,
    CHAINS,
    CLOSED,
    DECODERS,
    ORDER,
    SCRIPT,
    corridor,
    crosses,
    keepout,
    mim_452_cut,
)
from place_specimens import blockages, exits_placement
from specimen_banks import EXITS, write_views
import earlier_selection
from trial_route import router_input

DEVICE = FLOW / "device-carrier"
KELVIN = ROOT / "flow/controller-integration/verify.py"
# The outlines of the four Kelvin capacitor abstracts the carrier chain stages.
ABSTRACTS = (
    ("mim_452_kelvin", "286.800 BY 130.000"),
    ("mim_453_kelvin", "286.800 BY 130.000"),
    ("mim_454_kelvin", "1277.000 BY 1036.200"),
    ("mim_455_kelvin", "1280.800 BY 1040.000"),
)
IMAGE = "openroad/orfs@sha256:bb7f31697fb8466ab61852fc796376cc16d9df38f762ccb733218b8a5e55824b"
CORRIDOR = [1767.0, 3419.8, 2096.0, 4459.8]
SPAN = [490.0, 3419.8, 3376.8, 4459.8]
CUT = {
    "Metal2": [[1785.0, 3665.8, 2075.8, 3707.8], [1785.0, 3665.8, 2075.8, 3705.8]],
    "Metal3": [[1787.8, 3664.8, 2075.8, 3707.8], [1787.8, 3664.8, 2075.8, 3705.8]],
}
HEAD = "d55d016622938cb198312dfa85e5b9d35996e0065552d889ad269190bc9a0f96"
ADDED = (
    "runtime_s",
    "threads",
    "corridor_adjustment",
    "through_corridor",
    "keepout_um",
)
REGIONS = {"open": None, "corridor": CORRIDOR, "corridor-96": CORRIDOR, "closed": SPAN}


def sha(data):
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def stage(record, name):
    return {s["stage"]: s for s in record["stages"]}[name]


def closes(row):
    """Whether a stage ended with every net routed and the detailed router reporting nothing."""
    return (row["left_open"], row["router_drc_findings"]) == ([], 0)


class DecoderFirst(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((DEVICE / "decoder-first-trial.json").read_text())
        cls.committed = gzip.decompress((DEVICE / "input.def.gz").read_bytes()).decode()

    def lefs(self, here):
        """A LEF folder holding the Kelvin capacitor abstracts' outlines alone."""
        (here / "lef").mkdir()
        (here / "lef" / "mim.lef").write_text(
            "".join(
                f"MACRO {name}\n  ORIGIN 0 0 ;\n  SIZE {size} ;\nEND {name}\n"
                for name, size in ABSTRACTS
            )
        )
        return here / "lef"

    def test_the_corridor_is_the_open_rectangle_between_the_two_mims_and_the_keepout_spans_them(
        self,
    ):
        with tempfile.TemporaryDirectory() as tmp:
            lefs = self.lefs(Path(tmp))
            box, region = corridor(self.committed, lefs), keepout(self.committed, lefs)
        self.assertEqual((box, region), (CORRIDOR, SPAN))
        self.assertEqual(
            (self.record["corridor_um"], self.record["keepout_um"]), (box, region)
        )
        x1, y1, x2, y2 = box
        banks = json.loads((DEVICE / "placement.json").read_text())["placements_nm"]
        self.assertLess(banks["dut_isofet_bank"][3] / 1000, y1)
        trial = json.loads((DEVICE / "trial-routing.json").read_text())
        inside = set()
        for finding in stage(trial, "decoder")["first_findings"]:
            a, b, c, d = finding["box_um"]
            if (
                finding["layer"] in ("Metal2", "Metal3")
                and x1 <= a <= c <= x2
                and y1 <= b <= d <= y2
            ):
                inside.update(finding["nets"])
        self.assertEqual(inside, {"member_enable[7]", "member_enable[9]"})
        inside = {
            name: len(row["through_corridor"])
            for name, row in self.record["decoders"].items()
        }
        self.assertEqual(inside, {"decoder": 49, "decoder-mim-452-cut": 51})

    def test_crosses_follows_manhattan_segments_and_skips_vias_and_rects(self):
        box = (0, 0, 2000, 2000)

        def route(*parts):
            return (
                "n ( a b ) + USE SIGNAL\n      + ROUTED "
                + "".join("\n      " + part for part in parts)
                + " ;"
            )

        self.assertFalse(crosses(route("Metal1 ( -3000 -3000 ) ( -3000 -1000 )"), box))
        self.assertTrue(crosses(route("Metal1 ( -3000 1000 ) ( 3000 * )"), box))
        self.assertTrue(crosses(route("Metal2 ( 1000 -3000 ) ( * 3000 )"), box))
        self.assertTrue(
            crosses(
                route(
                    "Metal3 ( -3000 3000 ) ( 3000 * )",
                    "NEW Metal3 ( 3000 3000 ) ( * 1000 )",
                    "NEW Metal2 ( 3000 1000 ) ( 0 * )",
                ),
                box,
            )
        )
        self.assertFalse(
            crosses(
                route(
                    "Metal1 ( -3000 -3000 ) ( -3000 -1000 )",
                    "NEW Metal1 ( 3000 3000 ) Via1_HV",
                    "NEW Metal1 ( 3000 3000 ) ( * 4000 )",
                ),
                box,
            )
        )
        self.assertFalse(
            crosses(route("Metal1 ( -3000 1000 ) RECT ( -5900 -280 0 280 )"), box)
        )
        self.assertTrue(
            crosses(route("Metal1 ( -3000 1000 ) RECT ( 0 -280 5900 280 )"), box)
        )
        with self.assertRaisesRegex(ValueError, "repeats a point that is not there"):
            crosses(route("Metal1 ( * 1000 ) ( 3000 * )"), box)
        with self.assertRaisesRegex(ValueError, "rectangle without a point"):
            crosses(route("RECT ( 0 0 1 1 )"), box)

    def test_the_cut_moves_exactly_two_keepouts_of_spec_452(self):
        with tempfile.TemporaryDirectory() as tmp:
            lefs = self.lefs(Path(tmp))
            cut, moved = mim_452_cut(self.committed, lefs)
            with self.assertRaisesRegex(ValueError, "Expected one keepout of spec_452"):
                mim_452_cut(cut, lefs)
        self.assertEqual(moved, CUT)
        self.assertEqual(
            self.record["mim_452_cut_um"], {"decoder": None, "decoder-mim-452-cut": CUT}
        )
        before, after = blockages(self.committed), blockages(cut)
        self.assertEqual(before[0], after[0])
        for metal, area in (("Metal2", 581600 * 4000), ("Metal3", 576000 * 4000)):
            freed = (before[1][metal] - after[1][metal]).merged()
            self.assertEqual(len(list(freed.each())), 1)
            self.assertEqual(freed.area(), area)
            self.assertTrue((after[1][metal] - before[1][metal]).is_empty())
        for metal in ("Metal1", "Metal4", "Metal5"):
            self.assertTrue((before[1][metal] ^ after[1][metal]).is_empty())

    def test_the_record_starts_from_the_committed_placement_with_the_exits(self):
        record = self.record
        placement = json.loads((DEVICE / "placement.json").read_text())
        (bank, _), layers = next(iter(EXITS.items())), next(iter(EXITS.values()))
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            views = write_views(
                here / "views.gds", here / "lef", masks=earlier_selection.mask_path
            )
            opened = write_views(
                here / "exits.gds", here / "exit-lef", exits=True,
                masks=earlier_selection.mask_path,
            )
            state, removed = exits_placement(
                self.committed,
                bank,
                views[bank],
                opened[bank],
                placement["placements_nm"][bank][:2],
            )
            views_digest = sha((here / "exits.gds").read_bytes())
            lef = sha((here / "exit-lef" / "dut_isofet_bank.lef").read_bytes())
            with unittest.mock.patch("trial_route.fixed_metal", return_value={}):
                head, new = router_input(
                    state, "pad-controls", here / "lef", here / "unused"
                )
        self.assertEqual(
            (record["placement_def_sha256"], record["exits_placement_def_sha256"]),
            (placement["def_sha256"], sha(state)),
        )
        self.assertEqual(
            (
                record["exits"],
                record["keepouts_removed"],
                record["specimen_views_sha256"],
            ),
            (list(layers), removed, views_digest),
        )
        self.assertEqual(record["blockages"], blockages(state)[0])
        pinned = re.search(r'MIM_LEF_SHA = "([0-9a-f]{64})"', KELVIN.read_text())[1]
        self.assertEqual(
            record["lef_sha256"], {"mim.lef": pinned, "dut_isofet_bank.lef": lef}
        )
        self.assertEqual(len(new), 257)
        self.assertEqual(
            sha(head), record["stages_before"]["pad-controls"]["router_input_sha256"]
        )
        self.assertEqual(
            (
                record["driver_sha256"],
                record["route_script_sha256"],
                record["order_driver_sha256"],
                record["order_script_sha256"],
            ),
            tuple(
                sha(path.read_bytes())
                for path in (
                    FLOW / "trial_route.py",
                    DEVICE / "trial-route.tcl",
                    FLOW / "decoder_first.py",
                    SCRIPT,
                )
            ),
        )
        self.assertEqual(record["stage_order"], list(ORDER))
        self.assertEqual(
            (record["router_image"], record["openroad"]),
            (IMAGE, "26Q3-1510-g6cb3f2b704"),
        )
        self.assertEqual(set(record["decoders"]), set(DECODERS))

    def test_the_stages_before_are_the_exit_layer_records_own(self):
        layers = json.loads((DEVICE / "isofet-exits-layers.json").read_text())
        pair = layers["metal3_and_metal4"]["stages_before"]
        self.assertEqual(tuple(self.record["stages_before"]), BEFORE)
        for name, row in self.record["stages_before"].items():
            with self.subTest(stage=name):
                self.assertEqual(
                    {
                        k: v
                        for k, v in row.items()
                        if k not in (*ADDED, "stage", "detailed_routed")
                    },
                    {k: v for k, v in pair[name].items() if k not in ADDED},
                )

    def test_every_isolated_fet_run_starts_from_the_state_its_chain_names(self):
        record = self.record
        sealed = stage(
            json.loads((DEVICE / "trial-routing.json").read_text()), "isolated-fets"
        )["left_open"]
        self.assertEqual(len(sealed), 64)
        before = sum(row["nets"] for row in record["stages_before"].values())
        self.assertEqual(before, 442)
        fixed = {"before-decoder": before}
        for name, row in record["decoders"].items():
            self.assertEqual(
                (row["stage"], row["nets"], row["fixed_nets_before"]),
                ("decoder", 90, before),
            )
            fixed[f"after-{name}"] = before + len(row["routed"])
        self.assertEqual(set(record["isolated_fets"]), set(CHAINS))
        for chain, runs in record["isolated_fets"].items():
            for label, row in runs.items():
                with self.subTest(run=f"{chain}/{label}"):
                    self.assertEqual((row["stage"], row["nets"]), ("isolated-fets", 64))
                    self.assertEqual(row["fixed_nets_before"], fixed[chain])
                    self.assertEqual(row["threads"], 2)
                    caps = {
                        "corridor-96": 96,
                        ("after-decoder-mim-452-cut", "closed"): 64,
                    }
                    self.assertEqual(
                        row["iteration_limit"],
                        caps.get((chain, label), caps.get(label, 48)),
                    )
                    self.assertEqual(
                        row["corridor_adjustment"], None if label == "open" else CLOSED
                    )
                    self.assertEqual(row.get("keepout_um"), REGIONS[label])
                    self.assertEqual(sorted(row["routed"] + row["left_open"]), sealed)
                    if label == "closed":
                        self.assertEqual(row["through_corridor"], [])
                    elif label != "open":
                        self.assertTrue(row["through_corridor"])

    def test_the_decoder_closes_only_with_the_cut_and_the_isolated_fets_close_before_it(
        self,
    ):
        record = self.record
        placed, cut = (
            record["decoders"]["decoder"],
            record["decoders"]["decoder-mim-452-cut"],
        )
        self.assertEqual(
            (
                placed["left_open"],
                placed["router_drc_findings"],
                placed["detailed_route_iterations"],
            ),
            (["bank_enable_b[9]", "member_enable[8]", "member_enable_b[9]"], 9, 60),
        )
        self.assertTrue(closes(cut))
        self.assertEqual(
            (cut["detailed_route_iterations"], cut["global_route_overflow_h_v_total"]),
            (25, [13, 5, 1129]),
        )
        self.assertNotEqual(cut["router_input_sha256"], placed["router_input_sha256"])
        before = record["isolated_fets"]["before-decoder"]
        self.assertEqual(tuple(before), ("closed", "corridor"))
        for label, iterations, inside in (("corridor", 16, 8), ("closed", 18, 0)):
            self.assertTrue(closes(before[label]), label)
            self.assertEqual(
                (
                    before[label]["detailed_route_iterations"],
                    len(before[label]["through_corridor"]),
                    before[label]["global_route_overflow_h_v_total"],
                ),
                (iterations, inside, [0, 0, 0]),
            )
            self.assertEqual(before[label]["router_input_sha256"], HEAD)
        after = record["isolated_fets"]["after-decoder"]
        self.assertEqual(tuple(after), ("corridor",))
        row = after["corridor"]
        self.assertEqual(
            (
                len(row["left_open"]),
                row["router_drc_findings"],
                len(row["through_corridor"]),
            ),
            (5, 12, 4),
        )
        runs = record["isolated_fets"]["after-decoder-mim-452-cut"]
        self.assertEqual(tuple(runs), ("closed", "corridor", "corridor-96", "open"))
        for label, opened, findings, inside, iterations in (
            ("closed", 9, 32, 0, 59),
            ("corridor", 9, 19, 5, 48),
            ("corridor-96", 7, 15, 5, 64),
            ("open", 29, 273, 4, 48),
        ):
            row = runs[label]
            with self.subTest(run=label):
                self.assertFalse(closes(row))
                self.assertEqual(
                    (
                        len(row["left_open"]),
                        row["router_drc_findings"],
                        len(row["through_corridor"]),
                        row["detailed_route_iterations"],
                    ),
                    (opened, findings, inside, iterations),
                )
                self.assertEqual(
                    row["router_input_sha256"], runs["closed"]["router_input_sha256"]
                )
        self.assertFalse(closes(after["corridor"]))

    def test_the_router_script_closes_the_keepout_on_every_signal_layer_then_runs_the_trial(
        self,
    ):
        script = SCRIPT.read_text()
        self.assertEqual(script.count("source ["), 1)
        self.assertIn(
            "source [file join [file dirname [info script]] trial-route.tcl]", script
        )
        self.assertEqual(script.count("rename global_route trial_global_route"), 1)
        self.assertIn("foreach layer {Metal1 Metal2 Metal3 Metal4 Metal5} {", script)
        self.assertIn(
            "set_global_routing_region_adjustment $corridor -layer $layer -adjustment $adjustment",
            script,
        )
        self.assertIn("uplevel 1 [list trial_global_route {*}$args]", script)
        committed = (DEVICE / "trial-route.tcl").read_text()
        self.assertNotIn("set_global_routing_region_adjustment", committed)


if __name__ == "__main__":
    unittest.main()
