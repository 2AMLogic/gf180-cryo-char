"""The passive-bank routing stage on the committed oscillator and Kelvin stream."""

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
from fixture_routes import PASSIVE_BANKS, PIN, STAGES, check_parent, install, selected
from place_specimens import blockages
from prepare_carrier import section
from route_faults import EVERY_FAULT, FAULTS, PASSIVE_FAULTS

CARRIER = FLOW / "device-carrier"
JOINT = "oscillators-and-kelvin"
STAGE = "passives"
# The stream, parent and route archive recorded before the placement opened the
# escapes of Kelvin site 481 and every stage after it was rebuilt.
SUPERSEDED = {
    "parent_gds_sha256": "819175173b1855354c804f8b4f9f87b6437aee45895ec6d06af1ef8676b46434",
    "parent_def_sha256": "cc8c4e1669ccdd0f9d0e40f82e1dd3fea68fd3cb70c692d5f8be76cbcac48e65",
    "gds_sha256": "353bcb3c89fff31dc5dd75125494b42adae0d1fb4cc0177942c29d18ae479b56",
    "def_sha256": "e7d0894c53f78bdbc4fee560b3780817ca075f9f9838169d0a5975a18b0c6f1c",
    "routes_sha256": "1d4598ae550cddb287a0440d1dfa7078f06af5bcf610b3e3a67021eae6f53b58",
}
SEGMENT = re.compile(
    r"(?:FIXED|ROUTED|NEW) (Metal\d) \( (\d+) (\d+)(?: \d+)? \) \( (\S+) (\S+)(?: \d+)? \)"
)
# Default routing widths in the DEF's half-nanometres.
WIDTHS = {"Metal1": 460, "Metal2": 560, "Metal3": 560, "Metal4": 560, "Metal5": 880}


def record(folder, name):
    return json.loads((FLOW / folder / name).read_text())


def stage_routes(folder):
    with gzip.open(FLOW / folder / "routes.def.gz", "rt") as f:
        return section(f.read(), "NETS")


def joint_nets():
    """The NETS of the committed joint DEF, rebuilt from the stages before this one."""
    with gzip.open(CARRIER / "input.def.gz", "rt") as f:
        nets = section(f.read(), "NETS")
    receiver = section((CARRIER / "receiver-routes.def").read_text(), "NETS")
    for name, entry in receiver.items():
        nets[name] = entry.replace("+ ROUTED ", "+ FIXED ", 1)
    install(nets, stage_routes("pad-control-routing"))
    install(nets, stage_routes("meander-routing"), JOINT)
    return nets


def wires(entries):
    """Centre-line wires of routed NETS entries by metal, in DEF units."""
    drawn = {metal: db.Region() for metal in WIDTHS}
    for metal, x1, y1, x2, y2 in SEGMENT.findall("\n".join(entries)):
        start = db.Point(int(x1), int(y1))
        end = db.Point(int(x1 if x2 == "*" else x2), int(y1 if y2 == "*" else y2))
        half = WIDTHS[metal] // 2
        drawn[metal].insert(db.Path([start, end], 2 * half, half, half).polygon())
    return drawn


def metal2_nm(entry):
    return wires([entry])["Metal2"].transformed(db.ICplxTrans(0.5))


