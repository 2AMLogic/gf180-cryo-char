"""The static pad-control routing stage preserves the complete receiver wiring."""

import gzip
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

import klayout.db as db

FLOW = Path(__file__).resolve().parents[1] / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
from assemble import digest
from fixture_routes import (
    blocked_overlap,
    check_parent,
    install,
    router_input,
    save_routes,
    selected,
)
from place_specimens import blockages
from probe_carrier import fixed_signals
from prepare_carrier import section

STAGE = FLOW / "pad-control-routing"
CARRIER = FLOW / "device-carrier"
# Default routing widths in the DEF's half-nanometres.
WIRE_WIDTH = {"Metal1": 460, "Metal2": 560, "Metal3": 560}
SEGMENT = re.compile(
    r"(?:ROUTED|NEW) (Metal\d) \( (\d+) (\d+)(?: \d+)? \) \( (\S+) (\S+)(?: \d+)? \)"
)
# The die before the isolated-return oscillator bank and its keepouts.
SUPERSEDED = {
    "parent_gds_sha256": "56d708461ff4df83b9b1a3e2b39113f1cedde92243889e74976d857e2aeb6e4e",
    "parent_def_sha256": "60fb2d7e288aa49ef2ea7d761c489d76a6491fa1d4aab1a08a216c45b110c12f",
    "gds_sha256": "af8df737069c77060be80b39279116daf7ab4b78ae6bd70bb8ea9f3149d0f2e4",
}


def record(folder, name):
    return json.loads((folder / name).read_text())


def replay_router(prepared, out, routed, complete=True):
    """Exercise the production Tcl script with fixture OpenROAD commands."""
    here = prepared.parent
    (here / "gf180mcu_fd_io__pad.lef").touch()
    (here / "dut_test.lef").touch()
    (here / "fixture.def").write_text(routed)
    driver = here / "fixture.tcl"
    driver.write_text("""
lassign $argv env(CARRIER_INPUT) env(CARRIER_OUTPUT) script complete
set env(CARRIER_LEFS) [pwd]
foreach cmd {read_lef set_thread_count set_routing_layers pin_access global_route report_wire_length} {
    proc $cmd args {}
}
proc read_def {path} {file copy -force $path loaded.def}
proc detailed_route args {close [open [lindex $args 1] w]}
proc write_def {path} {file copy fixture.def $path}
proc design_is_routed args {return $::complete}
source $script
""")
    return subprocess.run(
        ["tclsh", driver, prepared, out, STAGE / "route.tcl", str(int(complete))],
        cwd=here, text=True, capture_output=True,
    )


def stage_routes():
    with gzip.open(STAGE / "routes.def.gz", "rt") as f:
        return section(f.read(), "NETS")


def route_wires(text):
    """Centre-line wires of a routed NETS entry by metal, in DEF units."""
    wires = {metal: db.Region() for metal in WIRE_WIDTH}
    for metal, x1, y1, x2, y2 in SEGMENT.findall(text):
        start = db.Point(int(x1), int(y1))
        end = db.Point(int(x1 if x2 == "*" else x2), int(y1 if y2 == "*" else y2))
        half = WIRE_WIDTH[metal] // 2
        wires[metal].insert(db.Path([start, end], 2 * half, half, half).polygon())
    return wires


