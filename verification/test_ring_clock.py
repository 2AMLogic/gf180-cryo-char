"""Check the ring bench reports an unsupported PDK source as a usage error."""

import argparse
from pathlib import Path
import subprocess
import sys
import unittest

from sim.readout import ring_clock

CLI = Path(__file__).resolve().parents[1] / "sim/readout/ring_clock.py"


class RingClockCli(unittest.TestCase):
    def test_unsupported_family_prints_usage_and_exits_2(self):
        run = subprocess.run(
            [
                sys.executable,
                str(CLI),
                "12t",
                "typical",
                "25",
                "3.3",
                "--pdk",
                "/nonexistent",
                "--pdk-source",
                "wafer-space",
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertIn("usage:", run.stderr)
        self.assertIn("wafer-space does not supply the 12t library", run.stderr)
        self.assertNotIn("Traceback", run.stderr)

    def test_unsupported_family_still_raises_value_error_from_simulate(self):
        args = argparse.Namespace(pdk_source="wafer-space", family="12t")
        with self.assertRaisesRegex(ValueError, "does not supply the 12t library"):
            ring_clock.simulate(args, Path("/nonexistent"))
