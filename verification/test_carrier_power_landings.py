"""Check the populated carrier's pad-ring landing selection on its 0.5 nm grid."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))
from repair_carrier_power import north_south_landing


class CarrierLandingTests(unittest.TestCase):
    def test_fits_the_populated_stripe_gap(self):
        # pad2 finger 2 faces the north end of one stripe and the side of another.
        stripes = [(3912640, 823920, 3912640, 3788000),
                   (3924440, 770520, 3924440, 3788000)]
        self.assertEqual(north_south_landing(3918470, 795520, 10, stripes), (3918480, 2))

    def test_preserves_2x2_array_when_space_permits(self):
        self.assertEqual(north_south_landing(20000, 10000, 10, []), (20000, 4))
        self.assertEqual(north_south_landing(20000, 10000, 10, [(14500, 0, 14500, 20000)]),
                         (20960, 4))

    def test_rejects_a_stripe_which_covers_the_finger(self):
        with self.assertRaisesRegex(ValueError, "No legal landing"):
            north_south_landing(10000, 20000, 4, [(10000, 0, 10000, 50000)])
