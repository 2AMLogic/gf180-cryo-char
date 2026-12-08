"""Decision 0007: the five transistor arrays are cut from the Run 3 block and recorded as
deferred. The map's marked rows are exactly the five banks' codes and each keeps the built
target of its archived master, the switch-bank record repeats the rows, the decision's own
table names the same codes, and the attestation envelopes carry the map's current digest."""

import hashlib
import importlib.util
import json
import re
import unittest
from pathlib import Path

from spec import structure_map

ROOT = Path(__file__).resolve().parents[1]
DECISION = ROOT / "spec/0007-run3-array-deferral.md"
PHRASE = "**Run 3: cut and code reserved, deferred**"
REASON = "proposed, conditional on no installed, clean route at the 2026-12-08 cutoff; none at e9bb7c51"
MARKER = f"{PHRASE} ({REASON}; [Decision 0007](0007-run3-array-deferral.md))"
BANKS = {"nthin": (1, 80), "pthin": (81, 152), "nthick": (249, 304), "pthick": (305, 360),
         "nnative": (361, 400)}
DEFERRED = {code for first, last in BANKS.values() for code in range(first, last + 1)}
ENVELOPES = ("signoff/attest/item9-digital.envelope.json", "signoff/attest/item10.envelope.json")


def marked_rows():
    return {code: row for code, row in structure_map.read_map().items() if row.target.endswith(MARKER)}


def decision_stages():
    stages = {}
    for line in DECISION.read_text().splitlines():
        match = re.match(r"^\| `array-(\w+)` \| (\d+)–(\d+) \| (\d+) \| (\d+) \| `(\w+)` \| `dut_array_\w+` \|$", line)
        if match:
            family, first, last, structures, nets, master = match.groups()
            stages[family] = (int(first), int(last), int(structures), int(nets), master)
    return stages


class Run3ArrayDeferral(unittest.TestCase):
    def test_the_marked_rows_are_the_five_array_banks(self):
        rows = marked_rows()
        self.assertEqual(set(rows), DEFERRED)
        for code, row in rows.items():
            family = next(name for name, (first, last) in BANKS.items() if first <= code <= last)
            with self.subTest(code=code):
                self.assertEqual((row.worksheet, row.module.split("/")[0]), ("FETModules", family))

    def test_a_marked_row_keeps_the_built_target_of_its_master(self):
        interface = json.loads((ROOT / "design/array-banks/interface.json").read_text())
        rows = marked_rows()
        for bank in interface["banks"].values():
            for cell in bank["cells"].values():
                built = (f"{cell['model']}, {cell['w_um']:g} × {cell['l_um']:g}, nf=1; "
                         "single device in addressed array")
                with self.subTest(code=cell["code"]):
                    self.assertEqual(rows[cell["code"]].target, built + "; " + MARKER)

    def test_the_array_bank_generator_still_builds_every_marked_row(self):
        generator = ROOT / "design" / "array-banks" / "generate.py"
        try:
            spec = importlib.util.spec_from_file_location("array_banks_generate", generator)
            generate = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(generate)
        except ImportError:  # the pinned klt install brings the klayout binding
            self.skipTest("the array-bank generator needs klayout")
        for code, row in marked_rows().items():
            entry = dict(code=code, module=row.module.split("/")[0], target=row.target, terminals=row.terminals)
            with self.subTest(code=code):
                self.assertEqual(generate.classify(entry)[0], "built")

    def test_the_switch_bank_record_repeats_each_marked_row(self):
        rows = marked_rows()
        record = json.loads((ROOT / "layout/selection/switch-banks.json").read_text())
        seen = set()
        for bank in record["banks"].values():
            for member in bank["members"].values():
                code = member["address"] & 511
                if code in rows:
                    seen.add(code)
                    self.assertEqual(member["map_status"], rows[code].target, member["address"])
        self.assertEqual(seen, DEFERRED)

    def test_the_decision_names_the_same_codes_structures_and_masters(self):
        stages = decision_stages()
        self.assertEqual({name: (first, last) for name, (first, last, _, _, _) in stages.items()}, BANKS)
        for family, (first, last, structures, nets, master) in stages.items():
            with self.subTest(family=family):
                self.assertEqual(structures, last - first + 1)
                self.assertEqual(nets, structures * (4 if family.startswith("p") else 3))
                self.assertEqual(master, f"array_{family}")
                self.assertTrue((ROOT / "design/array-banks" / f"{master}.gds").is_file())
        totals = re.search(r"^\| All five \| \| ([\d,]+) \| ([\d,]+) \| \| \|$", DECISION.read_text(), re.M)
        self.assertIsNotNone(totals)
        self.assertEqual(tuple(int(value.replace(",", "")) for value in totals.groups()),
                         (sum(s[2] for s in stages.values()), sum(s[3] for s in stages.values())))
        for text in (PHRASE, REASON, "codes 1 to 152 and 249 to 400"):
            self.assertIn(text, DECISION.read_text(), f"the decision does not state {text!r}")

    def test_the_attestation_envelopes_carry_the_map(self):
        digest = "sha256:" + hashlib.sha256(structure_map.MAP.read_bytes()).hexdigest()
        for name in ENVELOPES:
            entries = [check for check in json.loads((ROOT / name).read_text())["attestation"]["checks"]
                       if check.get("path") == "spec/structure-map.md"]
            with self.subTest(envelope=name):
                self.assertEqual([(entry["check"], entry["passed"], entry["content_hash"]) for entry in entries],
                                 [("present", True, digest)])


if __name__ == "__main__":
    unittest.main()
