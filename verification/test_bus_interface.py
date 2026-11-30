"""The analog selection bus interface (issue #90, PR 1): the contract in
layout/selection/bus-interface.json replays from the spec, agrees with the
ratified pad order, the structure map and the selector RTL, and its
connectivity probe accepts the contract topology and rejects a shorted
force/sense branch."""

import os
import re
import tempfile
import unittest
from pathlib import Path

from layout.selection import bus_interface, probe

ROOT = Path(__file__).resolve().parents[1]
INTERFACE = bus_interface.load()
BUSES = {bus["name"]: bus for bus in INTERFACE["buses"]}
CONNECTED = bus_interface.connected_addresses(INTERFACE)


class ReplayTest(unittest.TestCase):
    def test_json_replays_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as scratch:
            target = Path(scratch) / "bus-interface.json"
            bus_interface.main(["-o", str(target)])
            self.assertEqual(target.read_bytes(), bus_interface.JSON.read_bytes())
        self.assertEqual(bus_interface.main(["--check"]), 0)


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
        rows = {}
        for line in (ROOT / "spec/structure-map.md").read_text().splitlines():
            fields = [field.strip() for field in line.strip("|").split("|")]
            if len(fields) == 7 and fields[0].isdigit():
                rows[int(fields[0])] = fields
        return rows

    def test_every_map_code_is_covered_with_the_map_status(self):
        rows = self.map_rows()
        self.assertEqual(set(rows), set(range(1, 494)))
        codes = INTERFACE["codes"]
        for code, fields in rows.items():
            with self.subTest(code=code):
                entry = codes[str(code)]
                dropped = fields[-1].startswith(("Dropped", "Cut"))
                self.assertIn(entry["status"], ("dropped", "cut") if dropped else ("built", "cut"))
                if dropped:
                    self.assertEqual(entry.get("pins", {}), {}, "a reserved code has no pins")
                else:
                    self.assertIn(str(code), entry["pins"], "a built code has its primary address")
                worksheet = fields[1].split("!")[0]
                self.assertIn(worksheet, INTERFACE["classes"][entry["class"]]["worksheets"], f"code {code} class")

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
        replicas = {code for code in range(456, 464) if code in supported} | (ring & supported)
        self.assertEqual(CONNECTED, supported | {code + 512 for code in replicas})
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


if __name__ == "__main__":
    unittest.main()
