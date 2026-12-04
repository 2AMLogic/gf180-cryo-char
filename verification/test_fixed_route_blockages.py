"""The incremental router must see fixed wires, their bends and both via enclosures."""

from pathlib import Path
import re
import sys
import tempfile
import unittest

import klayout.db as db

FLOW = Path(__file__).resolve().parents[1] / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
from fixture_routes import protect_fixed


class FixedRouteBlockages(unittest.TestCase):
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
