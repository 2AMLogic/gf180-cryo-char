"""Check how the 64 isolated-FET routes are installed on the opened carrier."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))
import decoder_first  # noqa: E402
import isofet_routes as routes  # noqa: E402
from assemble import digest  # noqa: E402
from prepare_carrier import section, write_section  # noqa: E402
from trial_route import selected  # noqa: E402

FLOW = ROOT / "flow/shuttle-stream"
DEVICE = FLOW / "device-carrier"
RECORD = DEVICE / "isofet-routes-carrier.json"
MANIFEST = DEVICE / "isofet-routes.artifacts.json"
ARCHIVE = DEVICE / "isofet-routes.def.gz"
OPENED = json.loads((DEVICE / "isofet-exits-carrier.json").read_text())
ORDER = json.loads((DEVICE / "isofet-exits-order.json").read_text())
KEEPOUT = ORDER["keepout_um"]
CORRIDOR = ORDER["corridor_um"]
# A stand-in for the opened carrier's router input: two of the stage's nets, one
# net of each kind fixed before it, and one net of a stage after it.
PINS = {
    "F1_401": "( sw_bank_25 F1_401 ) ( dut_isofet_bank F1_401 )",
    "F1_402": "( sw_bank_25 F1_402 ) ( dut_isofet_bank F1_402 )",
    "F2_452": "( spec_452 top ) ( sw_bank_28 F2_452 )",
    "static_pad802_A": "( tie_pad802_A ZN ) ( pad802 A )",
    "member_enable_7": "( ctrl member_enable[7] ) ( sw_bank_02 member_enable[7] )",
}
FIXED = {
    "F2_452": "Metal3 ( 100 200 ) ( 300 * )",
    "static_pad802_A": "Metal2 ( 10 20 ) ( 30 20 )",
}
DRAWN = {
    "F1_401": "Metal4 ( 1408960 6633000 ) ( 1413440 * )\n"
    "      NEW Metal2 ( 1478400 9184000 ) ( * 9189600 )",
    "F1_402": "Metal3 ( 10 10 ) ( 20 * )",
}
KEEPT = f"STAGE_KEEPOUT {routes.kept(KEEPOUT)} -adjustment 1.0"
LOG = "\n".join(
    [
        "OpenROAD 26Q3-1510-g6cb3f2b704 ",
        "[INFO DRT-0195] Start 0th optimization iteration.",
        "[INFO DRT-0195] Start 1st optimization iteration.",
        KEEPT,
        "[INFO DRT-0199]   Number of violations = 0.",
        "Total         10562456         25746            0.24%            14 /  3 / 1128",
        "STAGE_DETAILED_ROUTED 1",
    ]
)


def net(name, geometry=None, kind="FIXED"):
    return f"{name} {PINS[name]} + USE SIGNAL" + (f"\n      + {kind} {geometry}" if geometry else "")


def stage(drawn=None):
    """The stage's input: the two nets it opens, drawn with `drawn` or unrouted, and
    the nets fixed before it."""
    drawn = drawn or {}
    return {
        "F1_401": net("F1_401", drawn.get("F1_401"), "ROUTED"),
        "F1_402": net("F1_402", drawn.get("F1_402"), "ROUTED"),
        "F2_452": net("F2_452", FIXED["F2_452"]),
        "static_pad802_A": net("static_pad802_A", FIXED["static_pad802_A"]),
    }


def definition(nets, control="( 3200000 3800000 )", blockages=1):
    """A DEF holding `nets`, with a component `ctrl` at `control` and `blockages` keepouts."""
    text = (
        "VERSION 5.8 ;\nUNITS DISTANCE MICRONS 2000 ;\n"
        "COMPONENTS 2 ;\n"
        f"    - ctrl cryo_char_ctrl + FIXED {control} N ;\n"
        "    - spec_452 mim_452 + FIXED ( 3574000 6839600 ) N ;\nEND COMPONENTS\n"
        f"BLOCKAGES {blockages} ;\n   - LAYER Metal2\n      RECT ( 0 0 ) ( 200 200 ) ;\nEND BLOCKAGES\n"
        "SPECIALNETS 1 ;\n    - VDD\n      + ROUTED Metal4 8000 + SHAPE STRIPE ( 0 0 ) ( 2000 * ) ;\n"
        "END SPECIALNETS\n"
        "NETS 1 ;\n    - placeholder ( a b ) + USE SIGNAL ;\nEND NETS\nEND DESIGN\n"
    )
    return write_section(text, "NETS", nets)


def run_folder(root, subset, output, log=LOG, findings=b"", sums=None):
    """One run of the route script: its snapshot, routed DEF, report, log and checksums."""
    out = root / "router"
    out.mkdir()
    (out / "input.def").write_text(subset)
    (out / "routed.def").write_text(output)
    (out / "detail.drc").write_bytes(findings)
    (out / "route.log").write_text(log + "\n")
    if sums is None:
        sums = "".join(
            f"{hashlib.sha256(data).hexdigest()}  {name}\n"
            for name, data in (
                ("input.def", subset.encode()),
                ("routed.def", output.encode()),
                ("detail.drc", findings),
            )
        )
    (out / "run.sha256").write_text(sums)
    return out


def report(names, marked=()):
    """A native report with the given categories and one item per rule in `marked`."""
    categories = "".join(f"<category><name>{n}</name></category>" for n in names)
    items = "".join(f"<item><category>'{rule}'</category></item>" for rule in marked)
    return f"<report-database><categories>{categories}</categories><items>{items}</items></report-database>"


def save(root, subset, output, given=None):
    """Read one stand-in run back into `root`'s routes archive, from `given` if the
    router read another input."""
    parent = root / "opened.def"
    parent.write_text("DESIGN chip_top ;\n")
    out = run_folder(root, given or subset, output)
    return routes.save_routes(parent, subset, out, root / "routes.def.gz", KEEPOUT, CORRIDOR, 2)


class RouterOutput(unittest.TestCase):
    def test_the_stage_takes_its_open_nets_and_every_net_fixed_before_it(self):
        carried = selected(section(definition(stage()), "NETS"), routes.STAGE)
        self.assertEqual(sorted(carried), ["F1_401", "F1_402", "F2_452", "static_pad802_A"])
        later = definition(stage() | {"member_enable_7": net("member_enable_7")})
        self.assertEqual(selected(section(later, "NETS"), routes.STAGE), carried)

    def test_every_routed_net_is_fixed_and_the_fixed_nets_stand_still(self):
        subset, output = definition(stage()), definition(stage(DRAWN))
        nets = section(subset, "NETS")
        before = dict(nets)
        self.assertEqual(routes.install(nets, section(output, "NETS")), ["F1_401", "F1_402"])
        fixed = {
            n: e.replace(" + ROUTED ", " + FIXED ", 1) if n in DRAWN else e
            for n, e in section(output, "NETS").items()
        }
        self.assertEqual(nets, fixed)
        self.assertEqual({n for n in nets if nets[n] != before[n]}, set(DRAWN))

    def test_a_missing_open_or_moved_net_is_refused(self):
        subset = definition(stage())
        output = section(definition(stage(DRAWN)), "NETS")
        missing = dict(output)
        del missing["F1_402"]
        with self.assertRaisesRegex(ValueError, "differs from the selected"):
            routes.install(section(subset, "NETS"), missing)
        with self.assertRaisesRegex(ValueError, "No route on F1_401"):
            routes.install(section(subset, "NETS"), output | {"F1_401": net("F1_401")})
        released = dict(output)
        released["F2_452"] = net("F2_452", FIXED["F2_452"], "ROUTED")
        with self.assertRaisesRegex(ValueError, "Router released an existing route on F2_452"):
            routes.install(section(subset, "NETS"), released)
        moved = dict(output)
        moved["static_pad802_A"] = net("static_pad802_A", FIXED["static_pad802_A"].replace("( 30 20 )", "( 32 20 )"))
        with self.assertRaisesRegex(ValueError, "Router changed fixed geometry on static_pad802_A"):
            routes.install(section(subset, "NETS"), moved)
        rewired = dict(output)
        rewired["F1_402"] = net("F1_402", DRAWN["F1_402"], "ROUTED").replace("sw_bank_25", "sw_bank_26")
        with self.assertRaisesRegex(ValueError, "Router changed the terminals or use of F1_402"):
            routes.install(section(subset, "NETS"), rewired)

    def test_the_log_must_name_the_closed_keepout_and_a_routed_design(self):
        read = routes.read_log(LOG, KEEPOUT)
        self.assertEqual(
            (read["openroad"], read["detailed_route_iterations"], read["global_route_overflow_h_v_total"]),
            ("26Q3-1510-g6cb3f2b704", 1, [14, 3, 1128]),
        )
        without = routes.read_log(LOG.replace("\nTotal", "\nShare"), KEEPOUT)
        self.assertNotIn("global_route_overflow_h_v_total", without)
        for line in (
            f"STAGE_KEEPOUT {routes.kept(CORRIDOR)} -adjustment 1.0",
            f"STAGE_KEEPOUT {routes.kept(KEEPOUT)} -adjustment 0.9",
            f"TRIAL_CORRIDOR_APPLIED {routes.kept(KEEPOUT)} -adjustment 1.0",
        ):
            with self.subTest(line=line), self.assertRaisesRegex(ValueError, "corridor keepout"):
                routes.read_log(LOG.replace(KEEPT, line), KEEPOUT)
        with self.assertRaisesRegex(ValueError, "left the design open"):
            routes.read_log(LOG.replace("STAGE_DETAILED_ROUTED 1", "STAGE_DETAILED_ROUTED 0"), KEEPOUT)

    def test_the_run_saves_its_routes_and_refuses_an_unfinished_one(self):
        subset, output = definition(stage()), definition(stage(DRAWN))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parent = root / "opened.def"
            parent.write_text("DESIGN chip_top ;\n")
            out = run_folder(root, subset, output)
            archive = root / "routes.def.gz"
            result = routes.save_routes(parent, subset, out, archive, KEEPOUT, CORRIDOR, 2)
            self.assertEqual(
                (result["routed_nets"], result["fixed_nets_kept"], result["router_drc_findings"], result["threads"]),
                (2, 2, 0, 2),
            )
            self.assertEqual((result["keepout_um"], result["corridor_adjustment"]), (KEEPOUT, 1.0))
            self.assertEqual((result["routing_layers"], result["vias"]), (["Metal2", "Metal3", "Metal4"], []))
            self.assertEqual(result["routes_sha256"], digest(archive))
            self.assertEqual(result["route_script_sha256"], digest(routes.SCRIPT))
            self.assertEqual(
                (result["parent_def_sha256"], result["router_input_sha256"]),
                (digest(parent), digest(out / "input.def")),
            )
            with gzip.open(archive, "rt") as f:
                self.assertEqual(section(f.read(), "NETS"), section(output, "NETS"))
            sums = (out / "run.sha256").read_text()
            (out / "run.sha256").write_text(sums.replace("input.def", "input.gds"))
            with self.assertRaisesRegex(ValueError, "run.sha256"):
                routes.save_routes(parent, subset, out, archive, KEEPOUT, CORRIDOR, 2)
            (out / "run.sha256").unlink()
            with self.assertRaisesRegex(ValueError, "run.sha256"):
                routes.save_routes(parent, subset, out, archive, KEEPOUT, CORRIDOR, 2)
            (out / "run.sha256").write_text(sums)
            (out / "detail.drc").write_bytes(b"violation type: Short\n")
            with self.assertRaisesRegex(ValueError, "design-rule findings"):
                routes.save_routes(parent, subset, out, archive, KEEPOUT, CORRIDOR, 2)

    def test_the_run_refuses_a_dropped_blockage_a_moved_cell_and_another_input(self):
        subset, output = definition(stage()), definition(stage(DRAWN))
        cases = (
            (subset, definition(stage(DRAWN), blockages=2), "dropped a blockage"),
            (subset, definition(stage(DRAWN), control="( 3200000 3800002 )"), "changed the placement"),
            (subset.replace("( 300 * )", "( 302 * )"), output, "input prepared"),
        )
        for given, routed, why in cases:
            with self.subTest(why=why), tempfile.TemporaryDirectory() as directory:
                with self.assertRaisesRegex(ValueError, why):
                    save(Path(directory), subset, routed, given=given)

    def test_a_route_through_the_corridor_is_recorded(self):
        across = {"F1_401": "Metal3 ( 3600000 7000000 ) ( 4100000 * )"}
        with tempfile.TemporaryDirectory() as directory:
            result = save(Path(directory), definition(stage()), definition(stage(DRAWN | across)))
            self.assertEqual((result["routed_nets"], result["through_corridor"]), (2, ["F1_401"]))


class CommittedRoutes(unittest.TestCase):
    def test_the_archive_holds_the_64_nets_and_none_runs_through_the_corridor(self):
        with gzip.open(ARCHIVE, "rt") as f:
            nets = section(f.read(), "NETS")
        drawn = {name: entry for name, entry in nets.items() if " + ROUTED " in entry}
        self.assertEqual((len(nets), len(drawn)), (492, 64))
        self.assertEqual(sorted(drawn), OPENED["isolated_fets_trial"]["routed"])
        self.assertTrue(all("( dut_isofet_bank " in entry.split(" + ROUTED ")[0] for entry in drawn.values()))
        # Global routing gave up the corridor with both specimens that bound it,
        # and no drawn wire enters either.
        keepout = [2000 * v for v in KEEPOUT]
        self.assertFalse(any(decoder_first.crosses(e, keepout) for e in drawn.values()))
        self.assertEqual(decoder_first.through_corridor(nets, {"routed": sorted(drawn)}, CORRIDOR), [])

    def test_the_record_binds_the_stage_to_the_opened_carrier_and_the_trial(self):
        record = json.loads(RECORD.read_text())
        trial = OPENED["isolated_fets_trial"]
        self.assertEqual(record["schema"], routes.SCHEMA)
        self.assertEqual(
            (record["parent_def_sha256"], record["parent_gds_sha256"]),
            (OPENED["def_sha256"], OPENED["gds_sha256"]),
        )
        self.assertEqual(
            (record["new_fixed_nets"], record["total_fixed_nets"], record["total_signal_nets"]), (64, 492, 1638)
        )
        self.assertEqual(record["blockages"], OPENED["blockages"]["after"])
        self.assertEqual(set(record["added_metal_inside_blockages"].values()), {0})
        route = record["route"]
        self.assertEqual(route["router_input_sha256"], trial["router_input_sha256"])
        self.assertEqual(
            (route["routed_nets"], route["fixed_nets_kept"], route["router_drc_findings"]), (64, 428, 0)
        )
        self.assertEqual(
            (route["keepout_um"], route["corridor_adjustment"], route["through_corridor"]), (KEEPOUT, 1.0, [])
        )
        self.assertEqual(route["router_image"], decoder_first.IMAGE)
        self.assertEqual(route["openroad"], trial["openroad"])
        self.assertEqual(route["route_script_sha256"], digest(routes.SCRIPT))
        self.assertEqual(route["driver_sha256"], digest(routes.HERE / "isofet_routes.py"))
        self.assertEqual((route["routes_sha256"], record["routes_sha256"]), (digest(ARCHIVE), digest(ARCHIVE)))
        self.assertEqual(record["native_drc"]["metal_and_via"]["gds_sha256"], record["gds_sha256"])

    def test_the_probe_and_the_native_decks_describe_the_routed_stream(self):
        record = json.loads(RECORD.read_text())
        native = record["native_drc"]
        self.assertEqual((native["variant"], native["mode"], native["decks"]), ("D", "deep", routes.NATIVE))
        self.assertEqual(
            (native["metal_and_via"]["categories"], native["metal_and_via"]["markers"]), (routes.CATEGORIES, {})
        )
        parent, found = native["antenna"]["parent"], native["antenna"]["routed"]
        self.assertEqual(
            (parent["categories"], parent["markers"], parent["gds_sha256"]),
            (routes.ANTENNA, {}, OPENED["gds_sha256"]),
        )
        self.assertEqual((found["categories"], found["gds_sha256"]), (routes.ANTENNA, record["gds_sha256"]))
        # The routes attach long runs to the gates of the bank: the deck reports
        # twelve of them where the opened carrier reports none.
        self.assertEqual(found["markers"], {"ANT.16_i_ANT.4": 45, "ANT.16_ii_ANT.4": 31, "ANT.16_i_ANT.6": 6})
        self.assertEqual(set(found["nets"]), set(found["markers"]))
        marked = sorted(set().union(*found["nets"].values()))
        self.assertEqual(len(marked), 12)
        self.assertTrue(set(marked) < set(OPENED["isolated_fets_trial"]["routed"]))
        # Every marked net is a gate: a body terminal only passes over one.
        self.assertTrue(all(net.startswith("F2_") for net in marked))
        thick = ["F2_409", "F2_410", "F2_411", "F2_413", "F2_414", "F2_415"]
        self.assertEqual((found["nets"]["ANT.16_i_ANT.6"], found["nets"]["ANT.16_ii_ANT.4"]), (["F2_403"], thick))
        ratios = [m["ratio"] for rule in found["measured"].values() for m in rule]
        self.assertEqual((min(ratios), max(ratios)), (455.931610647, 3239.69142857))
        probe = record["physical_interfaces"]
        connected = probe["signal_nets_physically_connected"]
        self.assertEqual((probe["gds_sha256"], connected), (record["gds_sha256"], 492))
        opened = OPENED["physical_interfaces"]
        changed = {"gds_sha256", "signal_nets_physically_connected"}
        self.assertEqual(
            {k: v for k, v in probe.items() if k not in changed},
            {k: v for k, v in opened.items() if k not in changed},
        )

    def test_the_broker_holds_the_routed_carrier_the_record_names(self):
        record = json.loads(RECORD.read_text())
        manifest = json.loads(MANIFEST.read_text())
        self.assertEqual(manifest["schema_version"], 1)
        entries = {entry["name"]: entry for entry in manifest["entries"]}
        self.assertEqual(sorted(entries), ["candidate.def", "candidate.gds"])
        for name, key in (("candidate.gds", "gds_sha256"), ("candidate.def", "def_sha256")):
            entry = entries[name]
            self.assertEqual(entry["sha256"], record[key])
            self.assertEqual(
                (entry["kind"], entry["producer"]["tool"], entry["producer"]["version"]),
                ("evidence", "KLayout", "0.30.14"),
            )
            self.assertTrue(entry["uri"].endswith(entry["sha256"]))
            self.assertEqual(entry["producer"]["loom.repo"], "2AMLogic/gf180-cryo-char")
            self.assertRegex(entry["producer"]["commit"], r"^[0-9a-f]{40}$")


class Record(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.root = Path(self.scratch.name)
        self.out = self.root / "stage"
        self.out.mkdir()
        gds, definition = self.out / "candidate.gds", self.out / "candidate.def"
        gds.write_bytes(b"gds")
        definition.write_bytes(b"def")
        self.opened = self.root / "opened.gds"
        self.opened.write_bytes(b"opened")
        archive = self.out / routes.ARCHIVE
        archive.write_bytes(b"routes")
        self.built = {
            "gds_sha256": digest(gds), "def_sha256": digest(definition), "routes_sha256": digest(archive),
            "parent_gds_sha256": digest(self.opened), "total_fixed_nets": 492,
        }
        (self.out / routes.BUILD).write_text(json.dumps(self.built))
        self.run = {"routes_sha256": digest(archive), "route_script_sha256": digest(routes.SCRIPT)}
        (self.out / routes.ROUTE).write_text(json.dumps(self.run))
        self.rules = [f"rule{n}" for n in range(routes.CATEGORIES)]
        self.antenna_rules = [f"ANT.{n}" for n in range(routes.ANTENNA)]
        self.probe = self.root / "interfaces.json"
        self.attributed = self.root / "antenna-read.json"
        self.attributed.write_text(json.dumps({"gds_sha256": self.built["gds_sha256"], "markers": {}}))
        self.args = dict(
            out=self.out,
            interfaces=self.probe,
            decks=self.wrote("clean.lyrdb", self.rules),
            antenna=self.wrote("antenna.lyrdb", self.antenna_rules),
            attributed=self.attributed,
            parent_gds=self.opened,
            parent_antenna=self.wrote("parent-antenna.lyrdb", self.antenna_rules),
            klayout="KLayout 0",
            pdk="gf180mcuD at 0",
        )

    def tearDown(self):
        self.scratch.cleanup()

    def wrote(self, name, rules, marked=()):
        path = self.root / name
        path.write_text(report(rules, marked))
        return path

    def probe_report(self, connected):
        self.probe.write_text(
            json.dumps({"gds_sha256": self.built["gds_sha256"], "signal_nets_physically_connected": connected})
        )

    def reading(self, locations):
        """`read_antenna.py`'s reading of a report whose markers lie on the nets of `locations`."""
        markers = {}
        for location in locations:
            markers[location["rule"]] = markers.get(location["rule"], 0) + 1
        self.attributed.write_text(
            json.dumps(
                {"gds_sha256": self.built["gds_sha256"], "markers": markers, "locations": locations}
            )
        )

    def test_record_refuses_another_probe_an_unconnected_net_and_a_deck_marker(self):
        self.probe.write_text(json.dumps({"gds_sha256": "0" * 64}))
        with self.assertRaisesRegex(ValueError, "probe describes another stream"):
            routes.record(**self.args)
        self.probe_report(400)
        with self.assertRaisesRegex(ValueError, "connects 400"):
            routes.record(**self.args)
        self.probe_report(492)
        marked = self.wrote("marked.lyrdb", self.rules, ["rule1"])
        with self.assertRaisesRegex(ValueError, "report {'rule1': 1}"):
            routes.record(**dict(self.args, decks=marked))
        for field in ("antenna", "parent_antenna"):
            short = self.wrote(f"{field}-short.lyrdb", self.antenna_rules[:3])
            with self.subTest(report=field), self.assertRaisesRegex(ValueError, "24-rule antenna deck"):
                routes.record(**dict(self.args, **{field: short}))

    def test_record_keeps_the_nets_under_the_antenna_markers(self):
        self.probe_report(492)
        marked = self.wrote("antenna-marked.lyrdb", self.antenna_rules, ["ANT.3", "ANT.3"])
        with self.assertRaisesRegex(ValueError, "antenna reader describes"):
            routes.record(**dict(self.args, antenna=marked))
        self.reading(
            [{"rule": "ANT.3", "nets": ["F2_401"]}, {"rule": "ANT.3", "nets": ["F2_403", "F2_401"]}]
        )
        self.opened.write_bytes(b"another stream")
        with self.assertRaisesRegex(ValueError, "not read on the opened carrier"):
            routes.record(**dict(self.args, antenna=marked))
        self.opened.write_bytes(b"opened")
        (self.out / routes.ROUTE).write_text(json.dumps(self.run | {"route_script_sha256": "0" * 64}))
        with self.assertRaisesRegex(ValueError, "route script changed"):
            routes.record(**dict(self.args, antenna=marked))
        (self.out / routes.ROUTE).write_text(json.dumps(self.run))
        result = routes.record(**dict(self.args, antenna=marked))
        self.assertEqual(
            (result["schema"], result["route"]["driver_sha256"]),
            (routes.SCHEMA, digest(routes.HERE / "isofet_routes.py")),
        )
        self.assertEqual({k: result[k] for k in self.built}, self.built)
        native = result["native_drc"]
        self.assertEqual(
            (native["metal_and_via"]["markers"], native["antenna"]["parent"]["markers"]), ({}, {})
        )
        routed = native["antenna"]["routed"]
        self.assertEqual((routed["markers"], routed["nets"]), ({"ANT.3": 2}, {"ANT.3": ["F2_401", "F2_403"]}))
        self.assertEqual(native["decks"], routes.NATIVE)
        self.assertEqual(result["physical_interfaces"], json.loads(self.probe.read_text()))

    def test_record_refuses_another_stream_in_the_stage_directory(self):
        (self.out / "candidate.gds").write_bytes(b"another")
        with self.assertRaisesRegex(ValueError, "does not hold the streams of its build record"):
            routes.record(**self.args)
        (self.out / "candidate.gds").write_bytes(b"gds")
        (self.out / routes.ARCHIVE).write_bytes(b"other routes")
        with self.assertRaisesRegex(ValueError, "does not hold the routes of its record"):
            routes.record(**self.args)

    def test_the_decks_measured_values_read_the_same_whatever_order_the_deck_prints_them(self):
        def report_with(order):
            values = "".join(f"<value>[#{key}] float: {value}</value>" for key, value in order)
            return (
                "<report-database><categories><category><name>ANT.4</name></category></categories>"
                f"<items><item><category>'ANT.4'</category><values>{values}</values></item></items>"
                "</report-database>"
            )

        one = self.root / "one.lyrdb"
        one.write_text(report_with([("RATIO", "2.5"), ("GATE_AREA", "1.0")]))
        two = self.root / "two.lyrdb"
        two.write_text(report_with([("GATE_AREA", "1.0"), ("RATIO", "2.5")]))
        self.assertEqual(routes.deck_report(one, self.out / "candidate.gds", "ANT."),
                         routes.deck_report(two, self.out / "candidate.gds", "ANT."))
        self.assertEqual(
            routes.deck_report(one, self.out / "candidate.gds")["measured"],
            {"ANT.4": [{"gate_area": 1.0, "ratio": 2.5}]},
        )

    def test_the_stage_refuses_another_parent_and_another_abstract(self):
        lefs = self.root / "lefs"
        lefs.mkdir()
        parent = self.root / "opened.def"
        parent.write_text("DESIGN chip_top ;\n")
        opened = self.root / "opened.json"
        opened.write_text(json.dumps({"def_sha256": digest(parent), "exit_lef_sha256": "0" * 64}))
        with self.assertRaisesRegex(ValueError, "did not read the bank's abstract"):
            routes.check_opened(parent, lefs, record=opened)
        abstract = lefs / (routes.BANK + ".lef")
        abstract.write_text("MACRO dut_isofet_bank ;\n")
        opened.write_text(json.dumps({"def_sha256": digest(parent), "exit_lef_sha256": digest(abstract)}))
        self.assertEqual(routes.check_opened(parent, lefs, record=opened)["def_sha256"], digest(parent))
        parent.write_text("DESIGN another ;\n")
        with self.assertRaisesRegex(ValueError, "Stale parent DEF"):
            routes.check_opened(parent, lefs, record=opened)


