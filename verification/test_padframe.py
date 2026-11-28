"""The north pad plan preserves each physical opening and its orientation."""
import unittest

from layout.padframe.check import ANALOG, BIDIR, PAD, compare


class PadFrameTests(unittest.TestCase):
    def setUp(self):
        north = [ANALOG] * 2 + [BIDIR] * 6 + [PAD + "dvss", BIDIR]
        south = [BIDIR] * 64
        self.base = {(x, y): (master, str((x, y)), "r0")
                     for y, row in enumerate([south, north])
                     for x, master in enumerate(row)}
        self.candidate = self.base.copy()
        for x in (2, 3, 4, 5, 6, 7, 9):
            self.candidate[x, 1] = (ANALOG, *self.base[x, 1][1:])

    def check(self, candidate):
        return compare(("die", self.base), ("die", candidate))

    def test_accepts_all_seven_intended_substitutions(self):
        report = self.check(self.candidate)
        self.assertEqual(report["bond_openings"], 74)
        self.assertEqual([s["center_nm"] for s in report["substitutions"]],
                         [[x, 1] for x in (2, 3, 4, 5, 6, 7, 9)])

    def test_rejects_a_missing_substitution_or_changed_supply_pad(self):
        for point, value in (((9, 1), self.base[9, 1]),
                             ((8, 1), (ANALOG, *self.base[8, 1][1:]))):
            with self.subTest(point=point), self.assertRaisesRegex(ValueError, "Wrong pad"):
                self.check({**self.candidate, point: value})

    def test_rejects_movement_even_if_pad_counts_match(self):
        pads = self.candidate.copy()
        pads[99, 1] = pads.pop((9, 1))
        with self.assertRaisesRegex(ValueError, "bond centers"):
            self.check(pads)
        kind, box, _ = self.candidate[9, 1]
        with self.assertRaisesRegex(ValueError, "orientation"):
            self.check({**self.candidate, (9, 1): (kind, box, "m0")})
