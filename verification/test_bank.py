import hashlib
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "design/bank"
REPLICA = 512
BUILT = {482: "7t", 483: "9t", 484: "9t", 487: "12t"}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def map_rows():
    rows = {}
    for line in (ROOT / "spec/structure-map.md").read_text().splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) == 7 and cells[0].isdigit() and 482 <= int(cells[0]) <= 493:
            rows[int(cells[0])] = cells[6]
    return rows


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
        self.assertEqual(record["cut_control"]["cut"], 487)
        self.assertEqual(record["cut_control"]["pins"], 19)
        self.assertEqual(set(record["cut_control"]["lvs"]["nets"].values()), {1062})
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
        x0, y0, x1, y1 = placement["outline_um"]
        self.assertTrue((442.40 <= x0 and 442.96 <= y0 and x1 <= 3489.92 and y1 <= 4676.56),
                        placement)
        self.assertGreaterEqual(y0, 2144.42)
        self.assertLess(y1, placement["analog_band_y_min_um"])
        self.assertAlmostEqual(placement["area_mm2"],
                               round((x1 - x0) * (y1 - y0) / 1e6, 4), places=4)


if __name__ == "__main__":
    unittest.main()
