import csv
import hashlib
import itertools
import json
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
MIM = ROOT / "layout/mim"
SPECIMENS = {"452": (5, 40), "453": (5, 40), "454": (3920, 5), "455": (1620, 10)}
NIST_BY_CODE = {
    "452": "AreaMIMC1",
    "453": "AreaMIMC2",
    "454": "PeriMIMC1",
    "455": "PeriMIMC2",
}


class MimSpecimensTest(unittest.TestCase):
    def test_model_pins_cover_staged_sources_and_reject_dependency_drift(self):
        with patch.object(sys, "path", [str(MIM), *sys.path]):
            measure = runpy.run_path(str(MIM / "measure.py"))
        record = sorted((MIM / "records").glob("*/sim.envelope.json"))[-1]
        staged = json.loads(record.read_bytes())["environment"]["staged_model_inputs"]
        pins = measure["MODELS"]
        verify = measure["verified_staged_model_hashes"]
        self.assertEqual(verify(staged, pins), pins)
        for name in ("sm141064.spice", "sm141064_mim.spice"):
            with self.subTest(dependency=name):
                others = [entry for entry in staged if entry["name"] != name]
                source = next(entry for entry in staged if entry["name"] == name)
                with self.assertRaisesRegex(ValueError, name):
                    verify([*others, {**source, "source_sha256": "0" * 64}], pins)
                with self.assertRaisesRegex(ValueError, name):
                    verify(others, pins)

    def test_streams_and_physical_evidence(self):
        evidence = json.loads((MIM / "verification.json").read_text())
        self.assertEqual(set(evidence), set(SPECIMENS))
        self.assertEqual(len({r["sha256"] for r in evidence.values()}), 4)
        for code, (count, side) in SPECIMENS.items():
            with self.subTest(code=code):
                row = evidence[code]
                gds = (MIM / f"mim_{code}.gds").read_bytes()
                self.assertGreater(len(gds), 0)
                self.assertEqual(hashlib.sha256(gds).hexdigest(), row["sha256"])
                self.assertEqual((row["units"], row["unit_side_um"]), (count, side))
                self.assertEqual(row["total_plate_area_um2"], count * side**2)
                self.assertEqual(row["total_plate_perimeter_um"], count * 4 * side)
                self.assertEqual(set(row["compared"]), {"A", "P"})
                for item, total in (("pins", 2), ("nets", 2), ("devices", count)):
                    self.assertEqual(row["lvs"][item], dict(layout=total, matched=total, reference=total))
                self.assertEqual(row["open_lvs"]["nets"]["layout"], 3)
                self.assertLess(row["open_lvs"]["devices"]["matched"], count)
                expected = 771 if code in ("454", "455") else 763  # unfilled: plus 8 die-level density rules
                self.assertEqual((row["drc_categories"], row["drc_violations"]), (expected, 0))
                self.assertEqual((row["curated_categories"], row["curated_violations"]), (25, 0))
                for deck, categories in (("drc", expected), ("curated", 25)):
                    coverage = row[f"{deck}_coverage"]
                    self.assertTrue(coverage["known"])
                    self.assertEqual(len(set(coverage["checked"])), categories)
                curated = row["curated_coverage"]
                self.assertTrue(curated["deck_scope"])
                self.assertTrue(curated["inapplicable"])
                self.assertTrue(curated["layers_in_stream_without_rules"])
                density = {"DCF.1b", "PL.8", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT.3"}
                findings = row["drc_rule_counts"]
                self.assertEqual(set(findings), density if code in ("454", "455") else set())
                self.assertTrue(all(count > 0 for count in findings.values()))
                self.assertEqual(sorted(findings), row["die_level_density_reported"])

    def test_extracted_ac_grid(self):
        with (MIM / "measurements.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        for row in rows:
            self.assertEqual(row["same_stack_replicate_of"], "452" if row["code"] == "453" else "")
        cases = list(itertools.product(
            SPECIMENS, ("mimcap_ff", "mimcap_typical", "mimcap_ss"),
            ("-40", "25", "125"), ("0", "1.65", "3.3"),
        ))
        keys = [(r["code"], r["mim_corner"], r["temp_c"], r["bias_v"]) for r in rows]
        self.assertCountEqual(keys, cases)
        capacitance = {key: float(row["capacitance_pf"]) for key, row in zip(keys, rows)}
        for (code, corner, temp, bias), value in capacitance.items():
            with self.subTest(code=code, corner=corner, temp=temp, bias=bias):
                count, side = SPECIMENS[code]
                area = count * side**2
                perim = count * 4 * side
                nom_pf = 1.99e-3 * area + 2.383e-4 * perim
                self.assertTrue(0.89 * nom_pf < value < 1.11 * nom_pf)
                # Pinned sm141064_mim.spice comments out the voltage-dependent capacitor,
                # so all three DC biases return bit-identical capacitance per (code, corner, T).
                self.assertEqual(value, capacitance[code, corner, temp, "0"])
                if code == "452":
                    self.assertAlmostEqual(value, capacitance["453", corner, temp, bias])

    def test_klt_sim_batch_record_and_toolchain(self):
        toolchain = json.loads((ROOT / "layout/toolchain.json").read_text())
        self.assertIn("sim", toolchain["macro"]["klt_required_commands"])

        records = sorted((MIM / "records").glob("*/manifest.json"))
        self.assertGreaterEqual(len(records), 1)
        rec_dir = records[-1].parent
        manifest = json.loads((rec_dir / "manifest.json").read_text())
        self.assertEqual(manifest["record_id"], rec_dir.name)
        envelope_bytes = (rec_dir / manifest["envelope_file"]).read_bytes()
        self.assertEqual(hashlib.sha256(envelope_bytes).hexdigest(), manifest["envelope_sha256"])
        envelope = json.loads(envelope_bytes)

        self.assertEqual(envelope["status"], "pass")
        self.assertEqual((envelope["corner_count"], envelope["passed"]), (27, 27))
        self.assertEqual((envelope["failed"], envelope["errored"], envelope["inconclusive"]), (0, 0, 0))
        self.assertEqual(envelope["diagnostic_counts"]["corners_with_diagnostics"], 0)
        self.assertEqual(envelope["environment"]["netlist_identity"], manifest["netlist_identity"])
        self.assertEqual(envelope["environment"]["backend"]["resolved"], "batch")
        remote = envelope["environment"]["remote"]
        self.assertEqual(remote["state"], "done")
        self.assertTrue(remote["job_id"])
        self.assertEqual(remote["job_id"], manifest["remote_job_id"])

        verified = json.loads((MIM / "verification.json").read_text())
        closure_shas = {entry["sha256"] for entry in envelope["environment"]["netlist_closure"]}
        self.assertEqual(set(manifest["structures"]), set(NIST_BY_CODE.values()))
        rollup_by_name = {m["name"]: m for m in envelope["measurements"]}
        self.assertEqual(set(rollup_by_name), set(NIST_BY_CODE.values()))

        with (MIM / "measurements.csv").open() as stream:
            csv_caps = {
                (r["code"], r["mim_corner"], r["temp_c"], r["bias_v"]): float(r["capacitance_pf"])
                for r in csv.DictReader(stream)
            }

        for code, nist_id in NIST_BY_CODE.items():
            with self.subTest(nist_id=nist_id):
                entry = manifest["structures"][nist_id]
                self.assertEqual(entry["select_code"], int(code))
                self.assertEqual(entry["gds_sha256"], verified[code]["sha256"])
                self.assertIn(entry["extracted_spice_sha256"], closure_shas)
                self.assertEqual(rollup_by_name[nist_id]["spec_row"], code)
                self.assertEqual(rollup_by_name[nist_id]["status"], "pass")
                self.assertEqual(len(entry["points"]), 27)
                for pt in entry["points"]:
                    key = (code, pt["mim_corner"], str(pt["temp_c"]), str(pt["bias_v"]))
                    self.assertAlmostEqual(pt["capacitance_pf"], csv_caps[key], places=6)

        for corner in envelope["corners"]:
            proc = corner["process"]
            temp = str(int(corner["temperature_c"]) if float(corner["temperature_c"]).is_integer() else corner["temperature_c"])
            bias = corner["supply_v"]["vbias"]
            bias_s = str(int(bias) if float(bias).is_integer() else bias)
            by_name = {m["name"]: m["value"] for m in corner["measurements"]}
            for code, nist_id in NIST_BY_CODE.items():
                self.assertAlmostEqual(by_name[nist_id], csv_caps[code, proc, temp, bias_s], places=6)
