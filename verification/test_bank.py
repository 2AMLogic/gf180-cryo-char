import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock

import klayout.db as db

from layout.records import sha256_file as digest
from layout.selection import landing

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "design/bank"
REPLICA = 512
BUILT = {482: "7t", 483: "9t", 484: "9t", 487: "12t"}
CUT_REASONS = {"487": "freeze cut control, port=3", "999": "freeze cut control, port=7"}
GROUPS = {"ro_bank_r1": {482, 483, 484, 487}, "ro_bank_r2": {994, 995, 996, 999}}


def map_rows():
    rows = {}
    for line in (ROOT / "spec/structure-map.md").read_text().splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) == 7 and cells[0].isdigit() and 482 <= int(cells[0]) <= 493:
            rows[int(cells[0])] = cells[6]
    return rows


GENERATOR_SPEC = importlib.util.spec_from_file_location("bank_generate", BANK / "generate.py")
GENERATOR = importlib.util.module_from_spec(GENERATOR_SPEC)
GENERATOR_SPEC.loader.exec_module(GENERATOR)
VERIFY_SPEC = importlib.util.spec_from_file_location("bank_verify", BANK / "verify.py")
VERIFY = importlib.util.module_from_spec(VERIFY_SPEC)
VERIFY_SPEC.loader.exec_module(VERIFY)


