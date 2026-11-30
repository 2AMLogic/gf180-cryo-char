import hashlib
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
DIODES = ROOT / "design/diodes"
MAP = ROOT / "spec/structure-map.md"
BUILT = {
    445: "diode_nd2ps_06v0",
    446: "diode_pd2nw_06v0",
    450: "diode_nd2ps_06v0",
    451: "diode_pd2nw_06v0",
}
DROPPED = "Dropped — no matching threshold-implant option for this structure in GF180D."
CELL_OUTLINE = [0, 0, 235480, 99120]
BANK_OUTLINE = [0, 0, 240480, 426480]
PLACEMENTS = {"445": [0, 0], "446": [0, 109120], "450": [0, 218240], "451": [0, 327360]}
TERMINALS = ["VSS", "C445", "A446", "C446", "C450", "A451", "C451"]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def map_rows():
    rows = {}
    for line in MAP.read_text().splitlines():
        match = re.match(r"^\| (4[45]\d) \| AreaDiodes!([^|]+)\|", line)
        if match:
            rows[int(match.group(1))] = [
                cell.strip() for cell in line.strip("|").split("|")
            ]
    return rows


def terminal_of(pin):
    if "_" not in pin:
        return pin
    code = int(pin.split("_")[1])
    anode = "VSS" if BUILT[code] == "diode_nd2ps_06v0" else f"A{code}"
    return anode if pin.startswith("F1") else f"C{code}"


