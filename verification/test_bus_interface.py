"""The analog selection bus interface (issue #90, PR 1): the contract in
layout/selection/bus-interface.json replays from the spec, agrees with the
ratified pad order, the structure map and the selector RTL, and its
connectivity probe accepts the contract topology and rejects a shorted
force/sense branch."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from layout.selection import bus_interface, probe
from spec import structure_map

ROOT = Path(__file__).resolve().parents[1]
INTERFACE = bus_interface.load()
BUSES = {bus["name"]: bus for bus in INTERFACE["buses"]}
CONNECTED = bus_interface.connected_addresses(INTERFACE)
MOSCAP = ROOT / "design/moscap"
MOSCAP_GEOMETRY = json.loads((MOSCAP / "geometry.json").read_text())
ARRAYS = ROOT / "design/array-banks"
ARRAY_INTERFACE = json.loads((ARRAYS / "interface.json").read_text())


class ReplayTest(unittest.TestCase):
    def test_json_replays_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as scratch:
            target = Path(scratch) / "bus-interface.json"
            bus_interface.main(["-o", str(target)])
            self.assertEqual(target.read_bytes(), bus_interface.JSON.read_bytes())
        self.assertEqual(bus_interface.main(["--check"]), 0)

    def test_the_script_runs_by_path_without_pythonpath(self):
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        done = subprocess.run([sys.executable, str(Path(bus_interface.__file__)), "--check"],
                              cwd=tempfile.gettempdir(), env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)


class PadOrderTest(unittest.TestCase):
    def test_pad_order_matches_die_plan(self):
        die_plan = (ROOT / "spec/die-plan.md").read_text()
        rows = re.findall(r"^\| North (?:analog|bidir)\[[^\]]*\][^|]*\| ([A-Z0-9, ]+) \|", die_plan, re.M)
        pads = [name.strip() for row in rows for name in row.split(",")]
        self.assertEqual(pads, [bus["name"] for bus in INTERFACE["buses"]])
        self.assertEqual([bus["analog_pad"] for bus in INTERFACE["buses"]], list(range(9)))
        for bus in INTERFACE["buses"]:
            self.assertEqual(bus["pair"], None if bus["name"] == "GUARD" else int(bus["name"][1]))
            self.assertEqual(bus["side"], {"G": "guard", "F": "force", "S": "sense"}[bus["name"][0]])

    def test_core_access_is_the_pad_pin_layer(self):
        pdk = Path(os.environ.get("PDK_ROOT", Path.home() / ".ciel")) / "gf180mcuD"
        lef = pdk / "libs.ref/gf180mcu_fd_io/lef" / INTERFACE["sources"]["pad_lef"]
        if not lef.exists():
            self.skipTest("pinned gf180mcuD install not available")
        self.assertIn((pdk / "SOURCES").read_text().split()[1], INTERFACE["sources"]["open_pdks_commit"])
        signal = lef.read_text().split("PIN ASIG5V")[1].split("END ASIG5V")[0]
        self.assertEqual(set(re.findall(r"LAYER (\w+)", signal)), {"Metal5", "Metal2"}, "the pad's core-side access changed")
        fingers = [tuple(map(float, m)) for m in re.findall(r"LAYER Metal2 ;\s*RECT ([\d.]+) [\d.]+ ([\d.]+) [\d.]+", signal)]
        access = INTERFACE["pad"]["core_access"]
        self.assertEqual(len(fingers), access["fingers"])
        self.assertEqual(round(fingers[0][1] - fingers[0][0], 2), access["finger_width_um"])
        self.assertEqual(round(fingers[1][0] - fingers[0][0], 2), access["finger_pitch_um"])
        self.assertEqual(INTERFACE["tracks"]["pin_layer"]["name"], access["layer"])


class TrackTest(unittest.TestCase):
    def test_pitch_is_width_plus_space_and_clears_the_deck(self):
        tracks = INTERFACE["tracks"]
        self.assertEqual(tracks["pitch_um"], tracks["width_um"] + tracks["space_um"])
        for key in ("pin_layer", "trunk_layer"):
            layer, rules = tracks[key], tracks["rules"][tracks[key]["name"]]
            self.assertGreaterEqual(tracks["width_um"], rules["min_width_um"])
            self.assertGreaterEqual(tracks["space_um"], rules["min_space_um"])
            self.assertGreaterEqual(tracks["width_um"] * tracks["width_um"], rules["min_area_um2"])
            self.assertEqual(layer["gds"], {"Metal2": [36, 0], "Metal3": [42, 0]}[layer["name"]])
        self.assertEqual(tracks["stub_via"]["gds"], [38, 0])
        self.assertGreaterEqual(tracks["width_um"], tracks["stub_via"]["size_um"] + 0.2)

    def test_every_bus_has_one_track_and_guard_shields_every_bus(self):
        order = INTERFACE["tracks"]["order"]
        self.assertEqual(sorted(order), sorted(list(BUSES) + ["GUARD"] * 4))
        self.assertEqual((order[0], order[-1]), ("GUARD", "GUARD"))
        self.assertEqual([n for n in order if n != "GUARD"], [b["name"] for b in INTERFACE["buses"] if b["name"] != "GUARD"])
        for index, name in enumerate(order):
            if name != "GUARD":
                partner = ("S" if BUSES[name]["side"] == "force" else "F") + name[1]
                self.assertEqual({order[index - 1], order[index + 1]}, {"GUARD", partner}, name)


class NamingTest(unittest.TestCase):
    def test_every_pin_parses_and_matches_its_class(self):
        grammar = re.compile(r"^(F|S)([1-4])_(\d{3})$")
        for code, entry in INTERFACE["codes"].items():
            cls = INTERFACE["classes"][entry["class"]] if "class" in entry else None
            for address, pins in entry.get("pins", {}).items():
                self.assertEqual(pins, [f"{t['bus']}_{int(address):03d}" for t in cls["terminals"]], pins)
                for pin in pins:
                    side, pair, digits = grammar.match(pin).groups()
                    self.assertEqual(int(digits), int(address), pin)
                    self.assertIn(int(address), CONNECTED)
                    self.assertIn(side + pair, [t["bus"] for t in cls["terminals"]], pin)
                if int(address) >= 512:
                    self.assertTrue(cls["replica"], address)
                    self.assertEqual(int(address), int(code) + 512)
                    self.assertIn(str(code), entry["pins"], "a replica always sits beside its primary")

    def test_no_pin_address_exceeds_the_three_digit_bound(self):
        bound = bus_interface.PIN_ADDRESS_MAX
        self.assertEqual(bound, 999)
        self.assertEqual(probe.kind(f"F1_{bound:03d}"), ("dut", "F", 1, bound))
        self.assertIsNone(probe.kind(f"F1_{bound + 1:03d}"), "the probe grammar must stop at the bound")
        for entry in INTERFACE["codes"].values():
            for address, pins in entry.get("pins", {}).items():
                self.assertLessEqual(int(address), bound, pins)
                for pin in pins:
                    self.assertEqual(probe.kind(pin), ("dut", pin[0], int(pin[1]), int(address)), pin)

    def test_the_bound_is_enforced_when_a_pin_is_generated(self):
        self.assertEqual(bus_interface.pins("ro", 487), {"487": ["F1_487", "F2_487"], "999": ["F1_999", "F2_999"]})
        with self.assertRaisesRegex(ValueError, "code 488: address 1000 .*exactly three decimal digits.*at most 999"):
            bus_interface.pins("ro", 488)

    def test_shared_contact_classes_expose_only_force_pins(self):
        for name, cls in INTERFACE["classes"].items():
            sides = {t["bus"][0] for t in cls["terminals"]}
            self.assertEqual(sides, {"F"} if cls["sense_contact"] == "shared" else {"F", "S"}, name)
            self.assertIn(cls["sense_contact"], ("shared", "separate"))

    def test_bank_bus_names_follow_the_selector_partition(self):
        for address in sorted(CONNECTED):
            bank = address >> INTERFACE["addressing"]["bank_shift"]
            self.assertEqual(bank, address // 16)
            self.assertEqual(address & 15, address % 16)
            self.assertEqual(bus_interface.bank_bus("F1", bank), f"F1_B{bank:02d}")


class CoverageTest(unittest.TestCase):
    def map_rows(self):
        return structure_map.read_map()

    def test_every_map_code_is_covered_with_the_map_status(self):
        rows = self.map_rows()
        self.assertEqual(set(rows), set(range(1, 494)))
        codes = INTERFACE["codes"]
        for code, fields in rows.items():
            with self.subTest(code=code):
                entry = codes[str(code)]
                if fields[-1].startswith("Dropped"):
                    self.assertEqual(entry["status"], "dropped", "the map's own disposition")
                self.assertIn(entry["status"], ("dropped", "cut", "built"))
                if entry["status"] == "built":
                    self.assertIn(str(code), entry["pins"], "a built code has its primary address")
                else:
                    self.assertEqual(entry.get("pins", {}), {}, "a dropped, cut or reserved code has no pins")
                    self.assertTrue(entry["reason"], code)
                worksheet = fields[1].split("!")[0]
                self.assertIn(worksheet, INTERFACE["classes"][entry["class"]]["worksheets"], f"code {code} class")

    def test_no_map_row_states_a_cut_in_the_target_column(self):
        for code, fields in self.map_rows().items():
            with self.subTest(code=code):
                self.assertFalse(fields[-1].startswith("Cut"), f"code {code}: a cut goes in bus_interface.CUT, not the"
                                 " map row; keep the target column in its built form")

    def test_reserved_and_calibration_codes(self):
        codes = INTERFACE["codes"]
        for code in (0, *range(494, 510)):
            self.assertEqual(codes[str(code)]["status"], "reserved")
            self.assertNotIn(code, CONNECTED)
        self.assertEqual(codes["510"]["pins"], {"510": ["F1_510", "S1_510", "F2_510", "S2_510"]})
        self.assertEqual(codes["511"]["pins"], {"511": ["F1_511", "S1_511", "F2_511", "S2_511"]})
        self.assertEqual((codes["510"]["status"], codes["510"]["wiring"]), ("calibration", "open"))
        self.assertEqual((codes["511"]["status"], codes["511"]["wiring"]), ("calibration", "short"))
        self.assertEqual(set(codes), {str(c) for c in range(512)})

    def test_connected_set_matches_the_selector_rtl(self):
        selector = (ROOT / "rtl/selector.v").read_text()

        def expression(name):
            return re.search(rf"wire (?:\[[0-9]:0\] )?{name} = (.*?);\n", selector, re.S).group(1).strip()

        self.assertEqual(expression("code"), "pending_addr[8:0]")
        ring = {int(n) for n in re.findall(r"code == (\d+)", expression("ring"))}
        replica_expr = expression("has_replica")
        self.assertIn("|ring", replica_expr)
        self.assertEqual(re.findall(r"code >= (\d+) && code <= (\d+)", replica_expr), [("456", "463")])
        primary = expression("primary").replace("&&", " and ").replace("||", " or ")
        supported = {code for code in range(512) if eval(f"({primary})")}  # noqa: S307 - the repo's own RTL
        # A cut code stays a primary code: the selector disconnects it through its
        # CUT_PATHS synthesis mask, not by editing `primary` (layout/selection/README.md).
        self.assertLessEqual(set(bus_interface.CUT), supported)
        live = supported - set(bus_interface.CUT)
        replicas = {code for code in range(456, 464) if code in live} | (ring & live)
        self.assertEqual(CONNECTED, live | {code + 512 for code in replicas})
        self.assertEqual(bus_interface.replica_codes(INTERFACE), replicas)


class ProbeTest(unittest.TestCase):
    def setUp(self):
        self.model = probe.reference_model(INTERFACE)

    def test_probe_accepts_the_contract_topology(self):
        self.assertEqual(probe.run(self.model, INTERFACE), [])

    def test_a_shorted_force_and_sense_bus_fails(self):
        self.model["nets"].append({"F1_B01", "S1_B01"})
        violations = probe.run(self.model, INTERFACE)
        self.assertIn("force/sense short: F1_B01 S1_B01", violations)

    def test_a_sense_branch_on_the_bank_side_fails(self):
        # Move code 16's drain sense switch to the bus side of its force
        # switch: the DUT pin then reaches the sense bus only through the
        # force switch, which is exactly what the Kelvin branch forbids.
        for switch in self.model["switches"]:
            if switch["a"] == "F1_016" and switch["b"] == "S1_B01":
                switch["a"] = "F1_B01"
        violations = probe.run(self.model, INTERFACE)
        self.assertIn("F1_016: sense branch must leave the DUT side through exactly one switch to S1_B01", violations)

    def test_a_wire_instead_of_a_sense_switch_fails(self):
        self.model["nets"].append({"F2_016", "S2_B01"})
        violations = probe.run(self.model, INTERFACE)
        self.assertIn("force/sense short: F2_016 S2_B01", violations)

    def test_a_connected_reserved_code_fails(self):
        self.model["nets"].append({"F1_494", "F1_B30", "F1_B31"})
        violations = probe.run(self.model, INTERFACE)
        self.assertTrue(any("F1_494" in v and "not connected" in v for v in violations), violations)

    def test_a_declared_pin_missing_from_the_model_fails(self):
        self.model["nets"] = [n for n in self.model["nets"] if not n & {"F1_016", "F2_016"}]
        self.model["switches"] = [s for s in self.model["switches"]
                                  if not {s["a"], s["b"]} & {"F1_016", "F2_016"}]
        violations = probe.run(self.model, INTERFACE)
        self.assertIn("F1_016: declared by the interface but absent from the model", violations)

    def test_the_short_calibration_strap_is_the_only_allowed_join(self):
        self.assertIn("force/sense short: F1_510 S1_510",
                      probe.run({**self.model, "nets": self.model["nets"] + [{"F1_510", "S1_510"}]}, INTERFACE))
        self.model["nets"] = [n for n in self.model["nets"] if n != {"F1_511", "S1_511"}]
        self.assertIn("short calibration 511: F1 and S1 are separate", probe.run(self.model, INTERFACE))

    def test_a_second_switch_on_a_dut_node_fails(self):
        self.model["switches"].append({"a": "F1_016", "b": "F2_B01", "control": "bank01_member00"})
        violations = probe.run(self.model, INTERFACE)
        self.assertIn("F1_016: carries 3 switches, expected 2", violations)


class CutTest(unittest.TestCase):
    def test_cut_matches_the_moscap_record(self):
        cut = {int(code): cell["reason"] for code, cell in MOSCAP_GEOMETRY["cells"].items() if cell["status"] == "cut"}
        self.assertEqual(bus_interface.CUT, cut)
        self.assertEqual(cut, {})
        for code, pins in ((418, ["F1_418", "F2_418"]), (427, ["F1_427", "F2_427", "F3_427"]),
                           (428, ["F1_428", "F2_428", "F3_428"]), (429, ["F1_429", "F2_429", "F3_429"])):
            with self.subTest(code=code):
                self.assertEqual(INTERFACE["codes"][str(code)]["pins"], {str(code): pins})
                self.assertEqual(MOSCAP_GEOMETRY["cells"][str(code)]["device"], "pfet_03v3")

    def test_a_cut_code_keeps_its_address_reserved_without_pins(self):
        for code, reason in bus_interface.CUT.items():
            with self.subTest(code=code):
                self.assertEqual(INTERFACE["codes"][str(code)]["status"], "cut")
                self.assertEqual(INTERFACE["codes"][str(code)]["reason"], reason)
                self.assertNotIn("pins", INTERFACE["codes"][str(code)])
                self.assertNotIn(code, CONNECTED)
                self.assertNotIn(code, bus_interface.replica_codes(INTERFACE))
        with mock.patch.object(bus_interface, "CUT", {418: "held for the test"}):
            codes = bus_interface.build()["codes"]
        self.assertEqual(codes["418"], {"status": "cut", "class": "moscap", "reason": "held for the test"})


class SubstrateTest(unittest.TestCase):
    """The chip's p-substrate stays at VSS: no selection switch reaches it (spec/structure-map.md)."""

    @classmethod
    def setUpClass(cls):
        cls.built = {int(code): cell for code, cell in MOSCAP_GEOMETRY["cells"].items() if cell["status"] == "built"}

    def classes(self, code):
        entry = INTERFACE["codes"][str(code)]
        return entry, INTERFACE["classes"][entry["class"]]

    def test_a_vss_role_is_never_a_bus_terminal(self):
        for name, cls in INTERFACE["classes"].items():
            self.assertEqual(set(cls.get("vss_roles", ())) & {t["role"] for t in cls["terminals"]}, set(), name)

    def test_the_twelve_p_substrate_landings_are_exactly_the_roles_tied_to_vss(self):
        tied = {f"s{code}_{role.lower()}" for code in self.built for role in self.classes(code)[1].get("vss_roles", ())}
        self.assertEqual(tied, set(MOSCAP_GEOMETRY["bank"]["substrate_landings"]))
        self.assertEqual(tied, {"s417_sdb", "s421_sdb", "s423_sdb"}
                         | {f"s{code}_b" for code in (424, 425, 426, 436, 437, 438, 442, 443, 444)})

    def test_an_n_channel_body_is_tied_to_vss_and_a_p_channel_body_is_a_bus_terminal(self):
        for code, cell in self.built.items():
            with self.subTest(code=code):
                entry, cls = self.classes(code)
                n_channel = cell["device"].startswith("nfet")
                self.assertEqual(bool(cls.get("vss_roles")), n_channel, entry["class"])
                # The measured cell terminals are the bus pins plus the roles tied to VSS.
                roles = {pin.split("_")[1].upper() for pin in cell["pins"]}
                self.assertEqual(roles, {t["role"] for t in cls["terminals"]} | set(cls.get("vss_roles", ())))

    def test_the_strapped_n_channel_plates_expose_only_their_gate(self):
        for code in (417, 421, 423):
            self.assertEqual(INTERFACE["codes"][str(code)]["pins"], {str(code): [f"F1_{code:03d}"]})

    def test_the_n_channel_overlap_cells_have_no_pair_3(self):
        for code in (424, 425, 426, 436, 437, 438, 442, 443, 444):
            self.assertEqual(INTERFACE["codes"][str(code)]["pins"], {str(code): [f"F1_{code:03d}", f"F2_{code:03d}"]})

    def test_the_seven_isolated_n_well_bodies_keep_pair_3(self):
        for code in (422, 427, 428, 429, 439, 440, 441):
            self.assertEqual(INTERFACE["codes"][str(code)]["pins"], {str(code): [f"F1_{code:03d}", f"F2_{code:03d}", f"F3_{code:03d}"]})

    def test_the_strapped_p_channel_plate_keeps_its_own_well_on_pair_2(self):
        self.assertEqual(INTERFACE["codes"]["418"]["pins"], {"418": ["F1_418", "F2_418"]})
        self.assertEqual(INTERFACE["classes"][INTERFACE["codes"]["418"]["class"]].get("vss_roles"), None)


