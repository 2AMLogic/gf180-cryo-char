import ast
import hashlib
import json
import re
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from spec import structure_map

ROOT = Path(__file__).resolve().parents[1]
CELL = ROOT / "design/moscap"
MAP = ROOT / "spec/structure-map.md"
TARGET = re.compile(
    r"^(?P<device>nfet_\w+|pfet_\w+), (?:(?:five) parallel )?(?P<w>[\d.]+) × (?P<l>[\d.]+) "
    r"(?P<unit>plates|per finger)(?:, (?P<count>\d+) parallel)?(?:; nf=(?P<nf>\d+) per plate)?; (?P<notes>.+)$"
)


def netlist_functions():
    """The generator's SPICE writers, without importing its layout dependencies."""
    tree = ast.parse((CELL / "generate.py").read_text())
    wanted = {"pin", "devices", "substrate", "references"}
    keep = [
        n
        for n in tree.body
        if (isinstance(n, ast.FunctionDef) and n.name in wanted)
        or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "BANK")
    ]
    scope = {}
    exec(compile(ast.Module(keep, []), "generate.py", "exec"), scope)  # noqa: S102
    return scope


DROPPED = {419, 420, 430, 431, 432, 433, 434, 435}
PFET_PLATES = {418, 427, 428, 429}


def map_rows():
    return {
        code: row.target for code, row in structure_map.read_map(codes=range(417, 445)).items()
    }


