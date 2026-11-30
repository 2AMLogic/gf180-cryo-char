import hashlib
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
CELL = ROOT / "design/isolated-fets"
INHERENT = {
    "nplus.enclosing.comp.1": 1,
    "nplus.space.pcomp.1": 1,
    "pplus.enclosing.comp.1": 1,
    "pplus.space.ncomp.1": 1,
}
DENSITY = {"DCF.1b", "DCF.1d", "PL.8", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT.3"}
PAIR = {"d": 1, "g": 2, "s": 3, "b": 4}


def map_rows():
    """The isolated-transistor rows of the structure map, as the generator reads them."""
    out = {}
    for line in (ROOT / "spec/structure-map.md").read_text().splitlines():
        if "| ISOFETs!" not in line:
            continue
        code, _, _, _, geometry, _, target = (
            entry.strip() for entry in line.strip("|").split("|")
        )
        model, width, length = re.match(r"(\w+), ([\d.]+) × ([\d.]+)", target).groups()
        source = re.match(r"W=([\d.]+) L=([\d.]+)", geometry).groups()
        out[int(code)] = (
            model,
            float(width),
            float(length),
            float(source[0]),
            float(source[1]),
        )
    return out


class IsolatedFets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((CELL / "verification.json").read_text())
        cls.rows = map_rows()

    def test_map_rows_are_the_sixteen_isolated_transistors(self):
        self.assertEqual(sorted(self.rows), list(range(401, 417)))
        for code, (model, width, _, source_w, _) in self.rows.items():
            self.assertIn(model, ("nfet_03v3", "pfet_03v3", "nfet_06v0", "pfet_06v0"))
            if code in (401, 403):
                self.assertEqual((source_w, width), (0.36, 0.42))

    def test_committed_streams_match_the_record(self):
        sha = self.record["sha256"]
        self.assertEqual(len(sha), 18)
        for name, digest in sha.items():
            path = CELL / name
            self.assertTrue(path.exists(), name)
            self.assertEqual(
                hashlib.sha256(path.read_bytes()).hexdigest(), digest, name
            )

    def test_reference_netlist_is_generated_from_the_map_rows(self):
        built = sorted(int(c) for c in self.record["cells"])
        pins = [f"c{code}_{t}" for code in built for t in PAIR]
        lines = [".subckt isofet_bank " + " ".join(pins)]
        for code in built:
            model, width, length, _, _ = self.rows[code]
            lines.append(
                f"M{code} c{code}_d c{code}_g c{code}_s c{code}_b "
                f"{model} L={length:g}U W={width:g}U"
            )
        lines.append(".ends")
        spice = [
            line
            for line in (CELL / "isofet_bank.spice").read_text().splitlines()
            if not line.startswith("*")
        ]
        self.assertEqual(spice, lines)
        self.assertNotIn("vdd", pins[0])
        self.assertNotRegex(" ".join(pins), r"_x\b")

    def test_every_code_is_built_and_extracted_at_its_target(self):
        self.assertEqual(self.record["cut"], {})
        self.assertEqual(
            sorted(int(c) for c in self.record["cells"]), list(range(401, 417))
        )
        for text, cell in self.record["cells"].items():
            code = int(text)
            model, width, length, source_w, source_l = self.rows[code]
            with self.subTest(code=code):
                self.assertEqual(cell["status"], "built")
                self.assertEqual(cell["model"], model)
                self.assertEqual(
                    (cell["target_w_um"], cell["target_l_um"]), (width, length)
                )
                self.assertEqual(
                    (cell["source_w_um"], cell["source_l_um"]), (source_w, source_l)
                )
                self.assertEqual(
                    (cell["extracted_w_um"], cell["extracted_l_um"]), (width, length)
                )
                self.assertEqual(cell["terminals"], {t: f"c{code}_{t}" for t in PAIR})
                self.assertEqual(
                    set(cell["pins"]),
                    set(PAIR) | ({"vdd", "vss"} if model.startswith("nfet") else set()),
                )
                for x, y in cell["pins"].values():
                    self.assertEqual((x % 5, y % 5), (0, 0))

    def test_isolated_nmos_shows_three_nets_and_pmos_one_well(self):
        isolated = 0
        for text, cell in self.record["cells"].items():
            code = int(text)
            wells = cell["well_connections"]
            if cell["model"].startswith("nfet"):
                isolated += 1
                self.assertEqual(wells["dnwell"], ["vdd"])
                self.assertEqual(wells["lvpwell"], [f"c{code}_b"])
                self.assertGreaterEqual(wells["guard_contacts"], 50)
                self.assertIn("dnwell", cell["wells"])
            else:
                self.assertIsNone(wells)
                self.assertNotIn("dnwell", cell["wells"])
        self.assertEqual(isolated, 8)

    def test_each_cell_passes_both_decks_up_to_the_primitive_marker(self):
        for code, cell in self.record["cells"].items():
            with self.subTest(code=code):
                drc = cell["drc"]
                self.assertEqual(drc["native"]["violations"], 0)
                self.assertEqual(drc["native"]["decks"], "all,-density")
                self.assertEqual(drc["native"]["rule_categories"], 763)
                self.assertEqual(drc["curated"]["rules"], INHERENT)
        for model, rules in self.record["controls"].items():
            self.assertEqual(rules, INHERENT, model)
        self.assertEqual(len(self.record["controls"]), 4)

    def test_bank_record(self):
        bank = self.record["bank"]
        self.assertEqual(bank["drc"]["native"]["violations"], 0)
        self.assertEqual(bank["drc"]["curated"]["rules"], {k: 16 for k in INHERENT})
        self.assertLessEqual(set(bank["drc"]["full_deck"]["rules"]), DENSITY)
        self.assertTrue(bank["drc"]["full_deck"]["rules"])
        self.assertEqual(bank["drc"]["density_rules"], sorted(DENSITY))
        self.assertEqual(
            bank["drc"]["executed_rules"]["all"]
            - bank["drc"]["executed_rules"]["all,-density"],
            len(DENSITY),
        )
        self.assertEqual(bank["lvs"]["status"], "match")
        for key, count in (("devices", 16), ("nets", 64), ("pins", 64)):
            self.assertEqual(set(bank["lvs"]["counts"][key].values()), {count}, key)
        pins = bank["pins"]
        self.assertEqual(len(pins), 66)
        for code in range(401, 417):
            for terminal, pair in PAIR.items():
                pin = pins[f"c{code}_{terminal}"]
                self.assertEqual((pin["layer"], pin["bus_pair"]), ("42/10", pair))
        for name in ("vdd", "vss"):
            self.assertEqual(pins[name]["layer"], "36/10")
            self.assertNotIn("bus_pair", pins[name])
        left, bottom, right, top = map(
            int, re.findall(r"-?\d+", bank["bounding_box_nm"])
        )
        self.assertAlmostEqual(
            bank["area_um2"], (right - left) * (top - bottom) / 1e6, places=3
        )

    def test_readme_table_lists_every_code(self):
        table = (CELL / "README.md").read_text()
        for code in range(401, 417):
            self.assertIsNotNone(
                re.search(rf"^\| {code} \|.*\| built \|$", table, re.M)
            )
        self.assertIn("No code is cut", table)

    def test_pcell_pins_name_the_pinned_pcell_sources(self):
        pins = json.loads((CELL / "pcell-pins.json").read_text())
        self.assertTrue({"fet.py", "draw_fet.py", "pcell_utilities.py"} <= set(pins))
        for digest in pins.values():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()
