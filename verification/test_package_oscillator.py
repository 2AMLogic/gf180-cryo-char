"""Controls for the active-ring, package-mode and divider waveform checks."""

import sys
import unittest
from pathlib import Path

FLOW = Path(__file__).resolve().parents[1] / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
from measure_package_oscillator import reduce_wave


def waveform(read):
    rows = []
    for i in range(901):
        time = i * 1e-8
        raw = 1.2 if i % 20 >= 10 else 0
        clock = 3.3 if raw and read else 0
        divider = 3.3 if read and (i + 10) % 40 >= 20 else 0
        select = 3.3 if read else 0
        rows.append([time, -1e-6, 1e-6, 1.2, 0, 1.2, 0, clock, raw,
                     select, select, 3.3 - select, divider, 0.2e-6])
    return rows


class PackageModes(unittest.TestCase):
    def test_nominal_and_mode_faults(self):
        released = waveform(False)
        result = reduce_wave(released, "released")
        self.assertAlmostEqual(result["frequency_hz"] / 1e6, 5)
        self.assertEqual(result["divider_toggles"], 0)
        self.assertAlmostEqual(result["force_high_a"], 1e-6)
        self.assertAlmostEqual(result["bank_vprog_a"], 0.2e-6)
        high = waveform(True)
        self.assertGreater(reduce_wave(high, "high")["clock_periods_with_one_toggle"], 2)
        for row in released:
            row[7] = 3.3
        with self.assertRaisesRegex(ValueError, "isolate"):
            reduce_wave(released, "released")
        for row in high:
            row[12] = 0
        with self.assertRaisesRegex(ValueError, "divider"):
            reduce_wave(high, "high")