class PadControlRoutes(unittest.TestCase):
    def test_stage_replays_all_pad_controls_over_the_fixed_receiver(self):
        with gzip.open(CARRIER / "input.def.gz", "rt") as f:
            nets = section(f.read(), "NETS")
        receiver = section((CARRIER / "receiver-routes.def").read_text(), "NETS")
        for name, entry in receiver.items():
            nets[name] = entry.replace("+ ROUTED ", "+ FIXED ", 1)
        routes = stage_routes()
        old = dict(nets)
        new = install(nets, routes)
        self.assertEqual(len(new), 250)
        self.assertTrue(all(n.startswith("static_") for n in new))
        self.assertEqual(len(selected(nets)), 259)
        self.assertEqual(len(nets), 1638)
        self.assertTrue(all(old[n] == v for n, v in nets.items() if n not in new))
        result = record(STAGE, "routing.json")
        self.assertEqual(result["routes_sha256"], digest(STAGE / "routes.def.gz"))
        self.assertEqual(
            (result["new_fixed_nets"], result["total_fixed_nets"]), (250, 259)
        )
        report = record(STAGE, "interfaces.json")
        self.assertEqual(result["gds_sha256"], report["gds_sha256"])
        self.assertEqual(report["signal_nets_physically_connected"], 259)
        self.assertEqual((report["signal_nets"], report["placed_instances"]), (1638, 1490))

    def test_stage_is_routed_and_built_on_the_committed_receiver(self):
        parent = record(CARRIER, "receiver-routing.json")
        result = record(STAGE, "routing.json")
        route = record(STAGE, "route.json")
        self.assertEqual(result["parent_gds_sha256"], parent["gds_sha256"])
        self.assertEqual(result["parent_def_sha256"], parent["def_sha256"])
        self.assertEqual(route["parent_def_sha256"], parent["def_sha256"])
        self.assertEqual(route["routes_sha256"], result["routes_sha256"])
        self.assertEqual(route["router_image"], record(CARRIER, "receiver-route.json")["router_image"])
        self.assertEqual((route["blockages"], result["blockages"]), (6262, 6262))
        self.assertEqual(
            (route["routed_nets"], route["fixed_nets_kept"], route["router_drc_findings"]),
            (250, 9, 0),
        )
        self.assertEqual(set(result["added_metal_inside_blockages"].values()), {0})
        for key, stale in SUPERSEDED.items():
            self.assertNotEqual(result[key], stale)
        # The probe repeats every check of the receiver stage on this stream.
        report = record(STAGE, "interfaces.json")
        before = record(CARRIER, "receiver-interfaces.json")
        changed = {"gds_sha256", "signal_nets_physically_connected"}
        self.assertEqual(
            {k: v for k, v in report.items() if k not in changed},
            {k: v for k, v in before.items() if k not in changed},
        )
        self.assertEqual(before["signal_nets_physically_connected"], 9)
        self.assertEqual(
            (report["specimen_contacts"], report["specimen_bias_contacts"]), (1287, 12)
        )
        self.assertEqual(
            report["oscillator_return"]["substrate_paths"],
            {"package_nets": [], "grounded_specimen_contacts": []},
        )

    def test_a_stale_parent_def_or_gds_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            current, stale = here / "current", here / "stale"
            current.write_text("current receiver stage\n")
            stale.write_text("receiver stage before the isolated-return bank\n")
            committed = here / "receiver-routing.json"
            pins = {"def_sha256": digest(current), "gds_sha256": digest(current)}
            committed.write_text(json.dumps(pins))
            self.assertEqual(check_parent(current, current, committed), pins)
            with self.assertRaisesRegex(ValueError, "Stale parent DEF"):
                check_parent(stale, current, committed)
            with self.assertRaisesRegex(ValueError, "Stale parent GDS"):
                check_parent(current, stale, committed)
            # The digests this stage pinned before the base was rebuilt.
            pins = {
                "def_sha256": SUPERSEDED["parent_def_sha256"],
                "gds_sha256": SUPERSEDED["parent_gds_sha256"],
            }
            committed.write_text(json.dumps(pins))
            with self.assertRaisesRegex(ValueError, "Stale parent DEF"):
                check_parent(current, current, committed)

    def test_new_wires_clear_every_blockage_of_the_committed_input(self):
        with gzip.open(CARRIER / "input.def.gz", "rt") as f:
            count, blocked = blockages(f.read())
        self.assertEqual(count, 6262)
        fresh = "\n".join(e for n, e in stage_routes().items() if " + ROUTED " in e)
        self.assertEqual(fresh.count(" + ROUTED "), 250)
        wires = route_wires(fresh)
        for metal, drawn in wires.items():
            with self.subTest(metal=metal):
                self.assertGreater(drawn.area(), 0)
                self.assertTrue((drawn & blocked[metal]).is_empty())
        # A wire drawn through a keepout is reported by the same comparison,
        # and by the build's comparison of the saved masks.
        box = next(blocked["Metal2"].each()).bbox()
        fault = f"NEW Metal2 ( {box.left} {box.center().y} ) ( {box.right} * )"
        self.assertFalse((route_wires(fault)["Metal2"] & blocked["Metal2"]).is_empty())
        keepouts = (
            "BLOCKAGES 1 ;\n    - LAYER Metal2 RECT ( 0 0 ) ( 2000 2000 ) ;\nEND BLOCKAGES\n"
        )
        before = {"Metal2": db.Region(db.Box(0, 0, 100, 100))}
        clear = {"Metal2": before["Metal2"] + db.Region(db.Box(2000, 0, 2100, 100))}
        inside = {"Metal2": before["Metal2"] + db.Region(db.Box(900, 0, 1100, 100))}
        self.assertEqual(blocked_overlap(before, clear, keepouts), (1, {"Metal2": 0}))
        # 100 nm of the added 200 nm wire lies inside the 1 µm keepout.
        self.assertEqual(
            blocked_overlap(before, inside, keepouts), (1, {"Metal2": 200 * 200})
        )

    def test_cli_refuses_a_substitute_parent_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            stale = here / "stale.def"
            stale.write_text("NETS 0 ;\nEND NETS\n")
            (here / "stale.json").write_text(json.dumps({"def_sha256": digest(stale)}))
            for args in (
                ("prepare", "stale.def", "prepared.def"),
                ("routes", "stale.def", "in.def", "out", "routes.gz", "route.json", "--image", "test"),
                ("apply", "stale.def", "in.gds", "lefs", "tech", "routes.gz", "out.def", "out.gds", "report.json"),
            ):
                with self.subTest(command=args[0]):
                    result = subprocess.run(
                        [sys.executable, FLOW / "fixture_routes.py", *args,
                         "--parent-record", "stale.json"],
                        cwd=here,
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn("unrecognized arguments: --parent-record", result.stderr)

    def test_route_record_refuses_a_changed_input_findings_and_open_nets(self):
        tie = "    - tie_pad1016_A gf180mcu_fd_sc_mcu7t5v0__tiel + FIXED ( 5038880 1105440 ) N ;\n"
        pad = "    - pad1016 gf180mcu_fd_io__bi_24t + FIXED ( 4700000 52000 ) N ;\n"
        components = f"COMPONENTS 2 ;\n{tie}{pad}END COMPONENTS\n"
        keepouts = (
            "BLOCKAGES 2 ;\n    - LAYER Metal1 RECT ( 0 0 ) ( 10 10 ) ;\n"
            "    - LAYER Metal2 RECT ( 0 0 ) ( 10 10 ) ;\nEND BLOCKAGES\n"
        )
        fixed = "    - ro_read ( a Z ) ( b A ) + USE SIGNAL\n      + FIXED Metal2 ( 0 0 ) ( 100 * ) ;\n"
        names = ("static_pad1_A", "static_pad1_IE")
        opened = "".join(f"    - {n} ( t ZN ) ( p A ) + USE SIGNAL ;\n" for n in names)
        other = "    - sel[0] ( c Q ) ( d A ) + USE SIGNAL ;\n"
        done = "".join(
            f"    - {n} ( t ZN ) ( p A ) + USE SIGNAL\n      + ROUTED Metal2 ( 0 0 ) ( 100 * ) ;\n"
            for n in names
        )
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            parent, router, out = here / "parent.def", here / "router.def", here / "out"
            committed = here / "receiver-routing.json"
            out.mkdir()
            parent.write_text(components + keepouts + f"NETS 4 ;\n{fixed}{opened}{other}END NETS\n")
            committed.write_text(json.dumps({"def_sha256": digest(parent)}))
            router.write_text(router_input(parent.read_text()))
            self.assertEqual(len(section(router.read_text(), "NETS")), 3)
            # OpenROAD can serialize the same placements in a different order.
            routed = components.replace(tie + pad, pad + tie)
            routed += keepouts + f"NETS 3 ;\n{fixed}{done}END NETS\n"
            run = replay_router(router, out, routed)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual((here / "loaded.def").read_bytes(), router.read_bytes())
            routes = here / "routes.def.gz"
            result = save_routes(parent, router, out, routes, "image", committed)
            self.assertEqual(
                (result["blockages"], result["routed_nets"], result["fixed_nets_kept"]),
                (2, 2, 1),
            )
            self.assertEqual(result["routing_layers"], ["Metal2"])
            self.assertEqual(result["routes_sha256"], digest(routes))
            first = routes.read_bytes()
            save_routes(parent, router, out, routes, "image", committed)
            self.assertEqual(routes.read_bytes(), first)
            routes.unlink()
            for field, replacement in (
                ("5038880", "5041120"),
                ("1105440", "1107680"),
                (") N", ") FN"),
                ("__tiel", "__tieh"),
                ("tie_pad1016_A", "tie_pad1016_B"),
            ):
                with self.subTest(changed_component_field=field):
                    changed = tie.replace(field, replacement)
                    (out / "routed.def").write_text(routed.replace(tie, changed))
                    with self.assertRaisesRegex(ValueError, "component|placement"):
                        save_routes(parent, router, out, routes, "image", committed)
                    self.assertFalse(routes.exists())
            (out / "routed.def").write_text(routed)
            one = keepouts.replace("BLOCKAGES 2", "BLOCKAGES 1").replace(
                "    - LAYER Metal2 RECT ( 0 0 ) ( 10 10 ) ;\n", ""
            )
            for path, text, message in (
                (parent, parent.read_text() + "\n", "Stale parent DEF"),
                (router, router.read_text().replace(keepouts, one), "not the one prepared"),
                (out / "routed.def", routed.replace(keepouts, one), "dropped a blockage"),
                (out / "detail.drc", "violation type: Metal Spacing\n", "design-rule"),
                (
                    out / "routed.def",
                    routed.replace("\n      + ROUTED Metal2 ( 0 0 ) ( 100 * )", "", 1),
                    "No route on static_pad1_A",
                ),
                (
                    out / "routed.def",
                    routed.replace("+ FIXED Metal2 ( 0 0 ) ( 100 * )", "+ FIXED Metal2 ( 0 0 ) ( 101 * )"),
                    "changed fixed geometry",
                ),
            ):
                with self.subTest(fault=message):
                    original = path.read_text()
                    path.write_text(text)
                    with self.assertRaisesRegex(ValueError, message):
                        save_routes(parent, router, out, routes, "image", committed)
                    path.write_text(original)

    def test_recorder_rejects_stale_or_incomplete_router_runs(self):
        components = "COMPONENTS 1 ;\n    - tie cell + FIXED ( 0 0 ) N ;\nEND COMPONENTS\n"
        special = "SPECIALNETS 1 ;\n    - VSS + FIXED Metal1 10 ( 0 0 ) ( 0 20 ) ;\nEND SPECIALNETS\n"
        blockage = "BLOCKAGES 1 ;\n    - LAYER Metal1 RECT ( 10 10 ) ( 20 20 ) ;\nEND BLOCKAGES\n"
        net = "NETS 1 ;\n    - static_A ( tie Z ) ( pad A ) + USE SIGNAL ;\nEND NETS\n"
        source = components + special + blockage + net
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            parent, prepared = here / "parent.def", here / "router.def"
            record = here / "parent.json"
            parent.write_text(source)
            record.write_text(json.dumps({"def_sha256": digest(parent)}))
            prepared.write_text(router_input(source))
            archive = here / "routes.gz"
            for name, input_text in (
                ("missing-special-nets", source.replace(special, "SPECIALNETS 0 ;\nEND SPECIALNETS\n")),
                ("changed-layer", source.replace("LAYER Metal1", "LAYER Metal2")),
                ("incomplete", source),
                ("swapped-output", source),
            ):
                with self.subTest(case=name):
                    out = here / name
                    previous = here / "previous.def"
                    previous.write_text(input_text)
                    routed = input_text.replace(
                        "+ USE SIGNAL ;", "+ USE SIGNAL + ROUTED Metal2 ( 0 0 ) ( 100 * ) ;"
                    )
                    run = replay_router(previous, out, routed, complete=name != "incomplete")
                    if name == "incomplete":
                        self.assertNotEqual(run.returncode, 0)
                        self.assertIn("Open or DRC-failing", run.stderr)
                        self.assertFalse((out / "run.sha256").exists())
                    else:
                        self.assertEqual(run.returncode, 0, run.stderr)
                    if name == "swapped-output":
                        (out / "routed.def").write_text(routed.replace("LAYER Metal1", "LAYER Metal2"))
                    with self.assertRaisesRegex(ValueError, "completed OpenROAD run"):
                        save_routes(parent, prepared, out, archive, "image", record)
                    self.assertFalse(archive.exists())
                    retry = replay_router(prepared, out, routed)
                    self.assertNotEqual(retry.returncode, 0)
                    self.assertIn("Use a fresh CARRIER_OUTPUT", retry.stderr)

    def test_probe_refuses_an_open_or_shared_fixed_net(self):
        groups = {"static_pad1_A": {1}, "static_pad1_IE": {2}, "sel[0]": {3, 4}}
        fixed = {"static_pad1_A", "static_pad1_IE"}
        self.assertEqual(fixed_signals(fixed, groups), 2)
        # An unrouted net may still be open. A fixed one may not.
        with self.assertRaisesRegex(ValueError, "Open fixed carrier signal sel"):
            fixed_signals(fixed | {"sel[0]"}, groups)
        with self.assertRaisesRegex(ValueError, "Open fixed carrier signal static_pad1_A"):
            fixed_signals(fixed, groups | {"static_pad1_A": {1, 5}})
        with self.assertRaisesRegex(ValueError, "static_pad1_IE also reaches sel"):
            fixed_signals(fixed, groups | {"sel[0]": {2, 3}})
        # The probe takes the fixed nets from the DEF entries, not their terminals.
        source = (FLOW / "probe_carrier.py").read_text()
        self.assertIn('if "+ FIXED " in entry}\n    signals = {', source)

    def test_changed_fixed_geometry_and_foreign_connections_are_refused(self):
        name = "static_pad802_IE"
        decl = name + " ( tie Z ) ( pad IE ) + USE SIGNAL"
        fixed = decl + " + FIXED Metal2 ( 0 0 ) ( 100 * )"
        with self.assertRaisesRegex(ValueError, "changed fixed geometry"):
            install({name: fixed}, {name: fixed.replace("100", "101")})
        with self.assertRaisesRegex(ValueError, "changed the terminals"):
            install({name: fixed}, {name: fixed.replace("pad IE", "pad OE")})
        with self.assertRaisesRegex(ValueError, "differs from the selected"):
            install({name: fixed}, {})


if __name__ == "__main__":
    unittest.main()
