"""Check the isolated-bank fixture stimulus and its recorded nominal readback."""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
from measure_ring_kelvin import CODES, selector_pin


class CarrierKelvinStartup(unittest.TestCase):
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

    def test_both_force_leads_and_sense_voltages_at_all_eight_addresses(self):
        where = FLOW / "isolated-ring"
        report = json.loads((where / "kelvin-injection.json").read_text())
        self.assertEqual(report["carrier_sha256"], json.loads((where / "package.json").read_text())["gds_sha256"])
        runs = report["startup"]["select_then_bias"]["selected"]
        self.assertEqual(set(map(int, runs)), set(CODES))
        for rows in runs.values():
            self.assertEqual([r["injected_a"] for r in rows], [0, 1e-6, -1e-6])
            self.assertAlmostEqual(rows[0]["dut_voltage_v"], 1.4, delta=60e-6)
            for r in rows:
                for pin in ("force_high_a", "force_return_a"):
                    self.assertAlmostEqual(r[pin] - rows[0][pin], r["injected_a"], delta=0.11e-9)
                for pin in ("sense_high_error_v", "sense_return_error_v"):
                    self.assertLess(abs(r[pin]), 0.16e-6)
        fault = report["startup"]["simultaneous_ramp"]["selected"]
        for code in (994, 995, 996, 999):
            self.assertLess(fault[str(code)][0]["dut_voltage_v"], 0.82)
            self.assertGreater(fault[str(code)][0]["force_return_a"], 60e-6)
