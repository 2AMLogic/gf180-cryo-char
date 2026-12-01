"""The analog selection switch banks (issue #90, PR 2): the committed record
names the shipped views, every connected address has its force and sense
switches in exactly one bank, the switch is the two-transistor reference of
the spec, every bank is DRC-clean, LVS-matched and probe-clean, the extracted
path passes the connectivity probe where two physical faults fail it, and the
dummy fill leaves every declared pin's landing window clear (issue #150)."""

import json
import re
import unittest
from pathlib import Path

from layout.records import sha256_file as sha
from layout.selection import bus_interface, probe

try:  # the pinned klt install brings the binding; the stream checks skip without it
    import klayout.db as db
    from layout.selection import landing
except ImportError:
    db = landing = None

ROOT = Path(__file__).resolve().parents[1]
SELECTION = ROOT / "layout/selection"
RECORD = json.loads((SELECTION / "switch-banks.json").read_text())
MODEL = json.loads((SELECTION / "switch-banks.model.json").read_text())
INTERFACE = bus_interface.load()
CONNECTED = bus_interface.connected_addresses(INTERFACE)
BANKS = RECORD["banks"]
GLOBAL = ("F1", "S1", "F2", "S2", "F3", "S3", "F4", "S4")


def address_ranges(addrs):
    runs = []
    for a in addrs:
        if runs and a == runs[-1][1] + 1:
            runs[-1][1] = a
        else:
            runs.append([a, a])
    return ", ".join(f"{lo}–{hi}" if hi > lo else str(lo) for lo, hi in runs)


def spec_cards():
    cards = {}
    for line in (ROOT / "spec/switch-reference.spice").read_text().splitlines():
        m = re.match(r"^X([np]) \S+ \S+ \S+ \S+ (nfet_03v3|pfet_03v3) w=(\S+) l=(\S+) nf=(\d+) ad=(\S+) as=(\S+) pd=(\S+) ps=(\S+)", line)
        if m:
            cards[m[1]] = (m[2], float(m[3][:-1]), float(m[4][:-1]), int(m[5]), float(m[6][:-1]), float(m[7][:-1]),
                           float(m[8][:-1]), float(m[9][:-1]))
    return cards


