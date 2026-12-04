"""Replay the whole-tree loading evidence from the committed klt sim reports."""

import gzip
import importlib
import json
import math
import re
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
        reports = {}
        for kind in ("corners", "montecarlo"):
            with gzip.open(DATA / f"tree-{kind}.report.json.gz", "rt") as stream:
                reports[kind] = json.load(stream)
        cls.units = {k: len(rep["corners"]) for k, rep in reports.items()}
        reset = None
        if "reset_replay" in cls.tree:
            with gzip.open(DATA / "tree-reset.report.json.gz", "rt") as stream:
                reset = json.load(stream)
        cls.rows = tree_report.campaign_rows(selections, reports, reset)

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
                for pad, ac in other["pads_ac_current_pa"].items():
                    self.assertAlmostEqual(math.hypot(ac["re"], ac["im"]), other["pads_ac_pa"][pad])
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
        published = json.loads((ROOT / sim["record"]).read_text())
        self.assertEqual(sim["model"], published["model"])
        self.assertEqual(sim["ac_reference"], published["ac_reference"])
        self.assertEqual(sim["record_sha256"], sha256_file(ROOT / sim["record"]))
        env = published["environment"]
        self.assertEqual(sim["engine_version"], env["engine_version"])
        self.assertEqual(sim["backend"], env["backend"]["resolved"])
        settings = ("n", "seed", "vary", "mismatch_scale", "seed_scope")
        self.assertEqual(sim["monte_carlo"], {key: env["monte_carlo"][key] for key in settings})
        for key in ("units", "others", "reset_below_every_class_pa"):
            self.assertEqual(sim[key], published[key], key)
        self.assertEqual(sim["classes"].keys(), published["classes"].keys())
        for name, routed in sim["classes"].items():
            with self.subTest(measurement=name):
                source = published["classes"][name]
                for key in ("measurement", "kind", "allocation_pa", "code", "bank", "terminal_off_branches",
                            "off_branches", "loading_pa", "ratio", "verdict", "origin"):
                    self.assertEqual(routed[key], source[key], key)
                by_polarity = source["deterministic"]["by_polarity"]
                self.assertEqual(routed["deterministic"].keys(), by_polarity.keys())
                for bias, corner in by_polarity.items():
                    fields = ("loading_pa", "terminal", "dc_pa", "dc_direction", "ac_current_pa", "process", "temperature_c")
                    self.assertEqual(routed["deterministic"][bias], {key: corner[key] for key in fields})
                bound = source["kind"] + "_p95_bound_pa"
                self.assertEqual(routed["monte_carlo_p95_bound_pa"], {
                    bias: sample[bound] for bias, sample in source["monte_carlo"]["by_polarity"].items()
                })


    def test_kelvin_uses_the_polarity_specific_force_current_bound(self):
        for name, expected in (("pres", 3647.57), ("meander", 3287.93), ("via_chain", 3284.77)):
            c = self.tree["classes"][name]
            self.assertEqual(c["kind"], "dc")
            self.assertAlmostEqual(c["loading_pa"], expected, delta=0.01)
            for inst, far in tree_report.POLARITIES:
                readings = sorted(max(abs(tree_report.terminal(r, p)["dc"]) for p in c["pins"] if p.startswith("F"))
                                  for r in self.rows if r["selection"].startswith(name + ":")
                                  and r["mismatch"] and r["instrument_v"] == inst)
                bound = c["monte_carlo"]["by_polarity"][f"{inst:g}/{far:g}"]
                self.assertEqual(len(readings), 128)
                self.assertEqual(bound["dc_p95_bound_pa"], readings[125] * 1e12)

    def test_ac_phasor_uses_the_terminal_and_corner_of_the_magnitude(self):
        for c in self.tree["classes"].values():
            if c["kind"] != "ac":
                continue
            for corner in c["deterministic"]["by_polarity"].values():
                row, = [r for r in self.rows if not r["mismatch"] and r["corner_id"] == corner["corner_id"]]
                current = tree_report.terminal(row, corner["terminal"])
                ac = corner["ac_current_pa"]
                self.assertEqual(ac, {q: current[q] * 1e12 for q in ("re", "im")})
                self.assertAlmostEqual(math.hypot(ac["re"], ac["im"]), corner["loading_pa"])
                self.assertEqual(corner["dc_pa"], current["dc"] * 1e12)
                self.assertNotIn("sign", corner)

    def test_reset_sources_drive_every_actual_gate_off(self):
        reset = [r for r in self.rows if r["selection"] == "reset"]
        self.assertEqual(len(reset), 30)
        self.assertEqual({(r["sel_bank"], r["sel_member"]) for r in reset}, {(-1, -1)})
        for path in (DATA / "tree.spice", DATA / "routed/tree.spice"):
            levels = {}
            for line in path.read_text().splitlines():
                if not line.startswith(("Vben", "Vmen")):
                    continue
                gate, axis, index, on, off = re.fullmatch(
                    r"V\S+ (\S+) 0 \{sel_(bank|member) == (\d+) \? ([\d.]+) : ([\d.]+)\}", line).groups()
                value = float(on if reset[0][f"sel_{axis}"] == int(index) else off)
                self.assertEqual(value, 3.3 if "_b" in gate else 0, gate)
                levels[gate] = value
            self.assertEqual(len(levels), 2 * (29 + 16))
            cards = [line.split() for line in path.read_text().splitlines() if line.startswith(("X", "Rpex"))]
            hubs = {c[1]: c[2] for c in cards if c[0].startswith("Rpex")}
            gates = set()
            for card in cards:
                if card[0].startswith("X"):
                    d, g, s = (hubs.get(node, node) for node in card[1:4])
                    gates.add(g)
                    if g.startswith("ben"):
                        local, = [node for node in (d, s) if re.fullmatch(r"[FS][1-4]_B\d\d", node)]
                        self.assertEqual(g[-2:], local[-2:])
            self.assertEqual(gates, set(levels))

    def test_unresolved_operating_point_warning_rejects_a_passing_unit(self):
        with gzip.open(DATA / "routed/screen.report.json.gz", "rt") as stream:
            report = json.load(stream)
        case = dict(report["corners"][0], diagnostics=[{"code": "nonconvergence"}])
        with self.assertRaisesRegex(ValueError, "unresolved DC nonconvergence"):
            tree_report.rows_of({"corners": [case]})

    def test_routed_screen_replays_all_classes_reset_and_calibration(self):
        directory = DATA / "routed"
        screen = json.loads((directory / "screen.json").read_text())
        self.assertEqual(screen["routing_gds_sha256"], sha256_file(ROOT / "layout/selection/routing.gds"))
        for name, key in (("tree.spice", "bench"), ("screen.request.json", "request"), ("screen.report.json.gz", "report")):
            self.assertEqual(screen[key + "_sha256"], sha256_file(directory / name))
        with gzip.open(directory / "screen.report.json.gz", "rt") as stream:
            report = json.load(stream)
        expected = tree_report.screen_summary(tree_report.selections(self.population), report, self.population)
        self.assertEqual({k: screen[k] for k in expected}, expected)
        self.assertEqual(self.simulation["routed_comparison"]["record_sha256"], sha256_file(directory / "screen.json"))
        self.assertEqual(report["environment"]["netlist_sha256"], screen["bench_sha256"])
        self.assertEqual(screen["units"], 28)
        caps = [line.split() for line in (directory / "tree.spice").read_text().splitlines() if line.startswith("Cpex")]
        for bus, ground_ff in (("F2", 468.714939), ("S2", 469.386615)):
            grounds = [float(c[3]) for c in caps if c[1:3] == [bus, "vss"]]
            self.assertTrue(any(math.isclose(c * 1e15, ground_ff) for c in grounds), bus)
        self.assertTrue(any(set(c[1:3]) == {"F1", "F2"} for c in caps))
        self.assertEqual(screen["elements"], {"r_count": 21137, "c_count": 2332, "cc_count": 15719})