class CutRecording(unittest.TestCase):
    """The cut table stays self-describing without a PDK: codes(), parsing and the group guard."""

    def codes(self, cut):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            GENERATOR.codes(dest, map_rows(), sorted(BUILT.items()), cut)
            return json.loads((dest / "ro_bank.codes.json").read_text())

    def test_uncut_table_is_the_committed_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            GENERATOR.codes(dest, map_rows(), sorted(BUILT.items()), {})
            self.assertEqual((dest / "ro_bank.codes.json").read_bytes(),
                             (BANK / "ro_bank.codes.json").read_bytes())

    def test_the_generators_own_map_rows_reproduce_the_committed_table(self):
        """Regression coverage, not a test that fails on the merge base: main() hands codes() the
        generator's own map_rows(), and that path must write the committed table byte for byte, which
        guards the intermediate Row-valued implementation."""
        rows = GENERATOR.map_rows()
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            GENERATOR.codes(dest, rows, sorted(GENERATOR.specimens(rows)[0]), {})
            self.assertEqual((dest / "ro_bank.codes.json").read_bytes(),
                             (BANK / "ro_bank.codes.json").read_bytes())

    def test_code_cut_at_both_addresses_is_cut_with_each_reason(self):
        table = self.codes({487: "port=3", 999: "port=7"})
        self.assertEqual(table["487"], {
            "status": "cut", "family": "12t", "addresses": [487, 999], "cut": [487, 999],
            "cut_reasons": {"487": "port=3", "999": "port=7"},
        })
        for code in ("482", "483", "484"):
            self.assertEqual(table[code]["status"], "built")
            self.assertNotIn("cut_reasons", table[code])

    def test_code_cut_at_one_address_stays_built(self):
        table = self.codes({487: "port=3"})
        self.assertEqual(table["487"], {
            "status": "built", "family": "12t", "addresses": [487, 999], "cut": [487],
            "cut_reasons": {"487": "port=3"},
        })
        table = self.codes({999: "port=7"})
        self.assertEqual(table["487"]["cut"], [999])
        self.assertEqual(table["487"]["cut_reasons"], {"999": "port=7"})
        self.assertEqual(table["487"]["status"], "built")

    def test_cut_parsing_splits_on_the_first_equals_and_strips(self):
        built = sorted(BUILT.items())
        self.assertEqual(GENERATOR.parse_cut(["487=port=3", "999= port 7 "], built),
                         {487: "port=3", 999: "port 7"})
        for value in ("487", "487=", "487=   ", "=port", "four=port", "485=port", "998=port",
                      "-1=port", "487.0=port"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                GENERATOR.parse_cut([value], built)
        with self.assertRaisesRegex(ValueError, "twice"):
            GENERATOR.parse_cut(["487=port", "487=again"], built)

    def test_emptying_a_placement_group_is_rejected(self):
        built = sorted(BUILT.items())
        GENERATOR.check_groups(built, {482: "a", 483: "b", 484: "c"})
        for name, group in GROUPS.items():
            with self.subTest(group=name), self.assertRaisesRegex(ValueError, name):
                GENERATOR.check_groups(built, {address: "why" for address in group})
        everything = {address: "why" for address in set().union(*GROUPS.values())}
        with self.assertRaisesRegex(ValueError, "ro_bank_r1"):
            GENERATOR.check_groups(built, everything)

    def test_assemble_guards_the_group_itself(self):
        cores, shifter = GENERATOR.inputs()
        for name, group in GROUPS.items():
            with self.subTest(group=name), self.assertRaisesRegex(ValueError, name):
                GENERATOR.assemble(GENERATOR.db.Layout(), cores, shifter, sorted(BUILT.items()),
                                   {address: "why" for address in group})

    def test_a_family_with_no_placed_specimen_leaves_no_orphan_cells(self):
        cores, shifter = GENERATOR.inputs()
        layout = GENERATOR.db.Layout()
        names, members, _ = GENERATOR.assemble(layout, cores, shifter, sorted(BUILT.items()),
                                             {487: "why", 999: "why"})
        self.assertEqual([cell.name for cell in layout.top_cells()], ["ro_bank"])
        self.assertIsNone(layout.cell("ro_12t_read"))
        self.assertEqual(len(names), 17)
        self.assertTrue({"en_999", "ro_clk_487"}.isdisjoint(names))
        self.assertEqual([code for code, _ in members["ro_bank_r2"]], [994, 995, 996, None])

    def test_main_validates_the_cut_set_before_reading_the_inputs(self):
        cuts = [item for address in GROUPS["ro_bank_r1"] for item in ("--cut", f"{address}=why")]
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
            argv = ["generate.py", "--pdk", f"{tmp}/no-pdk", "--out", f"{tmp}/out", *cuts]
            stack.enter_context(mock.patch("sys.argv", argv))
            stack.enter_context(mock.patch.object(GENERATOR, "inputs",
                                                  side_effect=AssertionError("inputs() reached")))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            with self.assertRaisesRegex(ValueError, "ro_bank_r1"):
                GENERATOR.main()


class OscillatorBank(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((BANK / "verification.json").read_text())
        cls.socket = json.loads((BANK / "ro_bank.socket.json").read_text())
        cls.codes = json.loads((BANK / "ro_bank.codes.json").read_text())

    def test_evidence_names_the_shipped_views(self):
        record = self.record
        for view, expected in record["views_sha256"].items():
            self.assertEqual(digest(BANK / f"ro_bank.{view}"), expected, view)
        for name, expected in record["inputs_sha256"].items():
            folder = "ro-isolation" if name.startswith("ro_") else "ro-crossing"
            self.assertEqual(digest(ROOT / "design" / folder / name), expected, name)
        for kind, count in (("nets", 1213), ("devices", 2400), ("pins", 21)):
            self.assertEqual(set(record["lvs"][kind].values()), {count})
        self.assertEqual(record["severed_receiver_lvs"]["nets"]["layout"], 1214)
        self.assertEqual(record["native"]["violations"], 0)
        self.assertEqual(record["native"]["checked_categories"], 763)
        rings = json.loads((ROOT / "design/rings/verification.json").read_text())
        inherited = {rule: 2 * n for rule, n in rings["12t"]["curated"]["rules"].items()}
        self.assertEqual(record["curated"]["rules"], inherited)
        self.assertEqual(record["curated"]["status"], "violations")
        self.assertEqual(record["body_connections"],
                         {"nfet_vss": 1208, "pfet_vro": 1176, "pfet_vprog": 16})
        partial, full = record["cut_control"]["partial"], record["cut_control"]["full_code"]
        self.assertEqual(partial["cut"], [487])
        self.assertEqual(partial["status"], "built")
        self.assertEqual(partial["cut_reasons"], {"487": CUT_REASONS["487"]})
        self.assertEqual(partial["pins"], 19)
        self.assertEqual(set(partial["lvs"]["nets"].values()), {1062})
        self.assertEqual(full["cut"], [487, 999])
        self.assertEqual(full["status"], "cut")
        self.assertEqual(full["cut_reasons"], CUT_REASONS)
        self.assertEqual(full["pins"], 17)
        for kind, count in (("nets", 911), ("devices", 1800), ("pins", 17)):
            self.assertEqual(set(full["lvs"][kind].values()), {count}, kind)
        fill = json.loads((BANK / "ro_bank.fill.json").read_text())
        self.assertTrue(fill["all_pass"])
        left, bottom, right, top = (int(v) for v in re.findall(r"-?\d+", record["bbox_nm"]))
        self.assertEqual(fill["extent_um"], [left / 1000, bottom / 1000, right / 1000, top / 1000])

    def test_per_code_table_follows_the_map(self):
        rows = map_rows()
        self.assertEqual(sorted(self.codes), [str(code) for code in range(482, 494)])
        for code, column in rows.items():
            entry = self.codes[str(code)]
            if code in BUILT:
                self.assertEqual(entry["status"], "built")
                self.assertEqual(entry["family"], BUILT[code])
                self.assertEqual(entry["addresses"], [code, code + REPLICA])
                self.assertEqual(entry["cut"], [])
                self.assertNotIn("cut_reasons", entry)
            else:
                self.assertEqual(entry["status"], "dropped")
                self.assertEqual(entry["reason"], column)
                self.assertTrue(column.startswith("Dropped"))
        ports = self.record["placement"]["port_mapping"]
        self.assertEqual(ports, {str(code + REPLICA * replica): slot + 4 * replica
                                for slot, code in enumerate(BUILT) for replica in (0, 1)})
        bench = (ROOT / "verification/tb_ring_readout.v").read_text()
        addresses = {int(a) for a in re.findall(r"ring_address\[\d\]=(\d+)", bench)}
        self.assertEqual(addresses,
                         {code + REPLICA * replica for code in BUILT for replica in (0, 1)})

    def test_netlist_terminals_and_instances(self):
        spice = (BANK / "ro_bank.spice").read_text()
        header = next(l for l in spice.splitlines() if l.startswith(".subckt ro_bank")).split()[2:]
        self.assertEqual(header, [pin["name"] for pin in self.socket["pins"]])
        self.assertEqual(len(header), 21)
        for code, family in BUILT.items():
            for address in (code, code + REPLICA):
                self.assertIn(f"Xcore_{address} en_{address} rx_{address} read read_b vro vss "
                              f"ro_{family}_read", spice)
                self.assertIn(f"Xshift_{address} rx_{address} ro_clk_{address} vro vprog vss "
                              "efuse_ls", spice)
        self.assertEqual(spice.count("Xcore_"), 8)
        for code, column in map_rows().items():
            self.assertIn(f"* {code}: {column}", spice)

    def test_socket_lef_and_placement(self):
        outline = self.socket["outline"]
        left, bottom, right, top = (int(v) for v in re.findall(r"-?\d+", self.record["bbox_nm"]))
        self.assertEqual([outline[k] * 1000 for k in ("x0", "y0", "x1", "y1")],
                         [left, bottom, right, top])
        lef = (BANK / "ro_bank.lef").read_text()
        macro = re.search(r"MACRO ro_bank\n(.*?)\nEND ro_bank", lef, re.S).group(1)
        size = re.search(r"SIZE ([\d.]+) BY ([\d.]+)", macro)
        extent = [round(outline["x1"] - outline["x0"], 4), round(outline["y1"] - outline["y0"], 4)]
        self.assertEqual([float(size[1]), float(size[2])], extent)
        names = {pin["name"] for pin in self.socket["pins"]}
        self.assertEqual(set(re.findall(r"^  PIN (\S+)", macro, re.M)), names)
        for pin in self.socket["pins"]:
            self.assertEqual(pin["layer"], [36, 10])
            block = re.search(rf"PIN {re.escape(pin['name'])}\n(.*?)END {re.escape(pin['name'])}",
                              macro, re.S).group(1)
            self.assertIn("LAYER Metal2", block)
            x, y = pin["x"] - outline["x0"], pin["y"] - outline["y0"]
            rects = [tuple(float(v) for v in r) for r in
                     re.findall(r"RECT ([-\d.]+) ([-\d.]+) ([-\d.]+) ([-\d.]+)", block)]
            self.assertTrue(any(a <= x <= c and b <= y <= d for a, b, c, d in rects), pin["name"])
        placement = self.record["placement"]
        self.assertEqual(VERIFY.placement(self.socket, BANK / "ro_bank.codes.json"), placement)
        trial = json.loads((ROOT / "flow/controller-integration/evidence.json").read_text())
        ctrl = [v / VERIFY.TRIAL_DBU_UM for v in trial["macro_bboxes_dbu"]["cryo_char_ctrl"]]
        x0, y0, x1, y1 = placement["outline_um"]
        self.assertTrue((442.40 <= x0 and 442.96 <= y0 and x1 <= 3489.92 and y1 <= 4676.56),
                        placement)
        self.assertEqual(x0, ctrl[0])
        self.assertGreaterEqual(y0 - ctrl[3], 55)
        self.assertAlmostEqual(placement["clearance_to_controller_um"], y0 - ctrl[3], places=2)
        self.assertLess(y1, placement["analog_band_y_min_um"])
        self.assertAlmostEqual(placement["area_mm2"],
                               round((x1 - x0) * (y1 - y0) / 1e6, 4), places=4)

    def test_dummy_fill_leaves_every_pins_landing_window(self):
        """Issue #125's own measurement, replayed on the committed stream: the declared Metal2
        pad under every `36/10` label against every dummy-metal layer, then the window the
        track contract grows around it."""
        cores, shifter = GENERATOR.inputs()
        _, _, pins = GENERATOR.assemble(GENERATOR.db.Layout(), cores, shifter,
                                        sorted(BUILT.items()), {})
        boxes = [box for _, box in pins]
        layout = db.Layout()
        layout.read(str(BANK / "ro_bank.gds"))
        top = layout.top_cell()
        outline = top.bbox()
        texts = [db.Point(s.text.trans.disp) for s in top.shapes(layout.layer(36, 10)).each()
                 if s.is_text()]
        self.assertEqual((len(pins), len(texts)), (26, 26))
        for point in texts:
            self.assertEqual(sum(box.contains(point) for box in boxes), 1, point)
        left, bottom, _, _ = (int(v) for v in re.findall(r"-?\d+", self.record["bbox_nm"]))
        self.assertEqual((outline.left, outline.bottom), (left, bottom))
        first = {}
        for name, box in pins:
            first.setdefault(name, box.moved(-left, -bottom))
        self.assertEqual(first, landing.lef_pins(BANK / "ro_bank.lef"))
        dummy = landing.dummy_regions(layout, top)
        self.assertEqual(sorted(dummy), ["34/4", "42/4", "46/4", "81/4"])
        hits, _ = landing.covered(boxes, dummy)
        self.assertEqual(hits, 0)
        evidence = self.record["landing"]
        tracks = landing.tracks()
        self.assertEqual((evidence["pins"], evidence["trimmed"]["pins_with_dummy"]), (26, 0))
        self.assertEqual(evidence["layers"], [[34, 4], [42, 4], [46, 4], [81, 4]])
        self.assertEqual(evidence["clearance_nm"], landing.clearance(tracks))
        self.assertEqual((tracks["width_um"], tracks["pitch_um"]), (1.0, 5.0))
        window = landing.window(boxes, outline, tracks)
        self.assertEqual(evidence["window_um2"], round(window.area() * 1e-6, 3))
        for label, region in dummy.items():
            self.assertEqual((window & region).area(), 0, label)
            self.assertEqual(evidence["trimmed"]["window_under_dummy_um2"][label], 0)
            self.assertGreater(evidence["untrimmed"]["window_under_dummy_um2"][label], 0)
            self.assertAlmostEqual(evidence["untrimmed"]["dummy_um2"][label]
                                   - evidence["trimmed"]["dummy_um2"][label],
                                   evidence["removed_um2"][label], places=3, msg=label)
            fragments = (evidence["removed_um2"][label]
                         - evidence["untrimmed"]["window_under_dummy_um2"][label])
            self.assertGreaterEqual(fragments, 0, label)
            self.assertLess(fragments, 0.01 * evidence["removed_um2"][label], label)
        self.assertEqual(evidence["untrimmed"]["pins_with_dummy"], evidence["pins"])
        for label in ("34/4", "81/4"):
            self.assertEqual(evidence["untrimmed"]["pin_coverage_pct"][label], [100.0, 100.0])
            self.assertEqual(evidence["trimmed"]["pin_coverage_pct"][label], [0.0, 0.0])
        for label in ("42/4", "46/4"):
            self.assertEqual(evidence["untrimmed"]["pin_coverage_pct"][label], [0.0, 100.0])
            self.assertEqual(evidence["trimmed"]["pin_coverage_pct"][label], [0.0, 0.0])
        density = landing.density(layout, top)
        self.assertEqual(density, evidence["trimmed"]["density_percent"])
        bounds = {r["name"]: r["bound"] for r in
                  json.loads((BANK / "ro_bank.fill.json").read_text())["layers"]
                  if r["name"] in landing.METALS}
        for metal, pct in density.items():
            self.assertGreaterEqual(pct, bounds[metal], metal)


if __name__ == "__main__":
    unittest.main()
