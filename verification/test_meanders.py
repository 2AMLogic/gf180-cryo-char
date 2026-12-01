import hashlib
import json
from pathlib import Path
import re
import unittest

import klayout.db as db

from layout.selection import landing

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT / "design" / "meanders"
MAP = ROOT / "spec" / "structure-map.md"
LAYERS = {
    "Metal2": 36,
    "Metal3": 42,
    "Metal4": 46,
    "MetalTop": 81,
    "via1": 35,
    "via2": 38,
    "via3": 40,
    "via4": 41,
}
TERMINALS = ("F1", "S1", "F2", "S2")
PLACED = {
    465: "resmet_m2",
    466: "resmet_m3",
    467: "resmet_m4",
    471: "resmet_m2",
    472: "resmet_m3",
    473: "resmet_m4",
    478: "vdaisy_v1",
    479: "vdaisy_v2",
    480: "vdaisy_v3",
}
CUT = {468: "resmet_m5", 474: "resmet_m5", 481: "vdaisy_v4"}
DROPPED = {464, 469, 470, 475, 476, 477}
WIDTH = {
    "resmet_m2": 280,
    "resmet_m3": 280,
    "resmet_m4": 280,
    "resmet_m5": 440,
    "vdaisy_v1": 280,
    "vdaisy_v2": 280,
    "vdaisy_v3": 280,
    "vdaisy_v4": 440,
}
SPACE = {
    "resmet_m2": 280,
    "resmet_m3": 280,
    "resmet_m4": 280,
    "resmet_m5": 460,
    "vdaisy_v1": 280,
    "vdaisy_v2": 280,
    "vdaisy_v3": 280,
    "vdaisy_v4": 460,
}


def map_rows():
    rows = {}
    for line in MAP.read_text().splitlines():
        if not line.startswith("| "):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) == 7 and cells[0].isdigit() and 464 <= int(cells[0]) <= 481:
            rows[int(cells[0])] = cells
    return rows


