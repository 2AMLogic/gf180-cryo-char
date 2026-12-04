"""The static pad-control routing stage preserves the complete receiver wiring."""

import gzip
import json
from pathlib import Path
import sys
import unittest

FLOW = Path(__file__).resolve().parents[1] / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
from assemble import digest
from fixture_routes import install, selected
from prepare_carrier import section


class PadControlRoutes(unittest.TestCase):
    def test_stage_replays_all_pad_controls_over_the_fixed_receiver(self):
        with gzip.open(FLOW / "device-carrier/input.def.gz", "rt") as f:
            nets = section(f.read(), "NETS")
        receiver = section((FLOW / "device-carrier/receiver-routes.def").read_text(), "NETS")
        for name, entry in receiver.items():
            nets[name] = entry.replace("+ ROUTED ", "+ FIXED ", 1)
        folder = FLOW / "pad-control-routing"
        with gzip.open(folder / "routes.def.gz", "rt") as f:
            routes = section(f.read(), "NETS")
        old = dict(nets)
        new = install(nets, routes)
        self.assertEqual(len(new), 250)
        self.assertTrue(all(n.startswith("static_") for n in new))
        self.assertEqual(len(selected(nets)), 259)
        self.assertEqual(len(nets), 1638)
        self.assertTrue(all(old[n] == v for n, v in nets.items() if n not in new))
        result = json.loads((folder / "routing.json").read_text())
        self.assertEqual(result["routes_sha256"], digest(folder / "routes.def.gz"))
        report = json.loads((folder / "interfaces.json").read_text())
        self.assertEqual(result["gds_sha256"], report["gds_sha256"])
        self.assertEqual(report["signal_nets_physically_connected"], 259)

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
