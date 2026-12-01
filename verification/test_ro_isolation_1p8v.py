"""Reproduce the 1.8 V oscillator supply-current record from its committed measurements."""

import gzip
import hashlib
import importlib.util
import itertools
import json
from pathlib import Path
import subprocess
import sys
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
CELL = ROOT / "design/ro-isolation"
SPEC = importlib.util.spec_from_file_location("ro_isolation_1p8v", CELL / "measure-1p8v.py")
ONE8 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ONE8)
MEASURE = ONE8.MEASURE
MEASURED = (*ONE8.MEASURED, "rx_min", "rx_max")
SCRIPT = CELL / "measure-1p8v.py"
BUDGET_ROW = "| RO VRO current | 1 µA assumed | 100 nA |"


def synthetic(period_ns, duration_ns, step_ns):
    """A bench-shaped waveform: enable at 10.2 ns, then a ring square wave and one divider
    toggle per cycle, in the column order the bench saves."""
    rows = []
    for i in range(int(round(duration_ns / step_ns)) + 1):
        t = i * step_ns * 1e-9
        on = t >= 10.2e-9
        cycles = ((t - 10.2e-9) / (period_ns * 1e-9)) if on else 0.0
        high = on and cycles % 1 < 0.4
        toggle = on and int(cycles) % 2 == 0
        rows.append(
            (
                t,
                1.8 if high else 0.0,
                3.6 if toggle else 0.0,
                -98e-6 if high else -40e-6,
                3.6 if high else 0.0,
                1.5e-6,
                7e-6,
                1.8 if on else 0.0,
            )
        )
    return rows


def measured(row):
    return {key: row[key] for key in MEASURED}


def device_sequence(path):
    return [
        (line.split()[5], [t for t in line.split()[6:] if t.startswith(("L=", "W="))])
        for line in Path(path).read_text().splitlines()
        if line.startswith("X$")
    ]


class BenchEquivalence(unittest.TestCase):
    """The fleet deck is measure.py's deck with only its header changed, and the reduction
    is measure.py's extraction on the same waveform."""

    @staticmethod
    def measure_py(point, rows):
        captured = {}

        def fake_run(cmd, cwd, capture_output, text):
            captured["deck"] = (Path(cwd) / "d.cir").read_text().splitlines()
            (Path(cwd) / "wave.dat").write_text(
                "".join(" ".join(repr(v) for v in row) + "\n" for row in rows)
            )
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        original = MEASURE.subprocess.run
        MEASURE.subprocess.run = fake_run
        try:
            result = MEASURE.measure(point, Path("/pdk"), "ngspice")
            return captured["deck"], result
        finally:
            MEASURE.subprocess.run = original

    def test_decks_and_reduction_match_measure_py(self):
        units = ONE8.units(samples=1)
        chosen = [u for u in units if u[2] in (0, 3) and u[1] in ("", 0)]
        self.assertGreater(len(chosen), 20)
        rows = synthetic(40, 2200, 0.5)
        for u in chosen:
            name = ONE8.deck_id(u)
            point = (u[2], u[3], u[4], 1.8, u[6], u[7], u[8], u[9])
            old, expected = self.measure_py(point, rows)
            self.assertEqual(ONE8.reduce(u, rows), {key: expected[key] for key in MEASURED}, name)
            reference = []
            for line in old:
                line = line.replace('"/pdk/', f'"$PDK_ROOT/{ONE8.PDK}/')
                line = line.replace(f'"{MEASURE.ROOT}/design/ro-crossing/', '"')
                line = line.replace(f'"{MEASURE.HERE}/', '"')
                line = line.replace(f'"{MEASURE.ROOT}/design/rings/', '"')
                if not line.startswith(".param"):
                    reference.append(line)
            new = ONE8.deck(u).splitlines()
            skew = f" mc_skew={u[12]}" if u[12] != "" else ""
            self.assertEqual(
                [line for line in new if line.startswith(".param")],
                [f".param sw_stat_global={u[10]} sw_stat_mismatch={u[11]}{skew}"],
                name,
            )
            body = [
                line.replace(".paired.spice", ".pex.spice")
                for line in new
                if not line.startswith((".param", ".options seed"))
            ]
            self.assertEqual(body, reference, name)
            if u[13] is not None:
                self.assertEqual(new[1], f".options seed={u[13]}", name)
            else:
                self.assertFalse(any(line.startswith(".options seed") for line in new), name)

    def test_paired_netlists_add_two_grounded_devices_at_the_switch_position(self):
        switch = ["L=0.28U", "W=0.42U"]
        for family in ("7t", "9t", "12t"):
            bare = (ROOT / f"design/rings/ro_{family}.pex.spice")
            read = CELL / f"ro_{family}_read.pex.spice"
            devices = device_sequence(read)
            positions = [i for i, device in enumerate(devices) if device[1] == switch]
            self.assertEqual(positions, [positions[0], positions[0] + 1], family)
            model = devices[positions[0]][0]
            expected, seen = [], 0
            for line in bare.read_text().splitlines():
                if line.startswith("X$") and seen == positions[0]:
                    expected += [f"XDUMMY{n} 0 0 0 0 {model} L=0.28U W=0.42U" for n in (1, 2)]
                expected.append(line)
                seen += line.startswith("X$")
            self.assertEqual(ONE8.paired_netlist(family).splitlines(), expected, family)
            core = [device for device in devices if device[1] != switch]
            self.assertEqual(core, device_sequence(bare), family)


class OnePointEightVoltRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = ONE8.load()
        cls.manifest = json.loads((CELL / "measurements-1p8v.manifest.json").read_text())
        cls.summary = ONE8.summary(cls.rows)
        cls.by_id = {row["deck"]: row for row in cls.rows}
        compressed = (CELL / "measurements-1p8v.report.json.gz").read_bytes()
        raw = gzip.decompress(compressed)
        if hashlib.sha256(raw).hexdigest() != cls.manifest["report_sha256"]:
            raise AssertionError("archived fleet report does not match the manifest")
        cls.report = json.loads(raw)
        cls.report_by_id = {unit["id"]: unit for unit in cls.report["units"]}

    def test_grid_provenance_and_deck_hashes(self):
        units = ONE8.units()
        self.assertEqual([ONE8.deck_id(u) for u in units], [row["deck"] for row in self.rows])
        for u, row in zip(units, self.rows):
            for key, value in zip(ONE8.INPUTS, u):
                self.assertEqual(row[key], "" if value is None or value == "" else str(value), (row["deck"], key))
            digest = hashlib.sha256(ONE8.deck(u).encode()).hexdigest()
            self.assertEqual(row["deck_sha256"], digest, row["deck"])
            self.assertEqual(self.manifest["deck_sha256"][row["deck"]], digest)
            self.assertEqual(self.report_by_id[row["deck"]]["deck_sha256"], digest, row["deck"])
        for path, digest in self.manifest["sha256"].items():
            self.assertEqual(ONE8.sha256(ROOT / path), digest, path)
        for family, digest in self.manifest["paired_netlists_sha256"].items():
            self.assertEqual(hashlib.sha256(ONE8.paired_netlist(family).encode()).hexdigest(), digest)
        self.assertTrue(self.manifest["simulator"].startswith("ngspice "))
        self.assertEqual(
            self.manifest["open_pdks"], json.loads(MEASURE.ring_clock.PIN_FILE.read_text())["open_pdks"]
        )
        self.assertEqual(self.manifest["pdk"], ONE8.PDK)
        self.assertEqual(
            self.manifest["worker_pdk_stamps"],
            sorted(
                {
                    shard["worker_environment"]["pdk"]["stamp_text"]
                    for shard in self.report["environment"]["remote"]["shards"]
                    if (shard.get("worker_environment") or {}).get("pdk")
                }
            ),
        )
        self.assertEqual(
            self.manifest["worker_pdk_comparison"],
            self.report["environment"]["remote"]["models_lib_comparison"],
        )
        self.assertEqual(
            self.manifest["batch"]["shards"],
            [
                {"job_id": s["job_id"], "state": s["state"], "units": len(s["unit_ids"])}
                for s in self.report["environment"]["remote"]["shards"]
            ],
        )
        self.assertEqual(
            self.manifest["simulator"],
            "ngspice " + self.report["units"][0]["engine_version"],
        )
        self.assertEqual(self.manifest["units"], len(units))
        self.assertEqual(self.manifest["failed_units"], [])
        self.assertEqual([u["status"] for u in self.report["units"]], ["pass"] * len(units))

    def test_corners_replay_the_committed_fast_rows_and_pass(self):
        corners = self.summary["corners"]
        self.assertEqual(set(corners), set(itertools.product(ONE8.CORNERS, ONE8.PORTS)))
        for port in ONE8.PORTS:
            values = {corner: corners[(corner, port)]["added_ua"] for corner in ONE8.CORNERS}
            self.assertEqual(max(values, key=values.get), "ff", port)
            for corner, added in values.items():
                self.assertGreater(added, 0.0, (corner, port))
                self.assertLessEqual(added, ONE8.LIMIT_UA, (corner, port))
            self.assertLess(abs(self.summary["replay_delta_ua"][port]), 0.010, port)
            self.assertLess(self.summary["step"][port]["delta_ua"], 0.001, port)

    def test_read_mode_captures_and_isolated_receiver_stays_clamped(self):
        for row in self.rows:
            if row["set"].startswith("corner") and row["mode"] == "read":
                self.assertGreater(int(row["capture_windows"]), 0, row["deck"])
                self.assertEqual(int(row["windows_with_one_toggle"]), int(row["capture_windows"]))
            if row["mode"] == "isolated":
                self.assertEqual(int(row["windows_with_one_toggle"]), 0, row["deck"])
                self.assertLess(float(row["translated_high_v"]), float(row["logic"]) / 2, row["deck"])
            if row["mode"] == "isolated" and row["process"] != "statistical":
                self.assertLess(float(row["rx_max"]), 0.005, row["deck"])

    def test_monte_carlo_is_paired_deterministic_and_seeded(self):
        mc = self.summary["mc"]
        self.assertEqual(set(mc), {("ff-mismatch", 3), *[("statistical-m40c", p) for p in ONE8.PORTS]})
        for (name, port), m in mc.items():
            self.assertEqual(m["seeds"], m["expected_seeds"], (name, port))
            self.assertEqual(m["n"], ONE8.MC_SAMPLES)
            self.assertGreater(m["sigma"], 0.0, (name, port))
            self.assertLess(m["max_pairing_ppm"], 100.0, (name, port))
        for name in ONE8.MC_SETS:
            for mode in ("isolated", "unloaded"):
                repeat = self.by_id[f"control-repeat-{name}_s000_p3_{mode}"]
                first = self.by_id[f"mc-{name}_s000_p3_{mode}"]
                self.assertEqual(measured(repeat), measured(first), (name, mode))
        for seed in (1, 2):
            for mode in ("isolated", "unloaded"):
                self.assertEqual(
                    measured(self.by_id[f"control-seed{seed}_x_p3_{mode}"]),
                    measured(self.by_id[f"corner-ff_x_p3_{mode}"]),
                )

    def test_verdicts_follow_the_stated_rule(self):
        self.assertEqual(set(self.summary["verdicts"]), set(ONE8.PORTS))
        for port, verdict in self.summary["verdicts"].items():
            sets = [m for (name, p), m in self.summary["mc"].items() if p == port]
            self.assertEqual(
                verdict["mc_upper_ua"], max(max(m["mean_3sigma"], m["max"]) for m in sets), port
            )
            self.assertEqual(verdict["mc_sigma_ua"], max(m["sigma"] for m in sets), port)
            worst = max(verdict["worst_corner_ua"], verdict["mc_upper_ua"])
            self.assertEqual(verdict["worst_case_ua"], worst, port)
            self.assertAlmostEqual(
                verdict["uncertainty_ua"], verdict["step_delta_ua"] + verdict["mc_sigma_ua"], places=12
            )
            self.assertEqual(verdict["claimed"], verdict["worst_plus_uncertainty_ua"] <= ONE8.LIMIT_UA, port)

    def test_record_tables_reproduce_byte_for_byte(self):
        run = subprocess.run(
            [sys.executable, str(SCRIPT), "derive"], capture_output=True, text=True, check=True, timeout=120
        )
        record = (CELL / "vro-window-1p8v.md").read_text()
        self.assertEqual(
            [line for line in record.splitlines() if line.startswith("|")],
            [line for line in run.stdout.splitlines() if line.startswith("|")],
        )
        window = (CELL / "vro-window.md").read_text().splitlines()
        self.assertIn("vro-window-1p8v.md", window[-1])
        self.assertNotIn("vro-window-1p8v.md", "\n".join(window[:-1]))
        self.assertIn(BUDGET_ROW, (ROOT / "spec/selection-readout.md").read_text())


if __name__ == "__main__":
    unittest.main()