class AreaDiodes(unittest.TestCase):
    def setUp(self):
        self.record = json.loads((DIODES / "verification.json").read_text())
        self.rows = map_rows()

    def test_per_code_table_matches_the_map(self):
        codes = self.record["codes"]
        self.assertEqual(sorted(map(int, codes)), list(range(445, 452)))
        self.assertEqual({int(c) for c, s in codes.items() if s == "built"}, set(BUILT))
        self.assertEqual(
            {int(c) for c, s in codes.items() if s == DROPPED}, {447, 448, 449}
        )
        readme = (DIODES / "README.md").read_text()
        for code, row in self.rows.items():
            with self.subTest(code=code):
                self.assertEqual(row[1], f"AreaDiodes!B{3 + 10 * (code - 445)}")
                if code in BUILT:
                    self.assertIn(BUILT[code], row[6])
                    self.assertIn("five parallel 40 × 40 junctions", row[6])
                    self.assertEqual(row[5], "1=C1 2=A1")
                    self.assertRegex(
                        readme,
                        rf"(?m)^\| {code} \| AreaDiodes!B\d+ \| AreaDiode\d \| [^|]+ \| {BUILT[code]},"
                        r" five parallel 40 × 40 junctions \| Built \|$",
                    )
                else:
                    self.assertTrue(row[6].startswith("Dropped"))
                    self.assertRegex(
                        readme,
                        rf"(?m)^\| {code} \| AreaDiodes!B\d+ \| AreaDiode\d \| [^|]+ \| — \| Dropped: [^|]+ \|$",
                    )
        self.assertNotRegex(readme, r"\|\s*Cut\s*\|")

    def test_specimen_evidence_names_the_shipped_views(self):
        cells = self.record["cells"]
        self.assertEqual(sorted(cells), sorted(map(str, BUILT)))
        for code, model in BUILT.items():
            evidence = cells[str(code)]
            with self.subTest(code=code):
                for extension, key in (
                    ("gds", "gds_sha256"),
                    ("spice", "reference_sha256"),
                    ("fill.json", "fill_sha256"),
                ):
                    self.assertEqual(
                        sha(DIODES / f"area_diode_{code}.{extension}"), evidence[key]
                    )
                self.assertEqual(evidence["outline_nm"], CELL_OUTLINE)
                self.assertEqual(evidence["area_um2"], 23340.7776)
                junction = evidence["junction"]
                self.assertEqual(
                    (
                        junction["class"],
                        junction["count"],
                        junction["area_um2"],
                        junction["perimeter_um"],
                    ),
                    (model, 5, 1600.0, 160.0),
                )
                self.assertEqual(
                    (junction["total_area_um2"], junction["total_perimeter_um"]),
                    (8000.0, 800.0),
                )
                pins = sorted(evidence["pins"])
                self.assertEqual(
                    pins,
                    sorted(
                        ["VSS", f"C{code}"]
                        if model == "diode_nd2ps_06v0"
                        else [f"A{code}", f"C{code}", "VSS"]
                    ),
                )
                for name, pin in evidence["pins"].items():
                    self.assertEqual(
                        (pin["layer"], pin["x_nm"]),
                        (36, 500) if name == "VSS" else (36, 234980),
                    )
                    self.assertTrue(0 <= pin["y_nm"] <= CELL_OUTLINE[3])
                for key, size in (
                    ("nets", len(pins)),
                    ("devices", 5),
                    ("pins", len(pins)),
                ):
                    self.assertEqual(set(evidence["lvs"][key].values()), {size})
                self.assertEqual(
                    (evidence["native"]["status"], evidence["native"]["violations"]),
                    ("clean", 0),
                )
                self.assertEqual(evidence["native"]["checked_categories"], 763)
                self.assertEqual(evidence["curated"]["rules"], {})
                self.assertGreaterEqual(evidence["density"]["Poly2"], 14)
                self.assertLessEqual(evidence["density"]["COMP"], 70)
                self.assertTrue(
                    all(
                        v >= 30
                        for k, v in evidence["density"].items()
                        if k.startswith("Metal")
                    )
                )
                self.assertGreaterEqual(evidence["density"]["COMP"], 25)
                fill = json.loads((DIODES / f"area_diode_{code}.fill.json").read_text())
                self.assertTrue(fill["all_pass"])
                self.assertTrue(all(row["pass"] for row in fill["layers"]))
                reference = (DIODES / f"area_diode_{code}.spice").read_text()
                self.assertIn(f".subckt area_diode_{code} ", reference)
                self.assertEqual(reference.count(f"{model} A=1600P P=160U"), 5)
        # The duplicate-geometry pairs stay separate cells with their own labels.
        self.assertNotEqual(
            sha(DIODES / "area_diode_445.gds"), sha(DIODES / "area_diode_450.gds")
        )
        self.assertNotEqual(
            sha(DIODES / "area_diode_446.gds"), sha(DIODES / "area_diode_451.gds")
        )

    def test_bank_is_a_placeable_macro_with_named_terminals(self):
        bank = self.record["bank"]
        self.assertEqual(bank["outline_nm"], BANK_OUTLINE)
        self.assertEqual(bank["area_um2"], 102559.9104)
        self.assertEqual(bank["placements_nm"], PLACEMENTS)
        self.assertEqual(bank["terminals"], TERMINALS)
        self.assertEqual(
            bank["junctions"], {"diode_nd2ps_06v0": 10, "diode_pd2nw_06v0": 10}
        )
        for key, size in (("nets", 7), ("devices", 20), ("pins", 7)):
            self.assertEqual(set(bank["lvs"][key].values()), {size})
        for extension, key in (
            ("gds", "gds_sha256"),
            ("spice", "reference_sha256"),
            ("extracted.spice", "extracted_sha256"),
            ("fill.json", "fill_sha256"),
        ):
            self.assertEqual(sha(DIODES / f"area_diode_bank.{extension}"), bank[key])
        self.assertEqual(
            (
                bank["native"]["status"],
                bank["native"]["violations"],
                bank["native"]["checked_categories"],
            ),
            ("clean", 0, 763),
        )
        self.assertEqual(bank["native"]["klt"], "0.9.2")
        pins = bank["pins"]
        buses = sorted(p for p in pins if p != "VSS")
        self.assertEqual(bank["abstract_pins"], 9)
        self.assertEqual(len(buses), 8)
        for code in BUILT:
            for kind in ("F1", "F2"):
                self.assertIn(f"{kind}_{code}", buses)
        for name, pin in pins.items():
            on_rail = name in ("VSS", "F1_445", "F1_450")
            self.assertEqual(
                (pin["layer"], pin["x_nm"]), (36, 500) if on_rail else (36, 239980)
            )
            self.assertTrue(0 <= pin["y_nm"] <= BANK_OUTLINE[3])
            self.assertIn(name, bank["pin_nets"][terminal_of(name)])
        expected = {
            t: sorted([t, *[p for p in buses if terminal_of(p) == t]])
            for t in TERMINALS
        }
        self.assertEqual(bank["pin_nets"], expected)
        self.assertEqual(bank["pin_nets"]["VSS"], ["F1_445", "F1_450", "VSS"])
        # The selection bus interface gives the diode class one contact per terminal.
        interface = json.loads(
            (ROOT / "layout/selection/bus-interface.json").read_text()
        )
        self.assertEqual(interface["classes"]["diode"]["sense_contact"], "shared")
        for code in BUILT:
            self.assertEqual(
                interface["codes"][str(code)]["pins"][str(code)],
                sorted(f"F{k}_{code}" for k in (1, 2)),
            )
        socket = json.loads((DIODES / "area_diode_bank.socket.json").read_text())
        self.assertEqual(socket["schema"], "klt.socket/1")
        self.assertEqual([v * 1000 for v in socket["outline"].values()], BANK_OUTLINE)
        self.assertEqual(
            {
                p["name"]: (p["layer"], round(p["x"] * 1000), round(p["y"] * 1000))
                for p in socket["pins"]
            },
            {name: ([36, 10], pin["x_nm"], pin["y_nm"]) for name, pin in pins.items()},
        )
        for extension, key in (("socket.json", "socket_sha256"), ("lef", "lef_sha256")):
            self.assertEqual(sha(DIODES / f"area_diode_bank.{extension}"), bank[key])
        abstract = (DIODES / "area_diode_bank.lef").read_text()
        self.assertEqual(abstract.count("\n  PIN "), 9)
        self.assertIn("\n  PIN F1_446\n", abstract)
        self.assertNotIn("S1_", abstract)
        request = json.loads((DIODES / "lvs.json").read_text())
        self.assertEqual(request["layout"]["declared_pins"], TERMINALS)
        self.assertEqual(
            (request["layout"]["file"], request["reference"]["netlist"]),
            ("area_diode_bank.gds", "area_diode_bank.spice"),
        )
        report = json.loads((DIODES / "lvs.report.json").read_text())
        self.assertEqual(report["status"], "match")
        self.assertEqual(report["counts"], bank["lvs"])
        extracted = json.loads((DIODES / "extract.report.json").read_text())
        self.assertEqual(len(extracted["devices"]), 20)
        self.assertTrue(
            all(
                d["params"] == {"area_um2": 1600.0, "perimeter_um": 160.0}
                for d in extracted["devices"]
            )
        )
        netlist = (DIODES / "area_diode_bank.extracted.spice").read_text()
        self.assertEqual((netlist.count("A=1600P"), netlist.count("P=160U")), (20, 20))
        self.assertIn(
            "D$1 F1_445|F1_450|VSS C445|F2_445 diode_nd2ps_06v0 A=1600P",
            netlist,
        )
        reference = (DIODES / "area_diode_bank.spice").read_text()
        self.assertIn(
            ".subckt area_diode_bank VSS C445 A446 C446 C450 A451 C451\n", reference
        )
        self.assertEqual(reference.count("\nX"), 4)
        for code in BUILT:
            self.assertIn(
                f".subckt area_diode_{code} VSS C{code}\n"
                if BUILT[code] == "diode_nd2ps_06v0"
                else f".subckt area_diode_{code} A{code} C{code} VSS\n",
                reference,
            )

    def test_cut_and_severed_controls(self):
        cuts = self.record["cut_controls"]
        self.assertEqual(sorted(cuts), sorted(map(str, BUILT)))
        for code, control in cuts.items():
            nets = 6 if BUILT[int(code)] == "diode_nd2ps_06v0" else 5
            self.assertEqual(control["outline_nm"], [0, 0, 240480, 317360])
            for key, size in (("nets", nets), ("devices", 15), ("pins", nets)):
                self.assertEqual(set(control["lvs"][key].values()), {size})
            self.assertEqual(
                (control["native"]["status"], control["native"]["checked_categories"]),
                ("clean", 763),
            )
            self.assertEqual(control["curated"]["rules"], {})
        severed = self.record["severed_cathode_lvs"]
        self.assertEqual(
            (severed["nets"]["layout"], severed["nets"]["reference"]), (8, 7)
        )
        self.assertEqual(severed["devices"]["matched"], 19)


if __name__ == "__main__":
    unittest.main()