class MeanderBank(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.structures = json.loads((FAMILY / "structures.json").read_text())
        cls.record = json.loads((FAMILY / "verification.json").read_text())
        cls.codes = cls.structures["codes"]

    def test_every_map_row_has_a_disposition(self):
        rows = map_rows()
        self.assertEqual(set(rows), set(range(464, 482)))
        self.assertEqual({int(c) for c in self.codes}, set(rows))
        for code, row in rows.items():
            entry = self.codes[str(code)]
            target = row[6]
            with self.subTest(code=code):
                self.assertEqual(entry["specimen"], row[2])
                if code in DROPPED:
                    self.assertTrue(target.startswith("Dropped"))
                    self.assertEqual(entry["status"], "dropped")
                    self.assertEqual(entry["reason"], target)
                    self.assertNotIn("pins", entry)
                    continue
                self.assertEqual(LAYERS[target.split(",", 1)[0]], entry["layer"])
                expected = PLACED.get(code) or CUT[code]
                self.assertEqual(entry["cell"], expected)
                self.assertEqual(entry["status"], "built" if code in PLACED else "cut")
                if code in CUT:
                    self.assertIn("LVS", entry["reason"])
                    self.assertNotIn("pins", entry)
                else:
                    self.assertEqual(set(entry["pins"]), set(TERMINALS))

    def test_streams_match_their_recorded_digests(self):
        recorded = self.record["sha256"]
        streams = {f"{name}.gds" for name in self.structures["cells"]}
        streams |= {
            "meander_via_bank.gds",
            "meander_via_bank.lef",
            "meander_via_bank.spice",
            "structures.json",
        }
        self.assertEqual(set(recorded), streams)
        for name, digest in recorded.items():
            with self.subTest(name=name):
                self.assertEqual(
                    hashlib.sha256((FAMILY / name).read_bytes()).hexdigest(), digest
                )
        self.assertEqual(
            self.record["pdk"]["open_pdks"], "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
        )

    def test_every_stream_passes_both_drc_decks(self):
        for name, cell in self.record["cells"].items():
            with self.subTest(cell=name):
                self.assertEqual(
                    (cell["native"]["status"], cell["native"]["violations"]),
                    ("clean", 0),
                )
                self.assertEqual(cell["native"]["checked_categories"], 763)
                self.assertEqual(cell["curated"], {"status": "clean", "rules": {}})
        bank = self.record["bank"]
        self.assertEqual(
            (bank["native"]["status"], bank["native"]["violations"]), ("clean", 0)
        )
        self.assertEqual(bank["native"]["checked_categories"], 763)
        self.assertEqual(bank["curated"], {"status": "clean", "rules": {}})

    def test_lvs_matches_the_bank_and_fails_the_faults(self):
        bank = self.record["bank"]
        self.assertEqual(bank["lvs"]["status"], "match")
        self.assertEqual(
            bank["lvs"]["counts"]["pins"],
            {"layout": 36, "reference": 36, "matched": 36},
        )
        for key in ("nets", "devices"):
            counts = bank["lvs"]["counts"][key]
            self.assertEqual(set(counts.values()), {counts["reference"]})
        for name, cell in self.record["cells"].items():
            expected = "mismatch" if name in CUT.values() else "match"
            with self.subTest(cell=name):
                self.assertEqual(cell["lvs"]["status"], expected)
                if expected == "match":
                    self.assertEqual(cell["lvs"]["counts"]["pins"]["matched"], 4)
        for fault in bank["faults"].values():
            self.assertEqual(fault["status"], "mismatch")
        self.assertEqual(self.record["deck_control"]["status"], "mismatch")
        self.assertEqual(
            self.record["cells"]["resmet_m5"]["curated_lvs"]["status"], "match"
        )
        self.assertEqual(
            self.record["cells"]["vdaisy_v4"]["curated_lvs"]["status"], "error"
        )
        self.assertEqual(bank["curated_lvs"]["status"], "error")

    def test_geometry_keeps_the_drawn_minima_and_the_window(self):
        for name, cell in self.structures["cells"].items():
            with self.subTest(cell=name):
                self.assertEqual(cell["width_nm"], WIDTH[name])
                self.assertEqual(cell["space_nm"], SPACE[name])
                self.assertEqual(cell["run_nm"], 40000)
                self.assertLessEqual(cell["window_extent_nm"], 40000)
                self.assertGreaterEqual(cell["window_extent_nm"], 39000)
                self.assertEqual(cell["turns"], cell["runs"] - 1)
                self.assertEqual(
                    cell["turn_vias"],
                    cell["runs"] - 1 if cell["kind"] == "chain" else 0,
                )
                if cell["kind"] == "meander":
                    self.assertEqual(cell["pitch_nm"], WIDTH[name] + cell["space_nm"])
                    self.assertEqual(
                        cell["length_nm"],
                        40000 * cell["runs"] + (cell["runs"] - 1) * cell["space_nm"],
                    )
                else:
                    self.assertEqual(cell["length_nm"], 40000 * cell["runs"])
                self.assertEqual(
                    cell["resistors"],
                    3 if cell["kind"] == "meander" else cell["runs"] + 2,
                )

    def test_every_built_code_has_four_kelvin_pins_inside_the_bank(self):
        outline = self.structures["bank"]["outline_nm"]
        boxes = []
        for code in PLACED:
            pins = self.codes[str(code)]["pins"]
            for terminal in TERMINALS:
                box = pins[terminal]
                with self.subTest(code=code, terminal=terminal):
                    self.assertEqual((box[2] - box[0], box[3] - box[1]), (1000, 1000))
                    self.assertTrue(outline[0] <= box[0] < box[2] <= outline[2])
                    self.assertTrue(outline[1] <= box[1] < box[3] <= outline[3])
                boxes.append(tuple(box))
            self.assertEqual(
                [(pins[t][1], pins[t][3]) for t in ("F2", "S2")], [(1000, 2000)] * 2
            )
            self.assertEqual(
                [(pins[t][1], pins[t][3]) for t in ("F1", "S1")], [(47000, 48000)] * 2
            )
            slot = self.codes[str(code)]["slot"] * 56000
            # The sense contact sits between its force pin and the body window.
            self.assertTrue(
                pins["F2"][0] < pins["S2"][0] and pins["S2"][2] < slot + 7000
            )
            if pins["F1"][0] > pins["S1"][0]:
                self.assertTrue(slot + 47000 < pins["S1"][0] < pins["F1"][0])
            else:
                self.assertTrue(
                    pins["F1"][0] < pins["S1"][0] and pins["S1"][2] < slot + 7000
                )
        self.assertEqual(len(boxes), 36)
        self.assertEqual(len(set(boxes)), 36)

    def test_lef_and_spice_name_every_pin_by_code(self):
        lef = (FAMILY / "meander_via_bank.lef").read_text()
        self.assertIn("ORIGIN 0 0 ;", lef)
        w, h = (v / 1000 for v in (self.structures["bank"]["outline_nm"][2:]))
        self.assertIn(f"SIZE {w:.3f} BY {h:.3f} ;", lef)
        names = [f"{t}_{code}" for code in PLACED for t in TERMINALS]
        self.assertEqual(sorted(re.findall(r"^  PIN (\S+)", lef, re.M)), sorted(names))
        for code in PLACED:
            for terminal in TERMINALS:
                x1, y1, x2, y2 = (
                    v / 1000 for v in self.codes[str(code)]["pins"][terminal]
                )
                self.assertIn(f"RECT {x1:.3f} {y1:.3f} {x2:.3f} {y2:.3f} ;", lef)
        spice = (FAMILY / "meander_via_bank.spice").read_text()
        header = re.search(r"^\.subckt meander_via_bank ([^\n]*)", spice, re.M).group(1)
        self.assertEqual(header.split(), names)
        calls = re.findall(r"^X(\d+) (\S+) (\S+) (\S+) (\S+) (\S+)$", spice, re.M)
        self.assertEqual({int(c[0]) for c in calls}, set(PLACED))
        for code, *nets_and_cell in calls:
            self.assertEqual(
                nets_and_cell, [f"{t}_{code}" for t in TERMINALS] + [PLACED[int(code)]]
            )
        for cell, info in self.structures["cells"].items():
            body = re.search(
                rf"^\.subckt {cell}\b.*?^\.ends", spice, re.M | re.S
            ).group()
            self.assertIn(f".subckt {cell} F1 S1 F2 S2", body)
            self.assertRegex(body, r"(?m)^Rlead1 F1 S1 rm2 l=2u w=0.28u$")
            self.assertRegex(body, r"(?m)^Rlead2 S2 F2 rm2 l=2u w=0.28u$")
            resistors = re.findall(r"^(R\S+) (\S+) (\S+) (\S+) ", body, re.M)
            self.assertEqual(len(resistors), info["resistors"])
            models = {r[3] for r in resistors}
            self.assertEqual(models, set(info["models"]))
            if info["kind"] == "meander":
                self.assertEqual([r[1:3] for r in resistors[1:2]], [("S1", "S2")])
            else:
                runs = info["runs"]
                self.assertEqual(resistors[1][1:3], ("S1", f"v{runs - 2}"))
                self.assertIn(resistors[1][3], models)
                self.assertEqual(resistors[-2][1:3], ("v0", "S2"))

    def test_bank_pins_agree_with_the_bus_interface_contract(self):
        contract = json.loads((ROOT / "layout" / "selection" / "bus-interface.json").read_text())["codes"]
        placed = set(self.structures["bank"]["placed_codes"])
        cut = {int(c) for c, v in self.codes.items() if v["status"] == "cut"}
        self.assertEqual(cut, {468, 474, 481})
        family = {int(c): v for c, v in contract.items() if 464 <= int(c) <= 481}
        self.assertEqual({c for c, v in family.items() if v["status"] == "built"}, placed,
                         "the contract's built codes of rows 464-481 are the bank's placed codes")
        self.assertEqual({c for c, v in family.items() if v["status"] == "cut"}, cut)
        self.assertEqual({c for c, v in family.items() if v["status"] == "dropped"}, DROPPED)
        for code in placed:
            expected = [f"{bus}_{code:03d}" for bus in TERMINALS]
            self.assertEqual(family[code]["pins"], {str(code): expected})
        for code in cut:
            self.assertEqual(family[code].get("pins", {}), {})
        promised = [family[code]["pins"][str(code)][i] for code in placed for i in range(4)]
        lef_pins = re.findall(r"^  PIN (\S+)", (FAMILY / "meander_via_bank.lef").read_text(), re.M)
        self.assertEqual(sorted(promised), sorted(lef_pins), "the contract promises exactly the bank's pins")
        self.assertEqual(len(promised), 36)

    def test_cut_reasons_are_per_cell(self):
        self.assertNotIn("cannot read rm4 cards, which vdaisy_v4", self.codes["468"]["reason"])
        self.assertEqual(self.codes["474"]["reason"], self.codes["468"]["reason"])
        self.assertIn("bank", self.codes["468"]["reason"])
        self.assertIn("vdaisy_v4 needs", self.codes["481"]["reason"])
        self.assertIsNone(self.codes["481"].get("slot"))
        self.assertEqual(self.structures["bank"]["reserved_codes"], [468, 474])

    def test_dummy_fill_leaves_every_pins_landing_window(self):
        """Issue #113's own measurement on meander_via_bank and the eight standalone
        cell streams: the LEF / declared pin rectangles against every dummy-metal
        layer, then the 2.5 um-grown window the track contract reserves."""
        tracks = landing.tracks()
        pins = landing.lef_pins(FAMILY / "meander_via_bank.lef")
        declared = {
            f"{t}_{code}": db.Box(*self.codes[str(code)]["pins"][t])
            for code in PLACED
            for t in TERMINALS
        }
        self.assertEqual(pins, declared)
        self.assertEqual(len(pins), 36)
        layout = db.Layout()
        layout.read(str(FAMILY / "meander_via_bank.gds"))
        dummy = landing.dummy_regions(layout, layout.top_cell())
        self.assertEqual(sorted(dummy), ["34/4", "42/4", "46/4", "81/4"])
        hits, _ = landing.covered(pins.values(), dummy)
        self.assertEqual(hits, 0)
        window = landing.window(
            pins.values(), db.Box(*self.structures["bank"]["outline_nm"]), tracks
        )
        for label, region in dummy.items():
            self.assertEqual((window & region).area(), 0, label)

        evidence = self.record["bank"]["landing"]
        self.assertEqual(evidence["layers"], [[34, 4], [42, 4], [46, 4], [81, 4]])
        self.assertEqual(evidence["clearance_nm"], landing.clearance(tracks))
        self.assertEqual(evidence["pins"], 36)
        self.assertEqual(evidence["untrimmed"]["pins_with_dummy"], 27)
        self.assertEqual(evidence["trimmed"]["pins_with_dummy"], 0)
        for label in dummy:
            self.assertEqual(evidence["trimmed"]["window_under_dummy_um2"][label], 0)
            self.assertGreater(evidence["untrimmed"]["window_under_dummy_um2"][label], 0)
            self.assertAlmostEqual(
                evidence["untrimmed"]["dummy_um2"][label]
                - evidence["trimmed"]["dummy_um2"][label],
                evidence["removed_um2"][label],
                places=3,
                msg=label,
            )
            self.assertGreaterEqual(
                evidence["removed_um2"][label]
                - evidence["untrimmed"]["window_under_dummy_um2"][label],
                0,
                label,
            )
        for label, pct in evidence["trimmed"]["density_percent"].items():
            self.assertGreaterEqual(pct, 30.0, label)
            self.assertLessEqual(
                pct, evidence["untrimmed"]["density_percent"][label], label
            )
        self.assertEqual(
            evidence["trimmed"]["density_percent"]["Metal2"],
            evidence["untrimmed"]["density_percent"]["Metal2"],
        )
        pre_trim = self.structures["bank"]["fill"]["density_percent"]
        for label, struct_key in (
            ("Metal1", "Metal1"),
            ("Metal2", "Metal2"),
            ("Metal3", "Metal3"),
            ("Metal4", "Metal4"),
            ("Metal5", "MetalTop"),
        ):
            self.assertAlmostEqual(
                pre_trim[struct_key],
                evidence["untrimmed"]["density_percent"][label],
                places=2,
                msg=label,
            )

        cell_extent = db.Box(*self.structures["cell_extent_nm"])
        for name, cell in self.record["cells"].items():
            with self.subTest(cell=name):
                cell_layout = db.Layout()
                cell_layout.read(str(FAMILY / f"{name}.gds"))
                cell_dummy = landing.dummy_regions(cell_layout, cell_layout.top_cell())
                cell_boxes = [
                    db.Box(*self.structures["cells"][name]["pins"][t]["box_nm"])
                    for t in TERMINALS
                ]
                cell_hits, _ = landing.covered(cell_boxes, cell_dummy)
                self.assertEqual(cell_hits, 0)
                cell_window = landing.window(cell_boxes, cell_extent, tracks)
                for label, region in cell_dummy.items():
                    self.assertEqual((cell_window & region).area(), 0, label)
                self.assertEqual(cell["landing"]["pins_with_dummy"], 0)
                self.assertGreaterEqual(
                    min(cell["landing"]["density_percent"].values()), 30.0
                )
                self.assertTrue(
                    all(
                        v == 0
                        for v in cell["landing"]["window_under_dummy_um2"].values()
                    )
                )
