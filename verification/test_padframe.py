"""The north pad plan preserves each physical opening and its orientation."""
from pathlib import Path
import tempfile
import unittest

import klayout.db as db

from layout.padframe.check import ANALOG, BIDIR, PAD, compare, inventory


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


    def test_real_gds_reader_transforms_rectangles_and_detects_a_one_nm_displacement(self):
        def write(path, placements, shift=0):
            layout = db.Layout()
            layout.dbu = 0.001
            top = layout.create_cell("chip_top")
            top.shapes(layout.layer(0, 0)).insert(db.Box(-1000, -1000, 10000, 2000))
            opening = layout.layer(37, 0)
            masters = {}
            for (x, y), (name, _, _) in placements.items():
                if name not in masters:
                    cell = layout.create_cell(name)
                    cell.shapes(opening).insert(db.Box(-10, -20, 10, 20))
                    masters[name] = cell
                dx = 100*x + (shift if (x,y) == (9,1) else 0)
                orientation = db.Trans.R180 if y else db.Trans.R0
                top.insert(db.CellInstArray(masters[name].cell_index(), db.Trans(orientation, dx, 1000*y)))
            layout.write(str(path))

        with tempfile.TemporaryDirectory() as directory:
            base, candidate, displaced = (Path(directory) / f"{name}.gds" for name in ("base", "candidate", "displaced"))
            write(base, self.base)
            write(candidate, self.candidate)
            write(displaced, self.candidate, shift=1)
            reference = inventory(base)
            report = compare(reference, inventory(candidate))
            self.assertEqual(report["bond_openings"], 74)
            self.assertEqual(report["substitutions"][-1]["center_nm"], [900, 1000])
            with self.assertRaisesRegex(ValueError, "bond centers"):
                compare(reference, inventory(displaced))
