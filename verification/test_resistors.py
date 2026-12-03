import hashlib
import json
from pathlib import Path
import re
import unittest

import klayout.db as db

from layout.selection import landing

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "design/resistors"
MAP = ROOT / "spec/structure-map.md"
CODES = range(456, 464)
RES_MK, SAB, POLY2, CONTACT, METAL1, VIA1, RESISTOR = (110, 5), (49, 0), (30, 0), (33, 0), (34, 0), (35, 0), (62, 0)
ROLES = ("F1", "S1", "F2", "S2")
ISLAND_NM, ISLAND_PITCH_NM, ISLAND_GAP_NM = 400, 690, 290
CONTACT_CLEARANCE_NM = {"ppolyf_u": 350, "ppolyf_u_1k": 250}
SAB_RULE_MIN_NM = 220


def map_rows():
    rows = {}
    for line in MAP.read_text().splitlines():
        if not re.match(r"^\| (45[6-9]|46[0-3]) \|", line):
            continue
        code, _, module, _, _, terminals, target = (s.strip() for s in line.strip("|").split("|"))
        device, geometry = target.split(", ", 1)
        width, length = map(float, re.match(r"([\d.]+) × ([\d.]+)", geometry).groups())
        rows[int(code)] = (device, width, length, module, terminals)
    return rows


def region(layout, cell, layer):
    return db.Region(cell.shapes(layout.layer(*layer)))


