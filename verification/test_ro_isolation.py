import csv
import hashlib
import importlib.util
import itertools
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
CELL = ROOT / "design/ro-isolation"
SPEC = importlib.util.spec_from_file_location("ro_isolation", CELL / "measure.py")
MEASURE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MEASURE)
WINDOW_SPEC = importlib.util.spec_from_file_location(
    "vro_window", CELL / "vro-window.py"
)
WINDOW = importlib.util.module_from_spec(WINDOW_SPEC)
WINDOW_SPEC.loader.exec_module(WINDOW)


class ReadoutIsolation(unittest.TestCase):
    def test_physical_controls_and_provenance(self):
        receipts = json.loads((CELL / "verification.json").read_text())
        self.assertEqual(set(receipts), {"7t", "9t", "12t"})
        for family, receipt in receipts.items():
            for suffix, field in (
                ("gds", "gds"),
                ("spice", "schematic"),
                ("pex.spice", "pex"),
            ):
                digest = hashlib.sha256(
                    (CELL / f"ro_{family}_read.{suffix}").read_bytes()
                ).hexdigest()
                self.assertEqual(digest, receipt[field + "_sha256"])
            self.assertEqual(receipt["lvs"]["pins"]["matched"], 6)
            self.assertEqual(receipt["lvs"]["devices"]["matched"], 294)
            self.assertEqual(
                receipt["feedback_to_receiver_open"]["nets"]["layout"], 153
            )
            self.assertEqual(receipt["native"]["violations"], 0)
            self.assertEqual(receipt["native"]["checked_categories"], 763)
        manifest = json.loads((CELL / "measurements.manifest.json").read_text())
        for path, digest in manifest["sha256"].items():
            self.assertEqual(
                hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), digest, path
            )

    def test_current_limits_and_receiver_controls(self):
        with (CELL / "measurements.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        points = [
            tuple(
                r[k] if k in ("mode", "process") else float(r[k])
                for k in MEASURE.INPUTS
            )
            for r in rows
        ]
        self.assertEqual(points, list(MEASURE.points()))
        for row in rows:
            windows = int(row["capture_windows"])
            self.assertGreater(windows, 0)
            if row["mode"] in ("read", "original"):
                self.assertEqual(int(row["windows_with_one_toggle"]), windows)
            else:
                self.assertLess(
                    float(row["translated_high_v"]), float(row["logic"]) / 2
                )
                self.assertLess(float(row["rx_max"]), 0.005)
                self.assertEqual(int(row["windows_with_one_toggle"]), 0)
        errors = MEASURE.current_errors(rows)
        self.assertEqual(len(errors), 24)
        for (_, _, _, vro, _, _, _), added in errors.items():
            self.assertEqual(abs(added) <= 0.100, vro <= 1.8)

    def test_vro_window_record(self):
        with (CELL / "measurements.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        record = WINDOW.record(rows)
        with (CELL / "vro-window.csv").open() as stream:
            expected = list(csv.DictReader(stream))
        self.assertEqual(len(record), 24)
        for fresh, old in zip(record, expected):
            self.assertEqual(list(fresh), list(WINDOW.COLUMNS))
            for key, value in fresh.items():
                if isinstance(value, float):
                    self.assertAlmostEqual(value, float(old[key]), places=12)
                else:
                    self.assertEqual(str(value), old[key], key)
        fast = {
            (r["port"], r["vro"]): r
            for r in record
            if (r["process"], r["temp"]) == ("ff", "-40")
            and r["step_ns"] == WINDOW.FULL_STEP[r["vro"]]
        }
        self.assertEqual(set(fast), set(itertools.product((0, 2, 3), WINDOW.VOLTAGES)))
        for (port, vro), r in fast.items():
            self.assertEqual(
                r["isolated_vs_100na"], "pass" if float(vro) <= 1.8 else "fail"
            )
            self.assertEqual(
                r["residual_vs_100na"], "fail" if vro in ("1.4", "3.6") else ""
            )
        for r in record:
            if r["vro"] == "1.4":
                self.assertEqual(r["isolated_vs_100na"], "pass")
        for port in (0, 2, 3):
            low, high = fast[(port, "1.4")], fast[(port, "3.6")]
            for r in (low, high):
                self.assertTrue(14.0 <= r["residual_ceq_ff"] <= 16.0, (port, r["vro"]))
            self.assertLess(high["residual_ceq_ff"] / low["residual_ceq_ff"], 1.05)
            self.assertGreater(low["residual_ceq_ff"], 10 * low["isolated_ceq_ff"])
            reference = low["isolated_ceq_ff"]
            self.assertTrue(0.9 <= reference <= 1.4)
            for vro in WINDOW.VOLTAGES:
                self.assertLessEqual(fast[(port, vro)]["isolated_ceq_ff"], reference)
        self.assertLess(WINDOW.step_sensitivity(record), 0.00041)
        with (ROOT / "design/rings/measurements.csv").open() as stream:
            rings = list(csv.DictReader(stream))
        for port, residual in WINDOW.ring_residuals(rings).items():
            self.assertAlmostEqual(
                residual, fast[(port, "1.4")]["residual_ua"], delta=0.003
            )
        decision = (ROOT / "spec/0002-oscillator-vro-window.md").read_text()
        self.assertIn("Status: RATIFIED", decision)
        self.assertNotIn("Status: proposed", decision)
        v1, v2a, v2b = [
            line for line in decision.splitlines() if line.startswith(("| V", "| ~~V"))
        ]
        for row in (v1, v2a):
            self.assertNotIn("~~", row)
        self.assertIn("qualified only at the simulated point VRO = 1.4 V", v2a)
        self.assertIn("VRO = 1.8 V stays outside the ratified window", v2a)
        self.assertIn("Nothing is claimed above 1.4 V", v2a)
        self.assertIn("#81", v2a)
        self.assertIn("V2B. High-supply isolation", v2b)
        for cell in v2b.strip("|").split("|"):
            self.assertIn("~~", cell.strip())
        self.assertIn("not commissioned", v2b)
        index = (ROOT / "spec/README.md").read_text()
        entry = next(
            line
            for line in index.splitlines()
            if "0002-oscillator-vro-window.md" in line
        )
        self.assertNotIn("proposed", entry)
        self.assertNotIn(
            "puts the choice to the operator", (CELL / "vro-window.md").read_text()
        )
        self.assertIn(
            WINDOW.BUDGET_ROW, (ROOT / "spec/selection-readout.md").read_text()
        )
