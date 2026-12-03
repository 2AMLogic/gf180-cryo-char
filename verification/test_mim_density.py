"""Die-level density bound behind the 175 um perimeter-window pitch."""
import json
from pathlib import Path
import runpy
import unittest

MIM = Path(__file__).resolve().parents[1] / "layout/mim"
D = runpy.run_path(str(MIM / "die_density.py"))
DIE_LEVEL = {"DCF.1b", "PL.8", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT.3"}


class DieDensityTests(unittest.TestCase):
    def test_committed_record_matches_its_inputs(self):
        record = json.loads((MIM / "die-density.json").read_text())
        self.assertEqual(record, D["build"]())
        pdk_short = json.loads((MIM.parent / "toolchain.json").read_text())["wafer_space"]["pdk"]["open_pdks_commit"][:7]
        self.assertIn(f"open_pdks {pdk_short}", record["deck"])

    def test_rule_set_matches_what_unfilled_streams_report(self):
        self.assertEqual({r for r, _, _ in D["RULES"]}, DIE_LEVEL)
        verified = json.loads((MIM / "verification.json").read_text())
        for code in D["PERIMETER_CODES"]:
            self.assertEqual(set(verified[code]["die_level_density_reported"]), DIE_LEVEL)
            self.assertEqual(verified[code]["drc_violations"], 0)
        for code in ("452", "453"):
            self.assertEqual(verified[code]["die_level_density_reported"], [])

    def test_selected_pitch_keeps_every_rule_in_the_worst_case(self):
        record = json.loads((MIM / "die-density.json").read_text())
        self.assertTrue(record["pitches"]["175"]["all_pass"])
        for row in record["pitches"]["175"]["rules"]:
            self.assertGreater(row["margin_points"], 3)

    def test_wider_pitch_scaling_reproduces_the_260_um_outlines(self):
        # README of the 260 um build: 1,277.0 x 1,036.2 and 1,280.8 x 1,040.0 um.
        built = D["outlines_um"](json.loads((MIM / "power-grid.json").read_text()))
        for code, size in (("454", (1277.0, 1036.2)), ("455", (1280.8, 1040.0))):
            w, h = built[code]
            self.assertAlmostEqual(w + 4 * 85, size[0], places=3)
            self.assertAlmostEqual(h + 3 * 85, size[1], places=3)

    def test_built_metal2_bounds_credit_fill_in_both_layouts(self):
        record = D["build"]()
        areas = json.loads(D["METAL2_AREAS"].read_text())
        for digest, area in D["measure_metal2"](MIM, 175).items():
            self.assertEqual(area, areas[digest])
        with self.assertRaisesRegex(ValueError, "differs from the 260 µm manifest"):
            D["measure_metal2"](MIM, 260)
        for pitch, total, bound in (("175", 44506, 34.0506), ("260", 1061979, 33.2200)):
            with self.subTest(pitch=pitch):
                measured = record["pitches"][pitch]["measured_metal2"]
                self.assertEqual(sum(measured["area_um2_by_code"].values()), total)
                self.assertAlmostEqual(measured["die_lower_bound_percent"], bound, places=4)

    def test_negative_control_a_footprint_that_is_too_large_fails(self):
        _, ratios = D["template_ratios"]()
        share, rows = D["evaluate"](ratios, 100.0, 40.0)
        self.assertEqual(share, 40.0)
        self.assertFalse(any(r["pass"] for r in rows))

    def test_proportional_model_and_binding_die_density_budget(self):
        record = json.loads((MIM / "die-density.json").read_text())
        budget = record["die_density_budget"]
        self.assertEqual(budget["binding_rule"], "M2.4")
        self.assertAlmostEqual(budget["worst_case_mim_share_percent"], 66.7, places=1)
        self.assertAlmostEqual(budget["proportional_mim_share_percent"], 27.68, places=2)
        m2_175 = next(r for r in record["pitches"]["175"]["rules"] if r["rule"] == "M2.4")
        self.assertAlmostEqual(m2_175["proportional_percent"], 38.3175, places=3)
        self.assertAlmostEqual(m2_175["proportional_margin_points"], 8.3175, places=3)

    def test_selection_abstract_delta_matches_superseded_260_um_pitch(self):
        # layout/selection/mim-abstract.json on main carries the superseded 260 um outlines.
        abstract = json.loads((MIM.parent / "selection/mim-abstract.json").read_text())["macros"]
        built = D["outlines_um"](json.loads((MIM / "power-grid.json").read_text()))
        for code in ("452", "453"):
            w_nm, h_nm = abstract[f"mim_{code}_kelvin"]["size_nm"]
            self.assertAlmostEqual(w_nm / 1000.0, built[code][0], places=3)
            self.assertAlmostEqual(h_nm / 1000.0, built[code][1], places=3)
        for code in D["PERIMETER_CODES"]:
            w_nm, h_nm = abstract[f"mim_{code}_kelvin"]["size_nm"]
            self.assertAlmostEqual(w_nm / 1000.0 - built[code][0], 4 * 85.0, places=3)
            self.assertAlmostEqual(h_nm / 1000.0 - built[code][1], 3 * 85.0, places=3)