class EvidenceTest(unittest.TestCase):
    def test_record_names_the_shipped_views(self):
        files = RECORD["files"]
        self.assertEqual(sha(SELECTION / "switch_banks.gds"), files["gds_sha256"])
        self.assertEqual(sha(SELECTION / "switch_banks.spice"), files["reference_sha256"])
        self.assertEqual(sha(SELECTION / "switch-banks.model.json"), files["model_sha256"])
        for name, bank in BANKS.items():
            self.assertEqual(sha(SELECTION / "banks" / f"sw_bank_{name}.socket.json"), bank["socket_sha256"], name)
            self.assertEqual(sha(SELECTION / "banks" / f"sw_bank_{name}.lef"), bank["lef_sha256"], name)
        self.assertEqual(RECORD["sources"]["interface_sha256"], sha(bus_interface.JSON))
        self.assertEqual(RECORD["sources"]["open_pdks_commit"], INTERFACE["sources"]["open_pdks_commit"])
        self.assertEqual(RECORD["sources"]["klt"], "0.9.2")

    def test_readme_replay_revision_is_the_recorded_pdk(self):
        text = (SELECTION / "README.md").read_text()
        m = re.search(r"open_pdks `([0-9a-f]+)`", text.split("### Replay", 1)[1])
        self.assertIsNotNone(m)
        self.assertEqual(m[1], RECORD["sources"]["open_pdks_commit"])

    def test_readme_bank_table_matches_the_record(self):
        rows = {}
        for line in (SELECTION / "README.md").read_text().splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) == 8 and re.fullmatch(r"\d\d", cells[0]):
                rows[cells[0]] = cells
        self.assertEqual(sorted(rows), sorted(BANKS))
        for name, bank in BANKS.items():
            with self.subTest(bank=name):
                addrs = sorted(m["address"] for m in bank["members"].values())
                lvs = bank["lvs"]
                w, h = (bank["outline_nm"][2] // 1000, bank["outline_nm"][3] // 1000)
                self.assertEqual(rows[name][1:], [
                    address_ranges(addrs), str(len(addrs)), str(bank["slots"]), str(len(bank["buses"])),
                    str(len(bank["switches"])), f"{w} × {h}",
                    f"{lvs['nets']['layout']} / {lvs['devices']['layout']} / {lvs['pins']['layout']}"])

    def test_the_switch_is_the_spec_reference(self):
        for kind, card in spec_cards().items():
            drawn = RECORD["switch"]["nfet" if kind == "n" else "pfet"]
            self.assertEqual(drawn["model"], card[0])
            self.assertEqual((drawn["w_um"], drawn["l_um"], drawn["nf"], drawn["ad_um2"], drawn["as_um2"], drawn["pd_um"], drawn["ps_um"]),
                             card[1:], kind)
        reference = (SELECTION / "switch_banks.spice").read_text()
        for kind, body in (("n", "vss"), ("p", "vdd")):
            card = RECORD["switch"]["nfet" if kind == "n" else "pfet"]
            self.assertIn(f"X{kind} a g{kind[0]} b {body} {card['model']} w={card['w_um']:g}u l={card['l_um']:g}u "
                          f"nf={card['nf']} ad={card['ad_um2']:g}p as={card['as_um2']:g}p pd={card['pd_um']:g}u "
                          f"ps={card['ps_um']:g}u", reference)
        self.assertIn(".global vss vdd", reference)

    def test_every_bank_passes_drc_lvs_and_the_probe(self):
        for name, bank in BANKS.items():
            with self.subTest(bank=name):
                self.assertEqual((bank["native"]["status"], bank["native"]["violations"]), ("clean", 0))
                self.assertEqual(bank["native"]["checked_categories"], 763)
                self.assertEqual(bank["curated"]["status"], "clean")
                self.assertTrue(bank["fill"]["all_pass"])
                switches = len(bank["switches"])
                self.assertEqual(set(bank["lvs"]["nets"].values()), {bank["lvs"]["nets"]["reference"]})
                self.assertEqual(set(bank["lvs"]["devices"].values()), {2 * switches})
                self.assertEqual(set(bank["lvs"]["pins"].values()), {bank["lvs"]["pins"]["layout"]})
                self.assertEqual(bank["probe"], [])

    def test_every_device_carries_the_reference_geometry_and_body(self):
        for name, bank in BANKS.items():
            with self.subTest(bank=name):
                switches = len(bank["switches"])
                self.assertEqual(bank["geometry"]["devices"], 2 * switches)
                self.assertEqual(bank["geometry"]["bodies"], {"nfet<vss>": switches, "pfet<vdd>": switches})


class CoverageTest(unittest.TestCase):
    def test_every_connected_address_has_its_switches_in_one_bank(self):
        self.assertEqual(RECORD["totals"]["banks"], len(BANKS))
        self.assertEqual({int(n) for n in BANKS}, {a >> 4 for a in CONNECTED})
        seen = {}
        for name, bank in BANKS.items():
            number = int(name)
            for member in bank["members"].values():
                address = member["address"]
                self.assertEqual(address >> 4, number, address)
                seen[address] = bank
                pairs = {int(pin[1]) for pin in member["pins"]}
                self.assertEqual(member["pairs"], sorted(pairs))
                shared = member["sense_contact"] == "shared"
                for pin in member["pins"]:
                    pair, side = int(pin[1]), pin[0]
                    if shared:
                        self.assertEqual(side, "F", (address, pin))  # the sense branch leaves the DUT node itself
                    attached = {s["local_bus"]: s["half"] for s in bank["switches"]
                                if s["member"] == address & 15 and s["dut"] == pin}
                    expected = {f"F{pair}_B{number:02d}": 0, f"S{pair}_B{number:02d}": 1} if shared else \
                        {f"{side}{pair}_B{number:02d}": 0 if side == "F" else 1}
                    self.assertEqual(attached, expected, (address, pin))
        self.assertEqual(set(seen), CONNECTED)

    def test_every_bank_isolates_each_bus_it_uses_exactly_once(self):
        for name, bank in BANKS.items():
            with self.subTest(bank=name):
                number = int(name)
                member_buses = {s["local_bus"] for s in bank["switches"] if s["member"] != 16}
                isolation = [s for s in bank["switches"] if s["member"] == 16]
                self.assertEqual(sorted(s["local_bus"] for s in isolation), sorted(member_buses))
                self.assertEqual(sorted(s["dut"] for s in isolation), bank["buses"])
                for switch in isolation:
                    self.assertEqual((switch["dut"], switch["controls"]), (switch["local_bus"][:-4], ["ben", "ben_b"]))
                    self.assertEqual(switch["local_bus"], f"{switch['dut']}_B{number:02d}")
                self.assertTrue(set(bank["buses"]) <= set(GLOBAL))

    def test_the_nist_code_to_bank_mapping_is_recorded(self):
        rows = bus_interface.map_rows()
        for bank in BANKS.values():
            for member in bank["members"].values():
                code = member["address"] & 511
                if code in rows:
                    self.assertEqual(member["nist"], f"{rows[code][1]} / {rows[code][2]}", member["address"])
                    self.assertEqual(member["map_status"], rows[code][-1])
                    self.assertFalse(member["map_status"].startswith("Dropped"))
                    self.assertNotIn(code, bus_interface.CUT)
                else:
                    self.assertIn(code, (510, 511))
                    self.assertIn("calibration", member["nist"])
                    self.assertEqual(member["wiring"], "open" if code == 510 else "short")

    def test_no_dropped_or_reserved_code_has_a_switch(self):
        pins = {s["dut"] for bank in BANKS.values() for s in bank["switches"]}
        for _code, entry in INTERFACE["codes"].items():
            for _address, names in entry.get("pins", {}).items():
                for pin in names:
                    if entry["status"] == "calibration" and entry["wiring"] == "short" and pin[0] == "S":
                        continue  # a label on the strap node, not a pin of the macro
                    self.assertIn(pin, pins, pin)
        for code in range(494, 512):
            if code in (510, 511):
                continue
            self.assertFalse(any(f"_{code:03d}" in pin for pin in pins), code)


class PathTest(unittest.TestCase):
    def test_the_extracted_path_passes_the_probe(self):
        self.assertEqual(RECORD["path"]["probe"], [])
        self.assertEqual(probe.run(MODEL, INTERFACE), [])

    def test_the_model_holds_every_switch_between_labelled_nets(self):
        labels = {label for net in MODEL["nets"] for label in net}
        self.assertEqual(len(MODEL["switches"]), RECORD["totals"]["switches"])
        for switch in MODEL["switches"]:
            self.assertIn(switch["a"], labels)
            self.assertIn(switch["b"], labels)
            self.assertIn(switch["control"], labels)

    def test_the_calibration_references_are_wired_as_the_spec_says(self):
        nets = [set(net) for net in MODEL["nets"]]
        self.assertIn({"F1_511", "S1_511"}, nets)
        self.assertIn({"F2_511", "S2_511"}, nets)
        self.assertNotIn({"F1_510", "S1_510"}, nets)
        self.assertTrue({"F1_510"} in nets and {"S1_510"} in nets)

    def test_the_member_controls_are_shared_and_the_bank_enables_are_not(self):
        # The model names each switch by its NMOS gate: the decoder's member
        # enable line, shared by every bank, or the bank's own enable.
        controls = {s["control"] for s in MODEL["switches"]}
        self.assertEqual(controls, {f"men{m:02d}" for m in range(16)} | {f"ben{n}" for n in BANKS})
        for switch in MODEL["switches"]:
            ends = {probe.kind(switch["a"])[0], probe.kind(switch["b"])[0]}
            self.assertEqual(switch["control"][:3], "ben" if ends == {"bank", "bus"} else "men", switch)

    def test_a_removed_isolation_switch_fails_the_probe(self):
        model = {"nets": list(MODEL["nets"]),
                 "switches": [s for s in MODEL["switches"] if {s["a"], s["b"]} != {"F1_B02", "F1"}]}
        violations = probe.run(model, INTERFACE)
        self.assertIn("bank 02: F1 must be reached through exactly one isolation switch", violations)

    def test_a_sense_branch_on_the_bank_side_fails_the_probe(self):
        model = json.loads(json.dumps(MODEL))
        for switch in model["switches"]:
            if {switch["a"], switch["b"]} == {"S1_B00", "F1_001"}:
                switch["a"], switch["b"] = "S1_B00", "F1_B00"
        violations = probe.run(model, INTERFACE)
        self.assertIn("F1_001: sense branch must leave the DUT side through exactly one switch to S1_B00", violations)

    def test_the_physical_faults_fail_the_probe_and_lvs(self):
        controls = RECORD["path"]["controls"]
        self.assertEqual(controls["force_sense_strap"]["lvs"], "mismatch")
        self.assertEqual(controls["bypass_wire"]["lvs"], "mismatch")
        strap = controls["force_sense_strap"]["probe"]
        self.assertTrue(any(v.startswith("force/sense short: F1_B") and " S1_B" in v for v in strap), strap)
        bypass = controls["bypass_wire"]["probe"]
        self.assertTrue(any("f branch must be exactly one switch" in v for v in bypass), bypass)


@unittest.skipIf(db is None, "the pinned klayout binding is not installed")
class StreamTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout = db.Layout()
        cls.layout.read(str(SELECTION / "switch_banks.gds"))

    def test_every_bank_is_a_top_cell_at_its_recorded_outline(self):
        self.assertEqual(self.layout.dbu, 0.001)
        self.assertEqual(sorted(c.name for c in self.layout.top_cells()), sorted(f"sw_bank_{n}" for n in BANKS))
        for name, bank in BANKS.items():
            cell = self.layout.cell(f"sw_bank_{name}")
            box = cell.bbox()
            self.assertEqual([box.left, box.bottom, box.right, box.top], bank["outline_nm"], name)
            self.assertEqual([c.cell.name for c in cell.each_inst() if c.cell.name.endswith("__density_fill")],
                             [f"sw_bank_{name}__density_fill"])
            switches = [c for c in cell.each_inst() if c.cell.name == "sw_tg"]
            self.assertEqual(len(switches), len(bank["switches"]), name)

    def test_every_pin_label_sits_on_its_metal2_pad(self):
        for name, bank in BANKS.items():
            cell = self.layout.cell(f"sw_bank_{name}")
            metal = db.Region(cell.shapes(self.layout.layer(36, 0)))
            labels = {}
            for text in cell.shapes(self.layout.layer(36, 10)).each():
                labels.setdefault(text.text.string, set()).add(text.text.trans.disp)
            for pin, x, y in bank["pins_nm"]:
                self.assertIn(db.Point(x, y), labels[pin], (name, pin))
                self.assertFalse((metal & db.Box(x - 100, y - 100, x + 100, y + 100)).is_empty(), (name, pin))
            for switch in bank["switches"]:
                self.assertIn(switch["local_bus"], labels, (name, switch["name"]))

    def test_dummy_fill_leaves_every_pins_landing_window(self):
        """Issue #150's own measurement, replayed on the committed stream: every LEF-declared
        pin box against every dummy-metal layer, then the window the track contract grows
        around it, against the record's untrimmed control and trimmed evidence."""
        tracks = landing.tracks()
        total = 0
        for name, bank in BANKS.items():
            with self.subTest(bank=name):
                cell = self.layout.cell(f"sw_bank_{name}")
                first = landing.lef_pins(SELECTION / "banks" / f"sw_bank_{name}.lef")
                boxes = list(first.values())
                total += len(boxes)
                self.assertEqual(sorted(first), sorted({pin for pin, _, _ in bank["pins_nm"]}))
                dummy = landing.dummy_regions(self.layout, cell)
                self.assertEqual(sorted(dummy), ["34/4", "42/4", "46/4", "81/4"])
                hits, _ = landing.covered(boxes, dummy)
                self.assertEqual(hits, 0)
                evidence = bank["landing"]
                self.assertEqual((evidence["pins"], evidence["trimmed"]["pins_with_dummy"]), (len(boxes), 0))
                self.assertEqual(evidence["layers"], [[34, 4], [42, 4], [46, 4], [81, 4]])
                self.assertEqual(evidence["clearance_nm"], landing.clearance(tracks))
                self.assertEqual((tracks["width_um"], tracks["pitch_um"]), (1.0, 5.0))
                window = landing.window(boxes, cell.bbox(), tracks)
                self.assertEqual(evidence["window_um2"], round(window.area() * 1e-6, 3))
                for label, region in dummy.items():
                    self.assertEqual((window & region).area(), 0, label)
                    self.assertEqual(evidence["trimmed"]["window_under_dummy_um2"][label], 0, label)
                    self.assertGreater(evidence["untrimmed"]["window_under_dummy_um2"][label], 0, label)
                    self.assertEqual(evidence["trimmed"]["pin_coverage_pct"][label], [0.0, 0.0], label)
                    self.assertAlmostEqual(evidence["untrimmed"]["dummy_um2"][label]
                                           - evidence["trimmed"]["dummy_um2"][label],
                                           evidence["removed_um2"][label], places=3, msg=label)
                    self.assertGreaterEqual(evidence["removed_um2"][label]
                                            - evidence["untrimmed"]["window_under_dummy_um2"][label], 0, label)
                self.assertEqual(evidence["untrimmed"]["pins_with_dummy"], len(boxes))
                for label in ("46/4", "81/4"):
                    self.assertEqual(evidence["untrimmed"]["pin_coverage_pct"][label], [100.0, 100.0], label)
                density = landing.density(self.layout, cell)
                self.assertEqual(density, evidence["trimmed"]["density_percent"])
                for metal, pct in density.items():
                    self.assertGreaterEqual(pct, evidence["density_bound_percent"][metal], metal)
                for metal, pct in evidence["untrimmed"]["density_percent"].items():
                    self.assertEqual(pct, bank["fill"]["layers"][metal], metal)
        self.assertEqual(total, 2353)

    def interface_gap(self, name, member, slot):
        """The strip between a member's force and sense switches in one slot."""
        f, bank = RECORD["switch"]["floorplan_nm"], BANKS[name]
        band = f["band"] if bank["slots"] >= 3 else f["band_sparse"]
        x = band + f["margin_w"] + 1500 + bank["columns"][member] * f["column_pitch"] + 4000
        base = band + slot * f["slot"]
        return db.Box(x - 150, base + f["lower_y"] + 4000, x + 150, base + f["upper_y"] - 4000)

    def test_the_interface_joins_exactly_the_shared_and_short_contacts(self):
        for name, bank in BANKS.items():
            cell = self.layout.cell(f"sw_bank_{name}")
            metal = db.Region(cell.shapes(self.layout.layer(36, 0)))
            for member, info in bank["members"].items():
                joined = info["sense_contact"] == "shared" or info.get("wiring") == "short"
                for pair in info["pairs"]:
                    gap = self.interface_gap(name, member, pair - 1)
                    self.assertEqual((metal & gap).is_empty(), not joined, (name, member, pair))


if __name__ == "__main__":
    unittest.main()