class PassiveRoutes(unittest.TestCase):
    def test_stream_replays_on_the_committed_joint_stage(self):
        parent = record("meander-routing", "routing.json")
        before = record("meander-routing", "interfaces.json")
        self.assertEqual(STAGES[STAGE][0], FLOW / "meander-routing/routing.json")
        nets = joint_nets()
        old = dict(nets)
        self.assertEqual(sum("+ FIXED " in e for e in old.values()), 325)
        added = install(nets, stage_routes("passive-routing"), STAGE)
        self.assertEqual(len(added), 103)
        self.assertTrue(all(old[n] == v for n, v in nets.items() if n not in added))
        self.assertTrue(all("+ FIXED " not in old[n] and "+ FIXED " in nets[n] for n in added))
        banks = [
            {cell for cell, _ in PIN.findall(old[n].split(" + USE ")[0])} & set(PASSIVE_BANKS)
            for n in added
        ]
        self.assertTrue(all(len(found) == 1 for found in banks))
        self.assertEqual(
            {bank: sum(found == {bank} for found in banks) for bank in PASSIVE_BANKS},
            {"dut_moscap_bank": 33, "dut_pres_bank": 64, "dut_area_diode_bank": 6},
        )
        result = record("passive-routing", "routing.json")
        route = record("passive-routing", "route.json")
        report = record("passive-routing", "interfaces.json")
        self.assertEqual(result["parent_gds_sha256"], parent["gds_sha256"])
        self.assertEqual(result["parent_def_sha256"], parent["def_sha256"])
        self.assertEqual(route["parent_def_sha256"], parent["def_sha256"])
        self.assertEqual(result["routes_sha256"], digest(FLOW / "passive-routing/routes.def.gz"))
        self.assertEqual(route["routes_sha256"], result["routes_sha256"])
        self.assertEqual(route["router_image"], record("meander-routing", "route.json")["router_image"])
        self.assertEqual(
            (route["routed_nets"], route["fixed_nets_kept"], route["router_drc_findings"]),
            (103, 325, 0),
        )
        # The router saw the parent's 6,262 keepouts and the fixed routes' own metal.
        self.assertEqual(result["blockages"], 6262)
        self.assertGreater(route["fixed_route_blockages"], 0)
        self.assertEqual(route["blockages"], 6262 + route["fixed_route_blockages"])
        self.assertEqual(set(result["added_metal_inside_blockages"].values()), {0})
        self.assertEqual((result["new_fixed_nets"], result["total_fixed_nets"]), (103, 428))
        self.assertEqual(result["total_signal_nets"], 1638)
        self.assertEqual(result["gds_sha256"], report["gds_sha256"])
        self.assertEqual(report["signal_nets_physically_connected"], 428)
        self.assertEqual((report["signal_nets"], report["placed_instances"]), (1638, 1490))
        for key, stale in SUPERSEDED.items():
            self.assertNotEqual(result[key], stale)
        # The probe repeats every check of the joint stage on this stream.
        changed = {"gds_sha256", "signal_nets_physically_connected"}
        self.assertEqual(
            {k: v for k, v in report.items() if k not in changed},
            {k: v for k, v in before.items() if k not in changed},
        )
        self.assertEqual(before["signal_nets_physically_connected"], 325)
        self.assertEqual(report["kelvin_meanders"]["independently_routed_ports"], 48)
        self.assertEqual(report["kelvin_meanders"]["sites_with_four_separate_conductors"], 12)
        self.assertEqual(report["oscillator_supply"]["distinct_conductors"], 2)

    def test_stage_selects_the_passive_nets_and_refuses_another_archive(self):
        nets = joint_nets()
        fixed = {n for n, e in nets.items() if "+ FIXED " in e}
        chosen = selected(nets, STAGE)
        self.assertEqual(len(chosen), 428)
        self.assertEqual(len(chosen.keys() - fixed), 103)
        routes = stage_routes("passive-routing")
        self.assertEqual(set(routes), set(chosen))
        self.assertEqual(sum(" + ROUTED " in e for e in routes.values()), 103)
        self.assertEqual(sum(" + FIXED " in e for e in routes.values()), 325)
        missing = dict(routes)
        del missing["F1_425"]
        with self.assertRaisesRegex(ValueError, "differs from the selected"):
            install(joint_nets(), missing, STAGE)
        unrouted = routes | {"F1_425": nets["F1_425"]}
        with self.assertRaisesRegex(ValueError, "No route on F1_425"):
            install(joint_nets(), unrouted, STAGE)
        # A route of the stages before may not move by one unit.
        moved = routes | {"F1_465": re.sub(r"\( (\d+) ", lambda m: f"( {int(m[1]) + 1} ", routes["F1_465"], count=3)}
        self.assertNotEqual(moved["F1_465"], routes["F1_465"])
        with self.assertRaisesRegex(ValueError, "changed fixed geometry on F1_465"):
            install(joint_nets(), moved, STAGE)
        released = routes | {"F1_465": routes["F1_465"].replace("+ FIXED ", "+ ROUTED ", 1)}
        with self.assertRaisesRegex(ValueError, "released an existing route on F1_465"):
            install(joint_nets(), released, STAGE)
        with self.assertRaisesRegex(ValueError, "differs from the selected"):
            install(joint_nets(), stage_routes("meander-routing"), STAGE)

    def test_a_stale_parent_def_or_gds_is_refused(self):
        committed = record("meander-routing", "routing.json")
        pinned = STAGES[STAGE][0]
        self.assertEqual(json.loads(pinned.read_text()), committed)
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            stale = here / "stale"
            # The pad-control archive stands in for the stream two stages back.
            stale.write_bytes((FLOW / "pad-control-routing/routes.def.gz").read_bytes())
            with self.assertRaisesRegex(ValueError, "Stale parent DEF"):
                check_parent(stale, record=pinned)
            current = here / "current"
            current.write_text("joint stream\n")
            local = here / "routing.json"
            local.write_text(
                json.dumps({"def_sha256": digest(current), "gds_sha256": digest(current)})
            )
            check_parent(current, current, local)
            with self.assertRaisesRegex(ValueError, "Stale parent GDS"):
                check_parent(current, stale, local)
            # A record that still pins the superseded joint stream refuses the current one.
            local.write_text(
                json.dumps(
                    {
                        "def_sha256": SUPERSEDED["parent_def_sha256"],
                        "gds_sha256": SUPERSEDED["parent_gds_sha256"],
                    }
                )
            )
            with self.assertRaisesRegex(ValueError, "Stale parent DEF"):
                check_parent(current, current, local)

    def test_new_wires_clear_the_keepouts_and_every_fixed_route(self):
        with gzip.open(CARRIER / "input.def.gz", "rt") as f:
            count, blocked = blockages(f.read())
        self.assertEqual(count, 6262)
        routes = stage_routes("passive-routing")
        fresh = wires(e for e in routes.values() if " + ROUTED " in e)
        kept = wires(e for e in routes.values() if " + FIXED " in e)
        for metal in WIDTHS:
            with self.subTest(metal=metal):
                self.assertGreater(fresh[metal].area(), 0)
                self.assertGreater(kept[metal].area(), 0)
                self.assertTrue((fresh[metal] & blocked[metal]).is_empty())
                # No new wire overlaps a wire fixed before it on the same metal.
                self.assertTrue((fresh[metal] & kept[metal]).is_empty())
        # The same comparison reports a wire drawn across a fixed Metal2 trunk.
        trunk = next(kept["Metal2"].each()).bbox()
        y = trunk.center().y
        crossing = f"NEW Metal2 ( {trunk.left - 2000} {y} ) ( {trunk.right + 2000} * )"
        self.assertFalse((wires([crossing])["Metal2"] & kept["Metal2"]).is_empty())

    def test_fault_controls_sit_on_the_committed_routes(self):
        routes = stage_routes("passive-routing")
        fixed = {n for n, e in routes.items() if " + FIXED " in e}
        self.assertEqual(set(EVERY_FAULT), set(FAULTS) | set(PASSIVE_FAULTS))
        self.assertEqual(len(EVERY_FAULT), len(FAULTS) + len(PASSIVE_FAULTS))
        for fault, names, earlier in (
            ("open-passive", ("F1_425",), 0),
            ("bridge-passive-to-fixed", ("S1_459", "F1_465"), 1),
            ("bridge-passives", ("S2_462", "S1_463"), 0),
        ):
            with self.subTest(fault=fault):
                kind, box, count = PASSIVE_FAULTS[fault]
                area = db.Region(db.Box(*box))
                self.assertEqual(count, len(names))
                self.assertEqual(sum(name in fixed for name in names), earlier)
                for name in names:
                    self.assertFalse((metal2_nm(routes[name]) & area).is_empty())
                if kind == "cut":
                    # The cut spans the full 0.28 µm wire.
                    self.assertEqual(
                        (metal2_nm(routes[names[0]]) & area).area(), 280 * area.bbox().height()
                    )
        controls = record("passive-routing", "fault-controls.json")
        self.assertEqual(
            controls["source_gds_sha256"], record("passive-routing", "routing.json")["gds_sha256"]
        )
        self.assertEqual(set(controls["faults"]), set(EVERY_FAULT) | {"open-pad-control"})
        refused = {name: entry["probe_refusal"] for name, entry in controls["faults"].items()}
        self.assertEqual(refused["open-passive"], "Open fixed carrier signal F1_425")
        self.assertRegex(refused["bridge-passive-to-fixed"], r"S1_459.*F1_465|F1_465.*S1_459")
        self.assertRegex(refused["bridge-passives"], r"S2_462.*S1_463|S1_463.*S2_462")
        # The faults of the stages before are refused on this stream in the same words.
        earlier = record("meander-routing", "fault-controls.json")["faults"]
        self.assertEqual(
            {name: refused[name] for name in earlier},
            {name: entry["probe_refusal"] for name, entry in earlier.items()},
        )
        copies = [entry["gds_sha256"] for entry in controls["faults"].values()]
        self.assertEqual(len(set(copies) | {controls["source_gds_sha256"]}), len(copies) + 1)

    def test_the_pin_access_repair_record_is_superseded(self):
        # The native-deck reports of the earlier route stay as they were written.
        later = record("passive-routing", "pin-access-superseded.json")
        route = record("passive-routing", "route.json")
        result = record("passive-routing", "routing.json")
        self.assertEqual(
            later["supersedes"],
            {
                name: digest(FLOW / "passive-routing" / name)
                for name in ("pin-before.lyrdb", "pin-after.lyrdb")
            },
        )
        self.assertEqual(
            later["superseded"],
            {**SUPERSEDED, "router_drc_findings": 1, "nets": ["F2_422", "F3_422"]},
        )
        self.assertEqual(
            later["current"],
            {
                "parent_gds_sha256": result["parent_gds_sha256"],
                "parent_def_sha256": result["parent_def_sha256"],
                "gds_sha256": result["gds_sha256"],
                "def_sha256": result["def_sha256"],
                "routes_sha256": route["routes_sha256"],
                "router_drc_findings": route["router_drc_findings"],
            },
        )
        self.assertEqual(later["current"]["router_drc_findings"], 0)
        self.assertIn("#267", later["reason"])
        self.assertFalse((FLOW / "passive-routing/pin_access.py").exists())


if __name__ == "__main__":
    unittest.main()