class MoscapBank(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.geometry = json.loads((CELL / "geometry.json").read_text())
        cls.record = json.loads((CELL / "verification.json").read_text())
        cls.rows = map_rows()

    def test_recorded_evidence_names_the_shipped_files(self):
        for name, digest in self.record["sha256"].items():
            with self.subTest(name=name):
                self.assertEqual(
                    hashlib.sha256((CELL / name).read_bytes()).hexdigest(), digest
                )
        self.assertEqual(
            set(self.record["sha256"]),
            {
                "moscap_cells.gds",
                "moscap_bank.gds",
                "moscap_cells.spice",
                "moscap_bank.spice",
                "geometry.json",
                "moscap_bank.fill.json",
            },
        )
        self.assertTrue(self.record["npfet_review_recorded"])

    def test_every_code_is_built_or_dropped(self):
        cells = self.geometry["cells"]
        self.assertEqual(set(cells), {str(c) for c in range(417, 445)})
        built = {int(c) for c, v in cells.items() if v["status"] == "built"}
        self.assertEqual(built, set(range(417, 445)) - DROPPED)
        for code in DROPPED:
            self.assertTrue(self.rows[code].startswith("Dropped"))
            self.assertIn("threshold-implant", cells[str(code)]["reason"])
        for code in range(417, 445):
            with self.subTest(code=code):
                self.assertRegex(
                    (CELL / "README.md").read_text(), rf"(?m)^\| {code} \|"
                )

    def test_the_npfet_codes_are_built_as_the_p_channel_plate(self):
        cells = self.geometry["cells"]
        for code in sorted(PFET_PLATES):
            with self.subTest(code=code):
                self.assertEqual((cells[str(code)]["status"], cells[str(code)]["device"]), ("built", "pfet_03v3"))
                self.assertIn(f"s{code}_g", self.geometry["bank"]["pins_nm"])
                self.assertRegex(self.rows[code], r"^pfet_03v3, ")
        self.assertEqual(
            self.record["bank"]["lvs"]["bodies"]["pfet"],
            ["s418_sdb", "s422_b", "s427_b", "s428_b", "s429_b", "s439_b", "s440_b", "s441_b"],
        )

    def test_drawn_dimensions_come_from_the_map(self):
        for code, cell in self.geometry["cells"].items():
            if cell["status"] != "built":
                continue
            target = TARGET.match(self.rows[int(code)])
            with self.subTest(code=code):
                self.assertIsNotNone(target)
                self.assertEqual(cell["device"], target["device"])
                self.assertEqual(
                    (cell["w_um"], cell["l_um"]),
                    (float(target["w"]), float(target["l"])),
                )
                plates = target["unit"] == "plates"
                self.assertEqual(
                    (cell["fingers"], cell["parallel"]), (1, 5) if plates else (10, 1)
                )
                drawn = self.record["cells"][code]["lvs"]["drawn"]
                self.assertEqual(
                    (drawn["w_um"], drawn["l_um"], drawn["model"]),
                    (cell["w_um"], cell["l_um"], cell["device"]),
                )
                self.assertEqual(drawn["finger_span_um"], cell["finger_span_um"])
                if "comb" in target["notes"]:
                    self.assertTrue(
                        28.8 <= cell["finger_span_um"] <= 29.7, cell["finger_span_um"]
                    )
                else:
                    self.assertEqual(cell["ld_um"], 0.52)
                expected = (
                    {"g", "sdb"} if "strapped" in target["notes"] else {"g", "sd", "b"}
                )
                self.assertEqual({p.split("_")[1] for p in cell["pins"]}, expected)

    def test_cells_match_their_netlists_and_pass_both_decks(self):
        for code, cell in self.record["cells"].items():
            with self.subTest(code=code):
                lvs, drc = cell["lvs"], cell["drc"]
                self.assertEqual(lvs["status"], "match")
                devices = 5 if self.geometry["cells"][code]["parallel"] == 5 else 10
                self.assertEqual(set(lvs["counts"]["devices"].values()), {devices})
                self.assertEqual(
                    set(lvs["counts"]["nets"].values()),
                    {len(self.geometry["cells"][code]["pins"])},
                )
                self.assertEqual(
                    drc["native"],
                    {
                        "status": "clean",
                        "violations": 0,
                        "checked_categories": 763,
                        "deck": "gf180mcu.drc",
                        "klayout": "0.30.14",
                    },
                )
                self.assertEqual(drc["curated"]["violations"], cell["curated_control"])
                bulk = self.geometry["cells"][code]["bulk"]
                instances = self.geometry["cells"][code]["parallel"]
                self.assertEqual(
                    cell["curated_control"], 4 * instances if bulk == "Bulk Tie" else 0
                )

    def test_bank_matches_its_netlist_and_passes_the_native_deck(self):
        bank, geometry = self.record["bank"], self.geometry["bank"]
        self.assertEqual(bank["lvs"]["status"], "match")
        for kind, count in (("devices", 175), ("nets", 45), ("pins", 45)):
            self.assertEqual(set(bank["lvs"]["counts"][kind].values()), {count})
        self.assertEqual(bank["lvs"]["bodies"]["nfet"], ["sub"])
        self.assertEqual(bank["drc"]["native"]["violations"], 0)
        self.assertEqual(bank["drc"]["native"]["checked_categories"], 763)
        self.assertEqual(bank["drc"]["curated"]["violations"], bank["curated_control"])
        self.assertEqual(bank["curated_control"], 156)
        self.assertEqual(len(geometry["pins_nm"]), 45)
        self.assertEqual(geometry["outline_um"], [-10.0, -10.0, 296.24, 423.2])
        self.assertEqual(
            sorted(geometry["substrate_landings"]),
            sorted(
                f"s{c}_{t}"
                for c, t in (
                    (417, "sdb"),
                    (421, "sdb"),
                    (423, "sdb"),
                    (424, "b"),
                    (425, "b"),
                    (426, "b"),
                    (436, "b"),
                    (437, "b"),
                    (438, "b"),
                    (442, "b"),
                    (443, "b"),
                    (444, "b"),
                )
            ),
        )
        self.assertIn("sub", geometry["pins_nm"])
        for code, cell in self.geometry["cells"].items():
            if cell["status"] == "built":
                self.assertIn(f"s{code}_g", geometry["pins_nm"])
        self.assertEqual(
            geometry["area_um2"],
            round(
                (geometry["outline_um"][2] - geometry["outline_um"][0])
                * (geometry["outline_um"][3] - geometry["outline_um"][1]),
                1,
            ),
        )
        fill = json.loads((CELL / "moscap_bank.fill.json").read_text())
        self.assertTrue(all(layer["pass"] for layer in fill["layers"]))

    def test_negative_controls_fail(self):
        controls = self.record["controls"]
        self.assertEqual(
            set(controls),
            {
                "native_vt_model_swapped_for_6v",
                "finger_width_0_36_written_as_0_42",
                "all_five_body_taps_opened",
                "guard_ring_tap_opened",
            },
        )
        for name in (
            "native_vt_model_swapped_for_6v",
            "finger_width_0_36_written_as_0_42",
            "all_five_body_taps_opened",
        ):
            self.assertEqual(controls[name]["status"], "mismatch", name)
        self.assertEqual(
            controls["guard_ring_tap_opened"],
            {"compare": "match", "extracted_body": "SUB"},
        )

    def generator_rows(self, transform):
        """The generator's real rows() against an edited map, with only its layout imports stubbed."""
        stubs = {n: mock.MagicMock() for n in ("gdsfactory", "gdsfactory.config", "klayout", "klayout.db")}
        with mock.patch.dict(sys.modules, stubs), tempfile.TemporaryDirectory() as tmp:
            spec = importlib.util.spec_from_file_location("moscap_generate", CELL / "generate.py")
            generate = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(generate)
            edited = Path(tmp) / "structure-map.md"
            edited.write_text(transform(MAP.read_text()))
            with mock.patch.object(generate, "MAP", edited):
                return generate.rows()

    def test_a_restored_code_with_an_empty_source_device_is_refused(self):
        for code in sorted(PFET_PLATES):
            line = next(l for l in MAP.read_text().splitlines() if l.startswith(f"| {code} |"))
            cells = line.split("|")
            cells[4] = "  "
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, "source device"):
                self.generator_rows(lambda t: t.replace(line, "|".join(cells)))

    def test_netlists_are_generated_from_the_map_rows(self):
        cells = (CELL / "moscap_cells.spice").read_text()
        bank = (CELL / "moscap_bank.spice").read_text()
        self.assertEqual(len(re.findall(r"(?m)^\.subckt s\d+ ", cells)), 20)
        self.assertRegex(bank, r"(?m)^\.subckt moscap_bank sub ")
        self.assertEqual(len(re.findall(r"(?m)^M\d+_\d+ ", bank)), 175)
        self.assertEqual(len(re.findall(r"(?m)^M\d+ ", cells)), 175)
        for line in bank.splitlines():
            if line.startswith("M"):
                card = line.split()
                self.assertRegex(
                    card[5],
                    r"^(nfet_03v3|nfet_06v0|nfet_06v0_nvt|pfet_03v3|pfet_06v0)$",
                )
                self.assertRegex(card[6], r"^W=[\d.]+U$")
                self.assertRegex(card[7], r"^L=[\d.]+U$")
                if card[5].startswith("nfet"):
                    self.assertEqual(card[4], "sub")
                else:
                    self.assertNotEqual(card[4], "sub")
                    self.assertRegex(card[4], r"^s\d+_(b|sdb)$")

    def test_instance_names_are_unique_inside_every_subcircuit(self):
        for name in ("moscap_cells.spice", "moscap_bank.spice"):
            names, inside = [], False
            for line in (CELL / name).read_text().splitlines():
                if line.startswith(".subckt"):
                    names, inside = [], True
                elif line.startswith(".ends"):
                    self.assertEqual(len(names), len(set(names)), name)
                    inside = False
                elif inside and line.startswith("M"):
                    names.append(line.split()[0])
            self.assertFalse(inside, name)

    def test_a_strapped_pfet_keeps_its_well_apart_from_the_substrate(self):
        row = {
            "code": 418,
            "device": "pfet_03v3",
            "terminals": ["g", "sdb"],
            "devices": 1,
            "nf": 1,
            "w": 40,
            "l": 40,
        }
        fns = netlist_functions()
        with tempfile.TemporaryDirectory() as tmp:
            ports = fns["references"]([row], Path(tmp))
            bank = (Path(tmp) / "moscap_bank.spice").read_text()
        self.assertIn("s418_sdb", ports)
        self.assertEqual(len(ports), len(set(ports)))
        card = next(x for x in bank.splitlines() if x.startswith("M418_1 ")).split()
        self.assertEqual(card[1:5], ["s418_sdb", "s418_g", "s418_sdb", "s418_sdb"])
        self.assertFalse(fns["substrate"](row))
        rows = [
            {**row, "code": 417, "device": "nfet_03v3"},
            row,
            {**row, "code": 422, "device": "pfet_06v0", "terminals": ["g", "sd", "b"]},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            ports = fns["references"](rows, Path(tmp))
            header = (Path(tmp) / "moscap_bank.spice").read_text().splitlines()[0]
        self.assertEqual(
            ports,
            ["sub", "s417_g", "s418_g", "s418_sdb", "s422_g", "s422_sd", "s422_b"],
        )
        self.assertEqual(header.split()[2:], ports)