class OnTheOpenedCarrier(unittest.TestCase):
    parent, lefs, tech = (os.environ.get(name) for name in ("ISOFET_ROUTES_PARENT", "CARRIER_LEFS", "CARRIER_TECH"))

    def test_the_router_input_is_the_one_the_trial_closed_on(self):
        if not (self.parent and self.lefs and self.tech):
            self.skipTest("set ISOFET_ROUTES_PARENT, CARRIER_LEFS and CARRIER_TECH to the opened carrier")
        definition = Path(self.parent) / "exits.def"
        text = definition.read_text()
        opened = routes.check_opened(definition, Path(self.lefs))
        subset, new = routes.input_for(text, Path(self.lefs), Path(self.tech), opened)
        self.assertEqual(sorted(new), opened["isolated_fets_trial"]["routed"])
        trial = opened["isolated_fets_trial"]
        self.assertEqual(hashlib.sha256(subset.encode()).hexdigest(), trial["router_input_sha256"])
        self.assertEqual(routes.keepout(text, Path(self.lefs)), KEEPOUT)
        self.assertEqual(selected(section(text, "NETS"), routes.STAGE).keys(), section(subset, "NETS").keys())

    def test_apply_on_the_recorded_parent(self):
        if not (self.parent and self.lefs and self.tech and os.environ.get("ISOFET_ROUTES_APPLY")):
            self.skipTest("also set ISOFET_ROUTES_APPLY to stream the opened carrier")
        record = json.loads(RECORD.read_text())
        here = Path(self.parent)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "routes.def.gz").write_bytes(ARCHIVE.read_bytes())
            (root / "route.json").write_text(json.dumps(record["route"]))
            # A process of its own: it reads the opened carrier's 105 MB stream.
            built = subprocess.run(
                [
                    sys.executable, str(ROOT / "flow/shuttle-stream/isofet_routes.py"), "apply",
                    str(here / "exits.def"), str(here / "exits.gds"), self.lefs, self.tech,
                    str(root / "routes.def.gz"), str(root / "route.json"),
                    str(root / "candidate.def"), str(root / "candidate.gds"),
                ],
                check=True, capture_output=True, text=True,
            )
        self.assertEqual(
            json.loads(built.stdout),
            {k: v for k, v in record.items() if k not in ("schema", "route", "native_drc", "physical_interfaces")},
        )


