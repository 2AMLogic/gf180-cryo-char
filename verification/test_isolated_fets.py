import hashlib
import json
from pathlib import Path
import re
import unittest

import klayout.db as db

from layout.selection import landing

ROOT = Path(__file__).resolve().parents[1]
CELL = ROOT / "design/isolated-fets"
INHERENT = {
    "nplus.enclosing.comp.1": 1,
    "nplus.space.pcomp.1": 1,
    "pplus.enclosing.comp.1": 1,
    "pplus.space.ncomp.1": 1,
}
PAIR = {"d": 1, "g": 2, "s": 3, "b": 4}
DENSITY_BOUNDS = {
    "COMP": (25.0, 70.0),
    "Poly2": (14.0, 100.0),
    "Metal1": (30.0, 100.0),
    "Metal2": (30.0, 100.0),
    "Metal3": (30.0, 100.0),
    "Metal4": (30.0, 100.0),
    "Metal5": (30.0, 100.0),
}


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
        self.assertEqual(len(sha), 19)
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
        self.assertNotIn("vdd", spice[0])
        self.assertNotRegex("\n".join(spice), r"_x\b")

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
                self.assertEqual(drc["native"]["status"], "clean")
                self.assertEqual(drc["native"]["violations"], 0)
                self.assertEqual(drc["native"]["decks"], "all")
                self.assertEqual(drc["native"]["checked_categories"], 763)
                self.assertEqual(drc["curated"]["rules"], INHERENT)
                self.assertEqual(set(drc["density"]), set(DENSITY_BOUNDS))
                for layer, (lo, hi) in DENSITY_BOUNDS.items():
                    self.assertGreaterEqual(drc["density"][layer], lo, layer)
                    self.assertLessEqual(drc["density"][layer], hi, layer)
        for model, rules in self.record["controls"].items():
            self.assertEqual(rules, INHERENT, model)
        self.assertEqual(len(self.record["controls"]), 4)

    def test_bank_record(self):
        bank = self.record["bank"]
        self.assertEqual(bank["drc"]["native"]["status"], "clean")
        self.assertEqual(bank["drc"]["native"]["violations"], 0)
        self.assertEqual(bank["drc"]["native"]["decks"], "all")
        self.assertEqual(bank["drc"]["native"]["checked_categories"], 763)
        self.assertEqual(bank["drc"]["curated"]["rules"], {k: 16 for k in INHERENT})
        fill = json.loads((CELL / "isofet_bank.fill.json").read_text())
        self.assertTrue(fill["all_pass"])
        self.assertEqual(
            bank["drc"]["density"],
            {r["name"]: round(r["total_pct"], 2) for r in fill["layers"]},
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

    def test_dummy_fill_leaves_the_supply_pads_landing_window(self):
        """Issue #171's own measurement on isofet_bank: the two declared Metal2 supply
        pads against every dummy-metal layer, then the 2.5 um-grown window the track
        contract reserves, with the untrimmed build as the control. The shared per-pad
        `over_pins` view of the committed stream is the record's trimmed half (#181)."""
        tracks = landing.tracks()
        evidence = self.record["bank"]["landing"]
        pads = {name: db.Box(*at) for name, at in self.record["bank"]["pads_nm"].items()}
        self.assertEqual(sorted(pads), ["vdd", "vss"])
        layout = db.Layout()
        layout.read(str(CELL / "isofet_bank.gds"))
        top = layout.top_cell()
        drawn = db.Region(top.shapes(layout.layer(36, 0)))
        for name, box in pads.items():
            pin = self.record["bank"]["pins"][name]
            self.assertEqual((box.center().x, box.center().y), (pin["x_nm"], pin["y_nm"]))
            self.assertEqual((db.Region(box) - drawn).area(), 0, name)
        dummy = landing.dummy_regions(layout, top)
        self.assertEqual(sorted(dummy), ["34/4", "42/4", "46/4", "81/4"])
        hits, _ = landing.covered(pads.values(), dummy)
        self.assertEqual(hits, 0)
        window = landing.window(list(pads.values()), top.bbox(), tracks)
        for label, region in dummy.items():
            self.assertEqual((window & region).area(), 0, label)
        for box in pads.values():
            self.assertEqual((db.Region(box) - window).area(), 0)
        self.assertEqual(
            landing.over_pins(CELL / "isofet_bank.gds", pads, window), evidence["trimmed"]
        )

        self.assertEqual(evidence["layers"], [[34, 4], [42, 4], [46, 4], [81, 4]])
        self.assertEqual(evidence["clearance_nm"], landing.clearance(tracks))
        self.assertEqual(evidence["pins"], 2)
        self.assertEqual(evidence["untrimmed"]["pins_with_dummy"], 2)
        self.assertEqual(evidence["trimmed"]["pins_with_dummy"], 0)
        for label in dummy:
            self.assertEqual(evidence["trimmed"]["window_under_dummy_um2"][label], 0)
            self.assertGreater(evidence["untrimmed"]["window_under_dummy_um2"][label], 0)
            for name in pads:
                self.assertEqual(evidence["untrimmed"]["pin_coverage_pct"][label][name], 100.0)
                self.assertEqual(evidence["trimmed"]["pin_coverage_pct"][label][name], 0.0)
            self.assertAlmostEqual(
                evidence["untrimmed"]["dummy_um2"][label]
                - evidence["trimmed"]["dummy_um2"][label],
                evidence["removed_um2"][label],
                places=3,
            )
            self.assertAlmostEqual(evidence["removed_um2"][label], evidence["window_um2"], places=3)
        for layer in ("Metal1", "Metal3", "Metal4", "Metal5"):
            self.assertGreaterEqual(evidence["trimmed"]["density_percent"][layer], 30.0, layer)
        self.assertEqual(
            evidence["untrimmed"]["density_percent"]["Metal2"],
            evidence["trimmed"]["density_percent"]["Metal2"],
        )

    def test_readmes_record_the_landing_window(self):
        readme = (CELL / "README.md").read_text()
        self.assertIn("(../../layout/selection/README.md#pin-landing-window)", readme)
        section = (ROOT / "layout/selection/README.md").read_text().split(
            "## Pin landing window"
        )[1]
        self.assertIn("isofet_bank", section)
        self.assertNotIn("await", section)

    def test_pcell_pins_name_the_pinned_pcell_sources(self):
        pins = json.loads((CELL / "pcell-pins.json").read_text())
        self.assertTrue({"fet.py", "draw_fet.py", "pcell_utilities.py"} <= set(pins))
        for digest in pins.values():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()
