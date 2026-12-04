"""The oscillator and Kelvin routing stages on the committed pad-control stream."""

import gzip
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

import klayout.db as db

FLOW = Path(__file__).resolve().parents[1] / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
from assemble import digest
from fixture_routes import STAGES, UNROUTED, check_parent, install, router_input, selected
from kelvin_probe import BANK, CODES, PORTS, four_terminal_sites, verify_bank
from place_specimens import blockages
from prepare_carrier import section
from probe_carrier import RING, ring_supplies
from route_attempt import attempt_input, findings
from route_faults import FAULTS

CARRIER = FLOW / "device-carrier"
PADS = FLOW / "pad-control-routing"
JOINT = "oscillators-and-kelvin"
# Stage: (record folder, routed nets, fixed nets on its stream).
RECORDS = {"oscillators": ("oscillator-routing", 18, 277), JOINT: ("meander-routing", 62, 321)}
# Streams and parents recorded before the base was rebuilt with the
# isolated-return oscillator bank and the parent's 9,082 blockages.
SUPERSEDED = {
    "56d708461ff4df83b9b1a3e2b39113f1cedde92243889e74976d857e2aeb6e4e",
    "60fb2d7e288aa49ef2ea7d761c489d76a6491fa1d4aab1a08a216c45b110c12f",
    "af8df737069c77060be80b39279116daf7ab4b78ae6bd70bb8ea9f3149d0f2e4",
    "c18d83d506702d97c722a2ee766e2126f477f8fc0241932cd94588ae08a7ab59",
    "76cdf42f245a2c4bc55411e610ee25c27d3a1d0cdf924a00eade095a025cb55b",
    "04728155c3eadc81784c0184f9e24e7da7c5e3a0c5e619f53970bd2d66c9f0fd",
    "819175173b1855354c804f8b4f9f87b6437aee45895ec6d06af1ef8676b46434",
    "cc8c4e1669ccdd0f9d0e40f82e1dd3fea68fd3cb70c692d5f8be76cbcac48e65",
}
SEGMENT = re.compile(
    r"(?:ROUTED|NEW) (Metal\d) \( (\d+) (\d+)(?: \d+)? \) \( (\S+) (\S+)(?: \d+)? \)"
)
RING_CODES = (482, 483, 484, 487, 994, 995, 996, 999)


def record(folder, name):
    return json.loads((FLOW / folder / name).read_text())


def stage_routes(folder):
    with gzip.open(FLOW / folder / "routes.def.gz", "rt") as f:
        return section(f.read(), "NETS")


def pad_control_nets():
    """The NETS of the committed pad-control DEF, rebuilt from the stages before it."""
    with gzip.open(CARRIER / "input.def.gz", "rt") as f:
        nets = section(f.read(), "NETS")
    receiver = section((CARRIER / "receiver-routes.def").read_text(), "NETS")
    for name, entry in receiver.items():
        nets[name] = entry.replace("+ ROUTED ", "+ FIXED ", 1)
    install(nets, stage_routes("pad-control-routing"))
    return nets


