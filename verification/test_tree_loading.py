"""Replay the whole-tree loading evidence from the committed klt sim reports."""

import gzip
import importlib
import json
import tempfile
import unittest
from pathlib import Path

from layout.records import sha256_file


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "sim/switch-loading"
tree_report = importlib.import_module("sim.switch-loading.tree_report")


class TreeLoadingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree = json.loads((DATA / "tree-loading.json").read_text())
        loading = json.loads((ROOT / "layout/selection/routing.json").read_text())["loading"]
        cls.simulation = loading["simulation"]
        cls.population = {key: loading[key] for key in ("per_branch", "banks_on", "classes")}
        selections = tree_report.selections(cls.population)
        cls.rows = []
        cls.units = {}
        for kind in ("corners", "montecarlo"):
            with gzip.open(DATA / f"tree-{kind}.report.json.gz", "rt") as stream:
                rows = tree_report.rows_of(json.load(stream))
            cls.units[kind] = len(rows)
            cls.rows.extend(tree_report.labelled(selections, rows))

    def test_committed_reports_reproduce_summary_and_samples(self):
        self.assertEqual(self.units, {"corners": 420, "montecarlo": 2816})
        self.assertEqual(self.tree["units"], self.units)
        summary = tree_report.summarize(self.rows, self.population)
        for field in ("classes", "others", "reset_below_every_class_pa", "population"):
            with self.subTest(field=field):
                self.assertEqual(summary[field], self.tree[field])
        with tempfile.TemporaryDirectory() as directory:
            replay = Path(directory) / "tree-samples.csv"
            tree_report.write_csv(replay, self.rows)
            self.assertEqual(sha256_file(replay), sha256_file(DATA / replay.name))

    def test_reset_and_calibration_have_independent_dc_and_ac_worst_corners(self):
        for label, ac_pa in (("reset", 347.87), ("calibration:510", 350.32), ("calibration:511", 350.32)):
            with self.subTest(selection=label):
                other = self.tree["others"][label]
                self.assertAlmostEqual(other["pads_ac_pa"]["F1"], ac_pa, delta=0.01)
                for kind, bias in (("dc", (3.3, 0)), ("ac", (0, 3.3))):
                    corner = other[f"{kind}_corner"]
                    self.assertEqual((corner["process"], corner["temperature_c"]), ("ff", 125))
                    self.assertEqual((corner["instrument_v"], corner["far_v"]), bias)
        reset = self.tree["reset_below_every_class_pa"]
        self.assertAlmostEqual(self.tree["others"]["reset"]["pads_dc_pa"]["F1"], -1247.35, delta=0.01)
        self.assertAlmostEqual(reset["dc"], 1247.35, delta=0.01)
        self.assertAlmostEqual(reset["ac"], 347.87, delta=0.01)

    def test_excessive_negative_reset_current_is_rejected(self):
        rows = [dict(row, dc_F1=-1e-6) if row["selection"] == "reset" else row for row in self.rows]
        with self.assertRaisesRegex(ValueError, "all-open reset"):
            tree_report.summarize(rows, self.population)

    def test_routing_simulation_agrees_with_campaign_record(self):
        sim = self.simulation
        self.assertEqual(sim["record_sha256"], sha256_file(ROOT / sim["record"]))
        env = self.tree["environment"]
        self.assertEqual(sim["engine_version"], env["engine_version"])
        self.assertEqual(sim["backend"], env["backend"]["resolved"])
        settings = ("n", "seed", "vary", "mismatch_scale", "seed_scope")
        self.assertEqual(sim["monte_carlo"], {key: env["monte_carlo"][key] for key in settings})
        for key in ("units", "others", "reset_below_every_class_pa"):
            self.assertEqual(sim[key], self.tree[key], key)
        self.assertEqual(sim["classes"].keys(), self.tree["classes"].keys())
        for name, routed in sim["classes"].items():
            with self.subTest(measurement=name):
                source = self.tree["classes"][name]
                for key in ("measurement", "kind", "allocation_pa", "code", "bank", "terminal_off_branches",
                            "off_branches", "loading_pa", "ratio", "verdict", "origin"):
                    self.assertEqual(routed[key], source[key], key)
                by_polarity = source["deterministic"]["by_polarity"]
                self.assertEqual(routed["deterministic"].keys(), by_polarity.keys())
                for bias, corner in by_polarity.items():
                    fields = ("loading_pa", "terminal", "sign", "process", "temperature_c")
                    self.assertEqual(routed["deterministic"][bias], {key: corner[key] for key in fields})
                bound = source["kind"] + "_p95_bound_pa"
                self.assertEqual(routed["monte_carlo_p95_bound_pa"], {
                    bias: sample[bound] for bias, sample in source["monte_carlo"]["by_polarity"].items()
                })