class AntennaAttributionTest(unittest.TestCase):
    """`read_antenna.py --contained` names the wire inside a metal marker and none merely over a gate marker."""

    def setUp(self):
        try:
            from klayout import db

            import read_antenna
        except ImportError:
            self.skipTest("needs klayout.db")
        self.db, self.reader, self.dbu = db, read_antenna, 0.001

    def region(self, *box):
        return self.db.Region(self.db.DBox(*box).to_itype(self.dbu))

    def nets(self, marker, wires, contained=True):
        return self.reader.marker_nets(self.db.DPolygon(self.db.DBox(*marker)), wires, self.dbu, contained)

    def test_a_wire_over_a_multi_finger_gate_is_not_on_the_failing_net(self):
        # One finger of a gate whose summed area is larger than the marker: no area test can tell it.
        finger = (0.2, 0.2, 0.58, 0.56)
        wires = [("F2_414", self.region(-3, 0.3, 4, 0.5)), ("F3_414", self.region(0.3, 0.3, 0.4, 0.4))]
        self.assertEqual(self.nets(finger, wires), ["F3_414"])
        self.assertEqual(self.nets(finger, wires[:1]), [])
        self.assertEqual(self.nets(finger, wires[:1], contained=False), ["F2_414"])

    def test_a_small_metal_marker_is_named_whatever_its_area(self):
        metal = (0, 0, 0.38, 0.36)
        wires = [("F1_424", self.region(0, 0, 0.38, 0.36)), ("F4_414", self.region(-3, 0.1, 4, 0.3))]
        self.assertEqual(self.nets(metal, wires), ["F1_424"])

    def test_the_default_keeps_any_overlap_for_the_recorded_stages(self):
        metal = (0, 0, 1, 1)
        wires = [("F2_414", self.region(0, 0, 1, 1)), ("F4_414", self.region(-3, 0.2, 4, 0.8))]
        self.assertEqual(self.nets(metal, wires, contained=False), ["F2_414", "F4_414"])
        self.assertEqual(self.nets(metal, wires), ["F2_414"])


if __name__ == "__main__":
    unittest.main()