def metal2_wires(entry):
    """Metal2 centre lines of one routed net as boxes in nanometres."""
    wires = db.Region()
    for metal, x1, y1, x2, y2 in SEGMENT.findall(entry):
        if metal == "Metal2":
            ax, ay = int(x1), int(y1)
            bx, by = int(ax if x2 == "*" else x2), int(ay if y2 == "*" else y2)
            box = db.Box(min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
            wires.insert(box.enlarged(280, 280))
    return wires.transformed(db.ICplxTrans(0.5))


class OscillatorAndKelvinRoutes(unittest.TestCase):
    def test_both_streams_replay_on_the_committed_pad_control_stage(self):
        parent = record("pad-control-routing", "routing.json")
        before = record("pad-control-routing", "interfaces.json")
        image = record("pad-control-routing", "route.json")["router_image"]
        for stage, (folder, routed, total) in RECORDS.items():
            with self.subTest(stage=stage):
                self.assertEqual(STAGES[stage][0], PADS / "routing.json")
                nets = pad_control_nets()
                old = dict(nets)
                added = install(nets, stage_routes(folder), stage)
                self.assertEqual(len(added), routed)
                self.assertTrue(all(old[n] == v for n, v in nets.items() if n not in added))
                self.assertFalse(set(added) & UNROUTED.get(stage, set()))
                result = record(folder, "routing.json")
                route = record(folder, "route.json")
                report = record(folder, "interfaces.json")
                self.assertEqual(result["parent_gds_sha256"], parent["gds_sha256"])
                self.assertEqual(result["parent_def_sha256"], parent["def_sha256"])
                self.assertEqual(route["parent_def_sha256"], parent["def_sha256"])
                self.assertEqual(result["routes_sha256"], digest(FLOW / folder / "routes.def.gz"))
                self.assertEqual(route["routes_sha256"], result["routes_sha256"])
                self.assertEqual(route["router_image"], image)
                self.assertEqual(
                    (route["routed_nets"], route["fixed_nets_kept"], route["router_drc_findings"]),
                    (routed, 259, 0),
                )
                self.assertEqual((route["blockages"], result["blockages"]), (9082, 9082))
                self.assertEqual(set(result["added_metal_inside_blockages"].values()), {0})
                self.assertEqual(
                    (result["new_fixed_nets"], result["total_fixed_nets"]), (routed, total)
                )
                self.assertEqual(result["total_signal_nets"], 1638)
                self.assertEqual(result["gds_sha256"], report["gds_sha256"])
                self.assertEqual(report["signal_nets_physically_connected"], total)
                self.assertEqual((report["signal_nets"], report["placed_instances"]), (1638, 1490))
                for key in ("parent_gds_sha256", "parent_def_sha256", "gds_sha256", "def_sha256"):
                    self.assertNotIn(result[key], SUPERSEDED)
                # The probe repeats every check of the pad-control stage on this stream.
                changed = {
                    "gds_sha256",
                    "signal_nets_physically_connected",
                    "oscillator_supply",
                    "kelvin_meanders",
                }
                self.assertEqual(
                    {k: v for k, v in report.items() if k not in changed},
                    {k: v for k, v in before.items() if k not in changed},
                )
                self.assertEqual(
                    (report["specimen_contacts"], report["specimen_bias_contacts"]), (1287, 12)
                )
                self.assertEqual(
                    report["oscillator_return"]["substrate_paths"],
                    {"package_nets": [], "grounded_specimen_contacts": []},
                )
                self.assertIn("VSS", report["oscillator_return"]["without_isolation_wells"]["package_nets"])
                self.assertEqual(
                    report["oscillator_supply"],
                    {
                        "oscillator_addresses": list(RING_CODES),
                        "terminals": {"ring_vro": 9, "ring_vss": 9},
                        "distinct_conductors": 2,
                    },
                )
        kelvin = record("meander-routing", "interfaces.json")["kelvin_meanders"]
        self.assertEqual(
            kelvin,
            {
                "intrinsic_four_terminal_conductors": 12,
                "distinct_port_windows": 48,
                "independently_routed_ports": 44,
                "sites_with_four_separate_conductors": 11,
                "unrouted_sites": [481],
            },
        )
        self.assertNotIn("kelvin_meanders", record("oscillator-routing", "interfaces.json"))

    def test_each_stage_selects_its_own_nets_over_the_fixed_ones(self):
        nets = pad_control_nets()
        fixed = {n for n, e in nets.items() if "+ FIXED " in e}
        self.assertEqual(len(fixed), 259)
        ring = selected(nets, "oscillators").keys() - fixed
        self.assertEqual(
            ring,
            {"ring_vro", "ring_vss"}
            | {f"{bus}[{i}]" for bus in ("ring_enable", "ro_clk") for i in range(8)},
        )
        joint = selected(nets, JOINT).keys() - fixed
        self.assertEqual(joint - ring, set(PORTS) - UNROUTED[JOINT])
        self.assertEqual(UNROUTED[JOINT], {n for n, code in PORTS.items() if code == 481})
        self.assertEqual(len(section(router_input_text(nets, JOINT), "NETS")), 321)
        # A route on a net the stage leaves open is not installed.
        routes = stage_routes("meander-routing")
        name = "F1_481"
        routes[name] = nets[name] + "\n      + ROUTED Metal2 ( 0 0 ) ( 100 * )"
        with self.assertRaisesRegex(ValueError, "differs from the selected"):
            install(pad_control_nets(), routes, JOINT)
        with self.assertRaisesRegex(ValueError, "differs from the selected"):
            install(pad_control_nets(), stage_routes("oscillator-routing"), JOINT)

    def test_a_stale_parent_def_or_gds_is_refused(self):
        committed = record("pad-control-routing", "routing.json")
        for stage in RECORDS:
            pins = json.loads(STAGES[stage][0].read_text())
            self.assertEqual(
                (pins["def_sha256"], pins["gds_sha256"]),
                (committed["def_sha256"], committed["gds_sha256"]),
            )
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            stale = here / "stale"
            # The receiver stream is the parent of the stage before, not of these.
            stale.write_bytes((CARRIER / "receiver-routes.def").read_bytes())
            for stage in RECORDS:
                with self.subTest(stage=stage):
                    with self.assertRaisesRegex(ValueError, "Stale parent DEF"):
                        check_parent(stale, record=STAGES[stage][0])
            current = here / "current"
            current.write_text("pad-control stream\n")
            pinned = here / "routing.json"
            pinned.write_text(
                json.dumps({"def_sha256": digest(current), "gds_sha256": digest(current)})
            )
            check_parent(current, current, pinned)
            with self.assertRaisesRegex(ValueError, "Stale parent GDS"):
                check_parent(current, stale, pinned)
            # A record that still pins a superseded stream refuses the current one.
            for old_def, old_gds in (
                ("c18d83d506702d97c722a2ee766e2126f477f8fc0241932cd94588ae08a7ab59",
                 "af8df737069c77060be80b39279116daf7ab4b78ae6bd70bb8ea9f3149d0f2e4"),
                ("60fb2d7e288aa49ef2ea7d761c489d76a6491fa1d4aab1a08a216c45b110c12f",
                 "56d708461ff4df83b9b1a3e2b39113f1cedde92243889e74976d857e2aeb6e4e"),
            ):
                self.assertIn(old_def, SUPERSEDED)
                pinned.write_text(json.dumps({"def_sha256": old_def, "gds_sha256": old_gds}))
                with self.assertRaisesRegex(ValueError, "Stale parent DEF"):
                    check_parent(current, current, pinned)

    def test_new_wires_clear_every_blockage_of_the_committed_input(self):
        with gzip.open(CARRIER / "input.def.gz", "rt") as f:
            count, blocked = blockages(f.read())
        self.assertEqual(count, 9082)
        widths = {"Metal1": 460, "Metal2": 560, "Metal3": 560, "Metal4": 560, "Metal5": 880}
        for folder, routed, _ in RECORDS.values():
            fresh = "\n".join(
                e for e in stage_routes(folder).values() if " + ROUTED " in e
            )
            self.assertEqual(fresh.count(" + ROUTED "), routed)
            wires = {metal: db.Region() for metal in widths}
            for metal, x1, y1, x2, y2 in SEGMENT.findall(fresh):
                start = db.Point(int(x1), int(y1))
                end = db.Point(int(x1 if x2 == "*" else x2), int(y1 if y2 == "*" else y2))
                half = widths[metal] // 2
                wires[metal].insert(db.Path([start, end], 2 * half, half, half).polygon())
            for metal, drawn in wires.items():
                with self.subTest(folder=folder, metal=metal):
                    self.assertTrue((drawn & blocked[metal]).is_empty())

    def test_site_481_stays_open_on_a_recorded_router_finding(self):
        attempt = record("meander-routing", "site-481.json")
        parent = record("pad-control-routing", "routing.json")
        self.assertEqual(attempt["parent_def_sha256"], parent["def_sha256"])
        self.assertEqual(set(attempt["nets"]), UNROUTED[JOINT])
        self.assertEqual((attempt["blockages"], attempt["fixed_nets_kept"]), (9082, 259))
        self.assertEqual(attempt["router_drc_findings"], len(attempt["findings"]))
        self.assertGreater(attempt["router_drc_findings"], 0)
        for finding in attempt["findings"]:
            self.assertEqual(finding["type"], "Short")
            self.assertTrue(set(finding["nets"]) & UNROUTED[JOINT])
            self.assertLessEqual(set(finding["nets"]) - UNROUTED[JOINT], {"VSS"})
        # The stream leaves exactly those four nets open at the bank.
        nets = pad_control_nets()
        install(nets, stage_routes("meander-routing"), JOINT)
        open_ports = {n for n in PORTS if "+ FIXED " not in nets[n]}
        self.assertEqual(open_ports, UNROUTED[JOINT])
        text = (
            "NETS 3 ;\n    - ro_read ( a Z ) ( b A ) + USE SIGNAL\n"
            "      + FIXED Metal2 ( 0 0 ) ( 100 * ) ;\n"
            "    - F1_481 ( s F1_481 ) ( d F1_481 ) + USE SIGNAL ;\n"
            "    - F1_480 ( s F1_480 ) ( d F1_480 ) + USE SIGNAL ;\nEND NETS\n"
        )
        with self.assertRaisesRegex(ValueError, "missing from the parent"):
            attempt_input(text, JOINT)
        report = (
            "violation type: Short\n\tsrcs: net:VSS net:S2_481\n"
            "\tbbox = (1659.7200, 4554.7600) - (1664.7200, 4555.0400) on Layer Metal4\n"
        )
        self.assertEqual(
            findings(report),
            [{"type": "Short", "nets": ["S2_481", "VSS"], "obstructions": 0,
              "layer": "Metal4", "box_um": [1659.72, 4554.76, 1664.72, 4555.04]}],
        )
        self.assertEqual(findings(""), [])
        with self.assertRaisesRegex(ValueError, "Unreadable"):
            findings("violation type: Short\n\tsrcs: net:S2_481\n")

    def test_keepouts_and_the_vss_strap_close_every_metal_at_site_481(self):
        with gzip.open(CARRIER / "input.def.gz", "rt") as f:
            _, blocked = blockages(f.read())
        # In micrometres: the top edge of selector bank 30, where its pins end,
        # and the east edge of the VSS Metal4 strap named in the router finding.
        top, strap, north = 4555.0, 1664.72, 4615.0
        strap_finding = [
            f for f in record("meander-routing", "site-481.json")["findings"] if "VSS" in f["nets"]
        ]
        self.assertEqual([f["layer"] for f in strap_finding], ["Metal4"])
        self.assertEqual(strap_finding[0]["box_um"][2], strap)
        # A wire centre keeps 0.28 µm spacing and half its 0.28 µm width from the strap.
        beside_strap = round(strap + 0.28 + 0.14, 2)

        def reach(metal, x, west):
            """Box a minimum-width wire centre can reach from a pin, north of the bank."""
            window = db.Box(*(round(v * 2000) for v in (west, top, 1700.0, north)))
            free = (db.Region(window) - blocked[metal].sized(280)).merged()
            start = db.Point(round(x * 2000), round((top + 0.5) * 2000))
            (found,) = [p.bbox() for p in free.each() if p.inside(start)]
            return [v / 2000 for v in (found.left, found.bottom, found.right, found.top)]

        for metal in ("Metal1", "Metal2", "Metal3", "Metal4", "Metal5"):
            with self.subTest(metal=metal):
                left, _, right, upper = reach(metal, 1669.2, beside_strap)
                # The pocket ends 2 µm above the pins and within 2.5 µm of them.
                self.assertLess(upper, top + 2.0)
                self.assertLess(right, 1672.0)
                if metal == "Metal4":
                    self.assertEqual(left, beside_strap)
                else:
                    self.assertGreater(left, 1667.0)
        # The same measurement finds the way out that site 480 was routed through.
        self.assertEqual(reach("Metal3", 1654.2, 1640.0)[3], north)
        self.assertLess(reach("Metal2", 1654.2, 1640.0)[3], top + 2.0)

    def test_fault_controls_sit_on_the_committed_routes(self):
        routes = stage_routes("meander-routing")
        wire = {name: metal2_wires(routes[name]) for name in ("F1_465", "S1_465", "ring_vro", "ring_vss")}
        for fault, nets in (
            ("open-kelvin", ("F1_465",)),
            ("bridge-kelvin", ("F1_465", "S1_465")),
            ("bridge-supplies", ("ring_vro", "ring_vss")),
        ):
            with self.subTest(fault=fault):
                kind, box, count = FAULTS[fault]
                area = db.Region(db.Box(*box))
                self.assertEqual(count, len(nets))
                for name in nets:
                    self.assertFalse((wire[name] & area).is_empty())
                if kind == "cut":
                    # The cut spans the full 0.28 µm wire.
                    self.assertEqual((wire[nets[0]] & area).area(), 280 * area.bbox().height())
        controls = record("meander-routing", "fault-controls.json")
        self.assertEqual(controls["source_gds_sha256"], record("meander-routing", "routing.json")["gds_sha256"])
        self.assertEqual(set(controls["faults"]), set(FAULTS) | {"open-pad-control"})
        refused = {name: entry["probe_refusal"] for name, entry in controls["faults"].items()}
        self.assertEqual(refused["open-kelvin"], "Open fixed carrier signal F1_465")
        # Each bridge puts a contact of the other net on a selector contact's conductor.
        self.assertRegex(refused["bridge-kelvin"], r"sw_bank_29\.F1_465 expects .* found .*S1_465")
        self.assertRegex(
            refused["bridge-supplies"], r"sw_bank_30\.F1_482 expects .* found .*sw_bank_30\.F2_482"
        )
        self.assertEqual(refused["open-pad-control"], "Open fixed carrier signal static_pad1016_A")


def router_input_text(nets, stage):
    body = "".join(f"    - {entry} ;\n" for entry in nets.values())
    return router_input(f"NETS {len(nets)} ;\n{body}END NETS\n", stage)


class KelvinSites(unittest.TestCase):
    def test_four_separate_conductors_are_required_at_each_routed_site(self):
        components = {name: {index} for index, name in enumerate(sorted(PORTS))}
        self.assertEqual(four_terminal_sites(set(PORTS), components), 12)
        eleven = {n for n, code in PORTS.items() if code != 481}
        self.assertEqual(four_terminal_sites(eleven, components), 11)
        self.assertEqual(four_terminal_sites(set(), components), 0)
        # A force wire joined to its sense wire ahead of the specimen.
        bridged = components | {"S1_465": components["F1_465"]}
        with self.assertRaisesRegex(ValueError, "S1_465 is joined to F1_465"):
            four_terminal_sites(set(PORTS), bridged)
        with self.assertRaisesRegex(ValueError, "Open Kelvin connection F2_471"):
            four_terminal_sites(set(PORTS), components | {"F2_471": {900, 901}})
        with self.assertRaisesRegex(ValueError, "specimen 481 has an unrouted terminal"):
            four_terminal_sites(eleven | {"F1_481"}, components)

    def test_supply_and_return_are_two_conductors(self):
        interface = {
            "addressing": {"bank_shift": 4},
            "codes": {
                str(low): {"class": "ro", "pins": {str(low): [], str(low + 512): []}}
                for low in RING_CODES[:4]
            }
            | {"465": {"class": "kelvin", "pins": {"465": []}}},
        }
        signals = {
            name: [(RING, contact)]
            + [(f"sw_bank_{code >> 4:02d}", f"{force}_{code}") for code in RING_CODES]
            for name, contact, force in (("ring_vro", "vro", "F1"), ("ring_vss", "vss", "F2"))
        }
        fixed = set(signals)
        groups = {"ring_vro": {1}, "ring_vss": {2}}
        self.assertEqual(
            ring_supplies(interface, signals, fixed, groups),
            {
                "oscillator_addresses": list(RING_CODES),
                "terminals": {"ring_vro": 9, "ring_vss": 9},
                "distinct_conductors": 2,
            },
        )
        self.assertIsNone(ring_supplies(interface, signals, set(), groups))
        with self.assertRaisesRegex(ValueError, "ring_vro is joined to its return ring_vss"):
            ring_supplies(interface, signals, fixed, {"ring_vro": {1}, "ring_vss": {1}})
        with self.assertRaisesRegex(ValueError, "Open oscillator supply ring_vss"):
            ring_supplies(interface, signals, fixed, {"ring_vro": {1}, "ring_vss": {2, 3}})
        with self.assertRaisesRegex(ValueError, "Open oscillator supply ring_vss"):
            ring_supplies(interface, signals, {"ring_vro"}, groups)
        moved = signals | {"ring_vss": signals["ring_vss"][:-1] + [("sw_bank_62", "F1_999")]}
        with self.assertRaisesRegex(ValueError, "ring_vss misses a declared terminal"):
            ring_supplies(interface, moved, fixed, groups)

    def test_bank_keeps_twelve_intrinsic_conductors_and_48_port_windows(self):
        layout = db.Layout()
        layout.dbu = 0.001
        top = layout.create_cell("chip_top")
        master = layout.create_cell(BANK)
        metal = layout.layer(36, 0)
        labels = layout.layer(36, 10)
        lef = [f"MACRO {BANK}"]
        for row, code in enumerate(CODES):
            y = row * 10000
            master.shapes(metal).insert(db.Box(0, y, 7000, y + 1000))
            for column, role in enumerate(("F1", "S1", "F2", "S2")):
                name = f"{role}_{code}"
                x = column * 2000
                master.shapes(labels).insert(db.Text(name, db.Trans(x + 500, y + 500)))
                lef.extend([f"  PIN {name}", "    PORT", "      LAYER Metal2 ;",
                            f"      RECT {x/1000} {y/1000} {x/1000+1} {y/1000+1} ;",
                            "    END", f"  END {name}"])
        lef.append(f"END {BANK}")
        bank = top.insert(db.CellInstArray(master.cell_index(), db.Trans(200, 900)))
        with tempfile.TemporaryDirectory() as tmp:
            lefs = Path(tmp)
            (lefs / (BANK + ".lef")).write_text("\n".join(lef))
            ports = verify_bank(layout, bank, lefs)
            self.assertEqual(ports.merged().count(), 48)
            master.shapes(metal).insert(db.Box(0, 0, 200, 11000))
            with self.assertRaisesRegex(ValueError, "Intrinsic Kelvin conductors"):
                verify_bank(layout, bank, lefs)


if __name__ == "__main__":
    unittest.main()
