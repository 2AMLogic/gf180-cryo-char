"""The incremental router must see fixed wires, their bends and both via enclosures."""

from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

import klayout.db as db

FLOW = Path(__file__).resolve().parents[1] / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
from fixture_routes import PROTECTED, STAGES, protect_fixed, router_input

NETS = "NETS 1 ;\n    - static_one ( pad IE ) + USE SIGNAL ;\nEND NETS\n"


class FixedRouteBlockages(unittest.TestCase):
    def test_passive_cli_requires_protection_before_writing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, output = root / "source.def", root / "router.def"
            source.write_text(NETS)
            tool = [sys.executable, str(FLOW / "fixture_routes.py")]
            env = {**os.environ, "PYTHONPATH": str(FLOW.parents[1])}
            tech = root / "test.lyt"
            db.Technology().save(str(tech))
            (root / "out").mkdir()
            protect = ["--protect-fixed", str(root), str(tech)]
            prepare = [*tool, "prepare", str(source), str(output)]
            routes = [*tool, "routes", str(source), str(output), str(root / "out"),
                      str(root / "routes.gz"), str(root / "route.json"), "--image", "test"]
            for command, extra, expected in (
                # The passive stage without its blockages, on either command.
                (prepare, ["--stage", "passives"], "requires --protect-fixed"),
                (routes, ["--stage", "passives"], "requires --protect-fixed"),
                # An earlier stage is recorded without them and takes none.
                (prepare, [*protect], "does not take --protect-fixed"),
                (prepare, ["--stage", "oscillators-and-kelvin", *protect], "does not take"),
                # With them, the parent is still checked before anything is written.
                (prepare, ["--stage", "passives", *protect], "Stale parent DEF"),
                (routes, ["--stage", "passives", *protect], "Stale parent DEF"),
            ):
                with self.subTest(command=command[2], extra=extra):
                    output.write_text("previous router input\n")
                    result = subprocess.run([*command, *extra], capture_output=True, text=True, env=env)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(expected, result.stderr)
                    self.assertEqual(output.read_text(), "previous router input\n")
                    self.assertFalse((root / "routes.gz").exists())
                    self.assertFalse((root / "route.json").exists())

    def test_passive_router_input_is_refused_without_its_blockages(self):
        self.assertEqual(PROTECTED, {"passives"})
        self.assertEqual(STAGES["passives"][0], FLOW / "meander-routing/routing.json")
        with self.assertRaisesRegex(ValueError, "passives stage requires the carrier LEFs"):
            router_input(NETS, "passives")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tech = root / "test.lyt"
            with self.assertRaisesRegex(ValueError, "Missing KLayout technology file"):
                router_input(NETS, "passives", (root, tech))
            db.Technology().save(str(tech))
            with self.assertRaisesRegex(ValueError, "Missing carrier technology LEF"):
                router_input(NETS, "passives", (root, tech))
            for stage in sorted(set(STAGES) - PROTECTED):
                with self.assertRaisesRegex(ValueError, "recorded without fixed-route blockages"):
                    router_input(NETS, stage, (root, tech))
                self.assertIn("NETS", router_input(NETS, stage))

    def test_masks_include_the_via_and_exclude_power_and_unfixed_routes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tech = root / "test.lyt"
            db.Technology().save(str(tech))
            lef = "VERSION 5.8 ;\nUNITS\n DATABASE MICRONS 2000 ;\nEND UNITS\n"
            for name in ("Metal1", "Via1", "Metal2"):
                description = ("TYPE CUT ;" if name == "Via1" else
                               "TYPE ROUTING ; DIRECTION HORIZONTAL ; PITCH 1 ; WIDTH 0.2 ;")
                lef += f"LAYER {name}\n {description}\nEND {name}\n"
            (root / "tech.lef").write_text(lef + "END LIBRARY\n")
            source = """VERSION 5.8 ;
DESIGN carrier ;
UNITS DISTANCE MICRONS 2000 ;
DIEAREA ( 0 0 ) ( 20000 20000 ) ;
VIAS 1 ;
    - v + RECT Metal1 ( -250 -250 ) ( 250 250 ) + RECT Via1 ( -100 -100 ) ( 100 100 ) + RECT Metal2 ( -250 -250 ) ( 250 250 ) ;
END VIAS
BLOCKAGES 1 ;
- LAYER Metal2
  RECT ( 0 0 ) ( 100 100 ) ;
END BLOCKAGES
SPECIALNETS 1 ;
    - VDD + USE POWER + FIXED Metal1 600 ( 12000 12000 ) ( 16000 * ) ;
END SPECIALNETS
NETS 2 ;
    - kept + USE SIGNAL + FIXED Metal1 ( 1000 1000 ) ( 5000 * ) v NEW Metal2 ( 5000 1000 ) ( * 5000 ) ;
    - new + USE SIGNAL + ROUTED Metal1 ( 1000 8000 ) ( 9000 * ) ;
END NETS
END DESIGN
"""
            output = protect_fixed(source, root, tech)
        layers = {key: db.Region() for key in ("Metal1", "Via1", "Metal2")}
        pattern = r"- LAYER (\w+)\s+RECT \( (\d+) (\d+) \) \( (\d+) (\d+) \) ;"
        for layer, *box in re.findall(pattern, output):
            layers[layer].insert(db.Box(*map(int, box)))
        self.assertTrue((layers["Via1"] ^ db.Region(db.Box(4900, 900, 5100, 1100))).is_empty())
        for layer, point in (("Metal1", (2500, 1000)), ("Metal1", (5230, 1225)),
                             ("Metal2", (5230, 1225)), ("Metal2", (5000, 4000)),
                             ("Metal2", (50, 50))):
            x, y = point
            self.assertFalse((layers[layer] & db.Region(db.Box(x, y, x + 1, y + 1))).is_empty())
        self.assertLess(layers["Metal1"].bbox().top, 8000)

    def test_rewrite_adds_one_row_per_box_and_raises_the_count(self):
        source = """UNITS DISTANCE MICRONS 2000 ;
SPECIALNETS 0 ;
END SPECIALNETS
NETS 1 ;
    - kept + USE SIGNAL + FIXED Metal1 ( 1000 1000 ) ( 5000 * ) ;
END NETS
BLOCKAGES 1 ;
- LAYER Metal1
  RECT ( 0 0 ) ( 2 2 ) ;
END BLOCKAGES
END DESIGN
"""
        guarded = source.replace(
            "BLOCKAGES 1 ;\n- LAYER Metal1\n  RECT ( 0 0 ) ( 2 2 ) ;\n",
            "BLOCKAGES 3 ;\n- LAYER Metal1\n  RECT ( 0 0 ) ( 2 2 ) ;\n"
            "- LAYER Metal2\n  RECT ( 10 20 ) ( 30 40 ) ;\n"
            "- LAYER Via1\n  RECT ( 12 22 ) ( 14 24 ) ;\n",
        )
        masks = {
            "Metal2": db.Region(db.Box(10, 20, 30, 40)),
            "Via1": db.Region(db.Box(12, 22, 14, 24)),
        }
        blockages = "BLOCKAGES 1 ;\n- LAYER Metal1\n  RECT ( 0 0 ) ( 2 2 ) ;\nEND BLOCKAGES\n"
        malformed = (
            ("two sections", source.replace(blockages, "END BLOCKAGES\n" + blockages)),
            ("no count", source.replace("BLOCKAGES 1 ;\n", "")),
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tech = root / "test.lyt"
            db.Technology().save(str(tech))
            (root / "tech.lef").write_text("END LIBRARY\n")
            with unittest.mock.patch("fixture_routes.route_masks", return_value=masks):
                self.assertEqual(protect_fixed(source, root, tech), guarded)
                for name, broken in malformed:
                    with (
                        self.subTest(malformed=name),
                        self.assertRaisesRegex(ValueError, "single BLOCKAGES section"),
                    ):
                        protect_fixed(broken, root, tech)
            triangle = {
                "Metal1": db.Region(db.Polygon([db.Point(0, 0), db.Point(10, 0), db.Point(0, 10)]))
            }
            with (
                unittest.mock.patch("fixture_routes.route_masks", return_value=triangle),
                self.assertRaisesRegex(ValueError, "Nonrectangular route blockage on Metal1"),
            ):
                protect_fixed(source, root, tech)
