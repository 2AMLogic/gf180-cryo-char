"""The north pad plan preserves each physical opening and its orientation."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import klayout.db as db

from layout.padframe.check import ANALOG, BIDIR, PAD, compare, inventory
from layout.padframe import check_masters


REPO = Path(__file__).resolve().parents[1]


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


class PadMastersTests(unittest.TestCase):
    MASTERS = (
        "gf180mcu_fd_io__asig_5p0",
        "gf180mcu_fd_io__bi_24t",
        "gf180mcu_fd_io__cor",
        "gf180mcu_fd_io__dvdd",
        "gf180mcu_fd_io__dvss",
        "gf180mcu_fd_io__fill1",
        "gf180mcu_fd_io__fill10",
        "gf180mcu_fd_io__fill5",
        "gf180mcu_fd_io__fillnc",
        "gf180mcu_fd_io__in_c",
        "gf180mcu_fd_io__in_s",
    )

    def _write_frame(self, path, *, substituted=False, mutate_filler=False, drop_one=False):
        layout = db.Layout()
        layout.dbu = 0.001
        top = layout.create_cell("chip_top")
        opening = layout.layer(37, 0)
        metal = layout.layer(34, 0)
        cells = {}
        for index, name in enumerate(self.MASTERS):
            cell = layout.create_cell(name)
            cell.shapes(metal).insert(db.Box(0, 0, 100 + index, 100))
            if name in (ANALOG, BIDIR):
                cell.shapes(opening).insert(db.Box(-10, -20, 10, 20))
            if mutate_filler and name == PAD + "fill1":
                cell.shapes(metal).insert(db.Box(200, 0, 220, 20))
            cells[name] = cell

        # 7 substituted north pads + 10 remaining masters + 1123 fill1 placements = 1140 total
        substitutions = []
        for i in range(7):
            dx = 1000 * (i + 1)
            master = ANALOG if substituted else BIDIR
            top.insert(db.CellInstArray(cells[master].cell_index(), db.Trans(db.Trans.R0, dx, 5000)))
            substitutions.append({"planned_analog_index": i + 2, "center_nm": [dx, 5000]})

        for offset, name in enumerate(self.MASTERS):
            if name == PAD + "fill1":
                continue
            top.insert(db.CellInstArray(cells[name].cell_index(), db.Trans(db.Trans.R0, 100 * offset, 1000)))

        filler_count = 1123 - (1 if drop_one else 0)
        fill1 = cells[PAD + "fill1"].cell_index()
        for idx in range(filler_count):
            top.insert(db.CellInstArray(fill1, db.Trans(db.Trans.R0, 10 * idx, 2000)))

        layout.write(str(path))
        return substitutions

    def test_compare_masters_accepts_matching_frame_and_rejects_faults_under_python_O(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ref = root / "ref.gds"
            good = root / "good.gds"
            bad_geom = root / "bad_geom.gds"
            bad_count = root / "bad_count.gds"
            comparison = root / "comparison.json"
            report = root / "io-masters.json"

            substitutions = self._write_frame(ref, substituted=False)
            self._write_frame(good, substituted=True)
            self._write_frame(bad_geom, substituted=True, mutate_filler=True)
            self._write_frame(bad_count, substituted=True, drop_one=True)
            comparison.write_text(json.dumps({"substitutions": substitutions}))

            result = check_masters.compare_masters(ref, good, comparison)
            self.assertEqual(result["placement_count"], 1140)
            self.assertEqual(result["unique_masters"], 11)
            self.assertEqual(result["substituted_north_pads"], 7)
            self.assertTrue(all(result["master_geometries_equal"].values()))
            self.assertEqual(result["gds_sha256"]["reference"], hashlib.sha256(ref.read_bytes()).hexdigest())
            self.assertEqual(result["gds_sha256"]["configured"], hashlib.sha256(good.read_bytes()).hexdigest())

            with self.assertRaisesRegex(ValueError, "gf180mcu_fd_io__fill1"):
                check_masters.compare_masters(ref, bad_geom, comparison)

            with self.assertRaisesRegex(ValueError, "I/O placement mismatch"):
                check_masters.compare_masters(ref, bad_count, comparison)

            # Verify CLI rejects modified filler geometry even with Python -O (asserts disabled)
            script = REPO / "layout/padframe/check_masters.py"
            proc = subprocess.run(
                [sys.executable, "-O", str(script), str(ref), str(bad_geom), str(comparison), str(report)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("gf180mcu_fd_io__fill1", proc.stderr)
            self.assertFalse(report.exists())

            proc_ok = subprocess.run(
                [sys.executable, "-O", str(script), str(ref), str(good), str(comparison), str(report)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_ok.returncode, 0, proc_ok.stderr)
            self.assertEqual(json.loads(report.read_text()), result)


class CommittedPadFrameEvidenceTests(unittest.TestCase):
    def test_build_comparison_and_precheck_records_match_same_gds(self):
        build_record = json.loads(
            (REPO / "layout/build/records/20261129-013754-fea37fc-north-analog/record.json").read_text()
        )
        precheck_record = json.loads(
            (REPO / "layout/precheck/records/20261130-212834-e210793-north-analog/record.json").read_text()
        )
        pad_dir = REPO / "layout/padframe/records/20261129-fea37fc-north-analog"
        comparison = json.loads((pad_dir / "comparison.json").read_text())
        displaced = json.loads((pad_dir / "displaced.json").read_text())
        masters = json.loads((pad_dir / "io-masters.json").read_text())

        gds_sha = build_record["gds"]["sha256"]
        self.assertEqual(build_record["status"], "pass")
        self.assertTrue(build_record["checks"]["pad_plan_matches_pin"])
        self.assertEqual(comparison["gds_sha256"]["candidate"], gds_sha)
        self.assertEqual(displaced["candidate_sha256"], gds_sha)
        self.assertEqual(masters["gds_sha256"]["configured"], gds_sha)
        self.assertEqual(precheck_record["input"]["sha256"], gds_sha)
        self.assertEqual(precheck_record["input"]["bytes"], build_record["gds"]["bytes"])
        self.assertEqual(precheck_record["status"], "pass")
        self.assertEqual(
            precheck_record["metrics"],
            {
                "klayout__antenna_error__count": 0,
                "klayout__density_error__count": 0,
                "klayout__drc_error__count": 0,
                "klayout__zero_area_polygons__count": 0,
                "magic__drc_error__count": 0,
            },
        )