class PrecisionResistorBank(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((BANK / "verification.json").read_text())
        cls.rows = map_rows()
        cls.layout = db.Layout()
        cls.layout.read(str(BANK / "pres_bank.gds"))
        cls.socket = json.loads((BANK / "pres_bank.socket.json").read_text())
        cls.pins = {name: (x, y) for name, x, y in cls.record["pins_nm"]}

    def test_evidence_names_the_shipped_views(self):
        record = self.record
        for name, key in (
            ("pres_bank.gds", "gds_sha256"),
            ("pres_bank.spice", "reference_sha256"),
            ("pres_bank.socket.json", "socket_sha256"),
            ("pres_bank.lef", "lef_sha256"),
            ("pres_bank.fill.json", "fill_sha256"),
        ):
            self.assertEqual(hashlib.sha256((BANK / name).read_bytes()).hexdigest(), record[key], name)
        self.assertEqual(self.layout.dbu, 0.001)
        box = self.layout.top_cell().bbox()
        self.assertEqual(record["outline_nm"], [box.left, box.bottom, box.right, box.top])
        self.assertEqual(record["outline_nm"][:2], [0, 0])
        self.assertAlmostEqual(record["area_um2"], box.width() * box.height() / 1e6)
        self.assertEqual(record["replicas"], [0, 1])
        self.assertEqual(self.socket["outline"], dict(zip(("x0", "y0", "x1", "y1"), (v / 1000 for v in record["outline_nm"]), strict=True)))

    def test_every_cell_draws_its_map_row_with_kelvin_heads(self):
        self.assertEqual(set(self.rows), set(CODES))
        self.assertEqual(set(self.record["cells"]), {str(c) for c in CODES})
        top = self.layout.top_cell()
        for code, (device, width, length, _module, _terminals) in self.rows.items():
            with self.subTest(code=code):
                cell = self.layout.cell(f"pres_{code}")
                evidence = self.record["cells"][str(code)]
                self.assertEqual((evidence["device"], evidence["w_um"], evidence["l_um"]), (device, width, length))
                body = region(self.layout, cell, RES_MK).bbox()
                self.assertEqual((body.width(), body.height()), (round(width * 1000), round(length * 1000)))
                block = region(self.layout, cell, SAB)
                self.assertTrue((db.Region(body) - block).is_empty())
                self.assertGreaterEqual(block.bbox().width() * block.bbox().height(), 2_000_000)
                self.assertEqual(region(self.layout, cell, RESISTOR).count() > 0, device == "ppolyf_u_1k")
                poly = region(self.layout, cell, POLY2)
                self.assertTrue((db.Region(body) - poly).is_empty())
                self.assertEqual(len([i for i in top.each_inst() if i.cell.name == cell.name]), 2)
                islands = [s.bbox() for s in cell.shapes(self.layout.layer(*METAL1)).each()]
                self.assertEqual(len(islands), 4)
                self.assertEqual(len([s for s in cell.shapes(self.layout.layer(*VIA1)).each()]), 4)
                contacts = region(self.layout, cell, CONTACT)
                clearance = CONTACT_CLEARANCE_NM[device]
                self.assertTrue((contacts.sized(clearance) & block).is_empty())
                self.assertFalse((contacts.sized(clearance + 1) & block).is_empty())
                self.assertTrue((contacts.sized(SAB_RULE_MIN_NM) & block).is_empty())
                for sign in (1, -1):
                    pair = sorted((b for b in islands if (b.center().y - body.center().y) * sign > 0), key=lambda b: abs(b.center().y - body.center().y))
                    self.assertEqual(len(pair), 2)
                    # Sense island inside force island, each over the salicided head with its own contacts.
                    lower, upper = sorted(pair, key=lambda b: b.bottom)
                    self.assertEqual((upper.bottom - lower.top, upper.center().y - lower.center().y), (ISLAND_GAP_NM, ISLAND_PITCH_NM))
                    self.assertEqual([b.height() for b in pair], [ISLAND_NM] * 2)
                    self.assertTrue(all((db.Region(b) - poly).is_empty() for b in pair))
                    for island in pair:
                        self.assertGreater(contacts.interacting(db.Region(island)).count(), 0)
                        self.assertTrue((db.Region(island) & block).is_empty())
                self.assertEqual((evidence["native"]["status"], evidence["native"]["violations"]), ("clean", 0))
                self.assertEqual(evidence["native"]["checked_categories"], 763)
                self.assertEqual(evidence["curated"]["status"], "clean")

    def test_bank_passes_drc_lvs_and_the_kelvin_probe(self):
        bank = self.record["bank"]
        self.assertEqual((bank["native"]["status"], bank["native"]["violations"]), ("clean", 0))
        self.assertEqual(bank["native"]["checked_categories"], 763)
        self.assertEqual(bank["curated"]["status"], "clean")
        for kind, count in (("nets", 33), ("devices", 16), ("pins", 33)):
            self.assertEqual(set(bank["lvs"][kind].values()), {count})
        self.assertEqual(bank["sab_cut_lvs"]["devices"], {"layout": 14, "reference": 16, "matched": 14})
        self.assertEqual(bank["kelvin"], {"metal_components": 65, "head_pairs": 32})
        strap = bank["kelvin_controls"]["force_sense_strap"]
        # The deck joins F1 and S1 on one head: the strap passes LVS and only the probe sees it.
        self.assertEqual((strap["metal_components"], strap["head_components"], strap["lvs"]), (64, 33, "match"))
        bridge = bank["kelvin_controls"]["cross_end_bridge"]
        self.assertEqual((bridge["metal_components"], bridge["head_components"], bridge["lvs"]), (64, 32, "mismatch"))
        self.assertEqual(bridge["merged_metal_nets"], [["d456_0_F2", "d456_0_S1"]])
        self.assertEqual(bank["abstract_pins"], 65)

    def test_dummy_fill_leaves_every_pins_landing_window(self):
        """Issue #113's own measurement, replayed on the committed stream: the LEF pin
        rectangles against every dummy-metal layer, then the window the track contract grows."""
        bank, evidence = self.record["bank"], self.record["bank"]["landing"]
        tracks = landing.tracks()
        self.assertEqual(evidence["layers"], [[34, 4], [42, 4], [46, 4], [81, 4]])
        self.assertEqual(evidence["clearance_nm"], landing.clearance(tracks))
        self.assertEqual((tracks["width_um"], tracks["pitch_um"]), (1.0, 5.0))
        pins = landing.lef_pins(BANK / "pres_bank.lef")
        self.assertEqual(set(pins), set(self.pins))
        dummy = landing.dummy_regions(self.layout, self.layout.top_cell())
        self.assertEqual(sorted(dummy), ["34/4", "42/4", "46/4", "81/4"])
        hits, _ = landing.covered(pins.values(), dummy)
        self.assertEqual((hits, evidence["trimmed"]["pins_with_dummy"]), (0, 0))
        window = landing.window(pins.values(), db.Box(*self.record["outline_nm"]), tracks)
        for label, region in dummy.items():
            self.assertEqual((window & region).area(), 0, label)
            self.assertEqual(evidence["trimmed"]["window_under_dummy_um2"][label], 0)
            self.assertGreater(evidence["untrimmed"]["window_under_dummy_um2"][label], 0)
            self.assertAlmostEqual(evidence["untrimmed"]["dummy_um2"][label] - evidence["trimmed"]["dummy_um2"][label],
                                   evidence["removed_um2"][label], places=3, msg=label)
            fragments = evidence["removed_um2"][label] - evidence["untrimmed"]["window_under_dummy_um2"][label]
            self.assertGreaterEqual(fragments, 0, label)
            self.assertLess(fragments, 0.01 * evidence["removed_um2"][label], label)
        self.assertEqual(evidence["pins"], len(self.record["pins_nm"]))
        self.assertEqual(evidence["untrimmed"]["pins_with_dummy"], evidence["pins"])
        self.assertEqual(evidence["untrimmed"]["pin_coverage_pct"]["42/4"], [62.34, 100.0])
        for label, pct in evidence["trimmed"]["density_percent"].items():
            self.assertGreaterEqual(pct, 30, label)
            self.assertLessEqual(pct, evidence["untrimmed"]["density_percent"][label], label)
        self.assertEqual(evidence["trimmed"]["density_percent"]["Metal2"], evidence["untrimmed"]["density_percent"]["Metal2"])
        self.assertLess(evidence["trimmed"]["density_percent"]["Metal1"], evidence["untrimmed"]["density_percent"]["Metal1"])
        report = json.loads((BANK / "pres_bank.fill.json").read_text())
        self.assertTrue(report["all_pass"])
        for row in report["layers"]:
            if row["name"] in evidence["untrimmed"]["density_percent"]:
                self.assertAlmostEqual(row["total_pct"], evidence["untrimmed"]["density_percent"][row["name"]], places=2)
        for code, cell in self.record["cells"].items():
            self.assertEqual(cell["landing"]["pins_with_dummy"], 0, code)
            self.assertGreaterEqual(min(cell["landing"]["density_percent"].values()), 30, code)
            self.assertTrue(all(low == high == 0 for low, high in cell["landing"]["pin_coverage_pct"].values()), code)

    def test_the_macro_is_placeable_with_named_terminals(self):
        expected = {f"d{code}_{replica}_{role}" for code in CODES for replica in (0, 1) for role in ROLES}
        self.assertEqual(set(self.pins), expected | {"vss"})
        self.assertEqual(sorted(name for name, _, _ in self.record["pins_nm"]).count("vss"), 2)
        height = self.record["outline_nm"][3]
        for name, (x, y) in self.pins.items():
            self.assertEqual(x % 5, 0, name)
            self.assertIn(y, (height // 2,) if name == "vss" else (300, height - 300), name)
        labels = {s.text.string for s in self.layout.top_cell().shapes(self.layout.layer(36, 10)).each()}
        self.assertEqual(labels, expected | {"vss"})
        self.assertEqual(self.socket["schema"], "klt.socket/1")
        declared = {p["name"]: (p["layer"], p["x"], p["y"]) for p in self.socket["pins"]}
        self.assertEqual(set(declared), expected | {"vss"})
        for name, (x, y) in self.pins.items():
            if name != "vss":
                self.assertEqual(declared[name], ([36, 10], x / 1000, y / 1000), name)
        # Only the west vss pad is declared; the east pad carries the same label in the stream.
        self.assertEqual(declared["vss"], ([36, 10], 0.3, height / 2000))
        self.assertEqual([p["x"] for p in self.socket["pins"] if p["name"] == "vss"], [0.3])
        lef = (BANK / "pres_bank.lef").read_text()
        self.assertEqual(len(re.findall(r"^  PIN ", lef, re.M)), len(expected) + 1)
        self.assertIn(f'SIZE {self.record["outline_nm"][2] / 1000:.4f} BY {height / 1000:.4f} ;', lef)
        self.assertIn("USE GROUND ;", lef)



class ReferenceAndReadme(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = map_rows()
        cls.record = json.loads((BANK / "verification.json").read_text())

    def test_reference_netlist_is_generated_from_the_map_rows(self):
        text = (BANK / "pres_bank.spice").read_text()
        devices = re.findall(r"^X(\d+)_(\d) (\S+) (\S+) vss (\S+) r_length=([\d.]+)u r_width=([\d.]+)u$", text, re.M)
        self.assertEqual(len(devices), 16)
        for code, replica, f1, f2, device, length, width in devices:
            with self.subTest(code=code, replica=replica):
                self.assertEqual((device, float(width), float(length)), self.rows[int(code)][:3])
                self.assertEqual((f1, f2), (f"d{code}_{replica}_F1", f"d{code}_{replica}_F2"))
        self.assertIn("ADDR[9]", text)

    def test_readme_table_builds_every_code_with_two_replicas(self):
        table = [line for line in (BANK / "README.md").read_text().splitlines() if re.match(r"^\| 4[56]\d \|", line)]
        self.assertEqual([line.split("|")[1].strip() for line in table], [str(c) for c in CODES])
        for line, (code, (device, width, length, module, _)) in zip(table, self.rows.items(), strict=True):
            cells = [c.strip() for c in line.split("|")[1:-1]]
            nominal = {"ppolyf_u": 350, "ppolyf_u_1k": 1000}[device] * length / width
            self.assertEqual(cells[:6], [str(code), module, f"{width:g} × {length:g}", device, "Built", "2"])
            self.assertEqual(cells[6], f"{nominal:,.1f}")

    def test_readme_states_the_drawn_kelvin_head_geometry(self):
        paragraph = next(line for line in (BANK / "README.md").read_text().splitlines() if line.startswith("The four-terminal Kelvin head"))
        for stated in (
            f"{ISLAND_NM / 1000:g} µm Metal1 islands",
            f"{ISLAND_PITCH_NM / 1000:.2f} µm pitch",
            f"{ISLAND_GAP_NM / 1000:.2f} µm apart",
            f"{CONTACT_CLEARANCE_NM['ppolyf_u'] / 1000:.2f} µm from the SAB edge",
            f"{CONTACT_CLEARANCE_NM['ppolyf_u_1k'] / 1000:.2f} µm",
            f"{SAB_RULE_MIN_NM / 1000:.2f} µm minimum",
            "`PRES.7`",
            "`HRES.8`",
        ):
            self.assertIn(stated, paragraph)


if __name__ == "__main__":
    unittest.main()