class ArraySubstrateTest(unittest.TestCase):
    """An array n-channel body is the chip's p-substrate: its bank ties every body to one VSS pad and brings
    out no body terminal, so the contract holds that role at VSS instead of on pair 4 (issue #133). Which codes
    are tied is read from the banks' own artifacts, `design/array-banks/interface.json` and the `array_*.spice`
    references, never from a list of codes."""

    @classmethod
    def setUpClass(cls):
        cls.banks, cls.tied, cls.roles = {}, {}, {}
        for family, bank in ARRAY_INTERFACE["banks"].items():
            lines = (ARRAYS / bank["reference"]).read_text().splitlines()
            header = next(line for line in lines if line.startswith(".SUBCKT")).split()
            ports = header[2:]
            cls.banks[family] = dict(bank, ports=ports, instances=[line.split() for line in lines if line.startswith("Xc")])
            for cell in bank["cells"].values():
                cls.tied[cell["code"]] = "VSS" in ports
                cls.roles[cell["code"]] = {p.split("_", 1)[1] for p in ports if p.startswith(f"c{cell['code']:03d}_")}

    def codes(self, tied):
        """The codes whose bank body is (`tied`) or is not the one VSS pad."""
        return {code for code, is_tied in self.tied.items() if is_tied == tied}

    def built_codes(self, worksheet):
        """The built codes the structure map lists under `worksheet`."""
        return {code for code, fields in bus_interface.map_rows().items()
                if fields[1].split("!")[0] == worksheet and INTERFACE["codes"][str(code)]["status"] == "built"}

    def test_the_banks_hold_exactly_the_built_array_fet_codes(self):
        built = self.built_codes("FETModules")
        self.assertEqual(built, set(self.tied))
        self.assertEqual((len(built), len(self.codes(True)), len(self.codes(False))), (304, 176, 128))

    def test_a_substrate_bank_has_one_vss_port_no_body_ports_and_only_n_channel_devices(self):
        for family, bank in self.banks.items():
            with self.subTest(family=family):
                codes = {cell["code"] for cell in bank["cells"].values()}
                tied = "VSS" in bank["ports"]
                self.assertEqual(tied, bank["body"] == "VSS")
                self.assertEqual(bank["ports"].count("VSS"), 1 if tied else 0)
                self.assertEqual([p for p in bank["ports"] if p.endswith("_B")], [] if tied else sorted(f"c{c:03d}_B" for c in codes))
                self.assertEqual("VSS" in bank["pins"], tied)
                n_channel = {cell["code"] for cell in bank["cells"].values() if cell["model"].startswith("nfet")}
                self.assertEqual(n_channel, codes if tied else set())

    def test_every_instance_body_is_the_bank_vss_port_or_the_code_s_own_well_tie(self):
        for family, bank in self.banks.items():
            tied = "VSS" in bank["ports"]
            self.assertEqual(len(bank["instances"]), len(bank["cells"]), family)
            for instance in bank["instances"]:
                code = int(instance[0][2:])
                drain, gate, source, body = instance[1:5]
                self.assertEqual((drain, gate, source), (f"c{code:03d}_D", f"c{code:03d}_G", f"c{code:03d}_S"))
                self.assertEqual(body, "VSS" if tied else f"c{code:03d}_B")
                self.assertIn(body, bank["ports"])

    def test_the_contract_ties_exactly_the_bodies_the_banks_tie(self):
        for code, tied in sorted(self.tied.items()):
            with self.subTest(code=code):
                entry = INTERFACE["codes"][str(code)]
                cls = INTERFACE["classes"][entry["class"]]
                self.assertEqual(bool(cls.get("vss_roles")), tied, entry["class"])
                # A tied body leaves no per-code port: the bank's ports for the code are its bus terminals alone.
                self.assertEqual(self.roles[code], {t["role"] for t in cls["terminals"]})
                self.assertEqual(entry["pins"], {str(code): [f"{t['bus']}_{code:03d}" for t in cls["terminals"]]})

    def test_pair_4_stays_on_the_p_channel_arrays_and_the_isolated_fets(self):
        f4 = {int(code) for code, entry in INTERFACE["codes"].items()
              if f"F4_{int(code):03d}" in entry.get("pins", {}).get(code, [])}
        self.assertEqual(f4 & self.codes(True), set())
        self.assertEqual(f4 & self.codes(False), self.codes(False))
        isofets = self.built_codes("ISOFETs")
        self.assertEqual((len(isofets), isofets <= f4), (16, True))
        self.assertEqual({code for code in isofets if INTERFACE["codes"][str(code)]["class"] != "fet"}, set())
        self.assertEqual({int(code) for code, entry in INTERFACE["codes"].items() if entry.get("class") == "fet_substrate"},
                         self.codes(True))


class MoscapSocketTest(unittest.TestCase):
    """`design/moscap/moscap_bank.socket.json` is the bank's landings under their contract names."""

    @classmethod
    def setUpClass(cls):
        cls.bank = MOSCAP_GEOMETRY["bank"]
        cls.socket = json.loads((MOSCAP / "moscap_bank.socket.json").read_text())
        cls.pins = {pin["name"]: pin for pin in cls.socket["pins"]}

    @staticmethod
    def label(name):
        """The stream label a socket name translates: the bank's one `sub` node for VSS,
        else `s<code>_<role>` with the role the contract's class gives that bus."""
        if name == "VSS":
            return "sub"
        bus, address = name.split("_")
        terminals = INTERFACE["classes"][INTERFACE["codes"][address]["class"]]["terminals"]
        return f"s{int(address)}_{next(t['role'] for t in terminals if t['bus'] == bus).lower()}"

    def test_every_built_moscap_code_is_pinned_by_its_contract_pins(self):
        contract = {pin for code in range(417, 445) for pins in INTERFACE["codes"][str(code)].get("pins", {}).values() for pin in pins}
        self.assertEqual(set(self.pins) - {"VSS"}, contract)
        self.assertEqual(len(contract), 44)

    def test_the_socket_pins_sit_on_the_measured_landings_on_the_metal3_pin_layer(self):
        self.assertEqual((self.socket["schema"], self.socket["name"]), ("klt.socket/1", "moscap_bank"))
        self.assertEqual(self.socket["outline"], dict(zip(("x0", "y0", "x1", "y1"), self.bank["outline_um"], strict=True)))
        self.assertEqual({self.label(name) for name in self.pins}, set(self.bank["pins_nm"]))
        self.assertEqual(len(self.pins), 45)
        for name, pin in self.pins.items():
            x, y = self.bank["pins_nm"][self.label(name)]
            # The bank lands every pin on Metal3 (the contract's trunk layer), labels on 42/10.
            self.assertEqual((pin["layer"], pin["x"], pin["y"]), ([42, 10], x / 1000, y / 1000), name)


if __name__ == "__main__":
    unittest.main()
