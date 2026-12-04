"""The meander bank's `klt.socket/1` descriptor and LEF abstract against the
committed GDS and the selection-bus contract (issue #115).

The LEF pin rectangles are the drawn Metal2 pin squares and the obstructions
are the drawn routing metal those pins do not claim, datatype 0 only: the
dummy fill (datatype 4) is not obstructed, as in the abstracts `klt
lef-abstract` writes for the sibling banks, and the stream's own landing
window (`layout/selection/landing.py`) keeps that fill off every pin.
"""

import json
import unittest
from pathlib import Path

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT / "design" / "meanders"
CONTRACT = ROOT / "layout" / "selection" / "bus-interface.json"
BANK = "meander_via_bank"
TERMINALS = ("F1", "S1", "F2", "S2")
PIN, LABEL = (36, 0), (36, 10)
LEF_LAYERS = {"Metal1": 34, "Metal2": 36, "Metal3": 42, "Metal4": 46, "Metal5": 81}


def nanometres(words):
    """LEF microns on a 1000-unit database, as integer nm."""
    return [round(float(v) * 1000) for v in words]


def parse_lef(text):
    """PIN ports per name as (LEF layer, region) and OBS regions per LEF layer, in nm."""
    pins, obs, pin, layer = {}, {}, None, None
    for words in (line.split() for line in text.splitlines()):
        if not words:
            continue
        if words[0] == "PIN":
            pin = words[1]
            pins[pin] = []
        elif words[0] == "LAYER":
            layer = words[1]
        elif words[0] in ("RECT", "POLYGON"):
            if words[0] == "RECT":
                region = db.Region(db.Box(*nanometres(words[1:5])))
            else:
                v = nanometres(words[1:-1])
                points = [db.Point(v[i], v[i + 1]) for i in range(0, len(v), 2)]
                region = db.Region(db.Polygon(points))
            if pin is None:
                obs[layer] = obs.get(layer, db.Region()) + region
            else:
                pins[pin].append((layer, region))
        elif pin and words[:2] == ["END", pin]:
            pin = None
    return pins, obs


class MeanderSocket(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.structures = json.loads((FAMILY / "structures.json").read_text())
        cls.contract = json.loads(CONTRACT.read_text())
        cls.socket = json.loads((FAMILY / f"{BANK}.socket.json").read_text())
        cls.pins, cls.obs = parse_lef((FAMILY / f"{BANK}.lef").read_text())
        cls.layout = db.Layout()
        cls.layout.read(str(FAMILY / f"{BANK}.gds"))
        cls.top = cls.layout.top_cell()
        cls.outline = db.Box(*cls.structures["bank"]["outline_nm"])
        cls.placed = cls.structures["bank"]["placed_codes"]

    def drawn(self, lef_layer):
        """The drawn metal (datatype 0) on a LEF layer's GDS layer, merged, fill excluded."""
        return db.Region(
            self.layout.begin_shapes(self.top, self.layout.layer(LEF_LAYERS[lef_layer], 0))
        ).merged()

    def square(self, name):
        terminal, code = name.split("_")
        return db.Box(*self.structures["codes"][code]["pins"][terminal])

    def test_socket_names_every_placed_pin_after_the_bus_contract(self):
        self.assertEqual((self.socket["schema"], self.socket["name"]), ("klt.socket/1", BANK))
        self.assertEqual(
            [round(v * 1000) for v in self.socket["outline"].values()],
            [self.outline.left, self.outline.bottom, self.outline.right, self.outline.top],
        )
        dut_pin = self.contract["naming"]["dut_pin"]
        names = [p["name"] for p in self.socket["pins"]]
        self.assertEqual(names, [f"{t}_{code}" for code in self.placed for t in TERMINALS])
        for klass in ("meander", "via_chain"):
            self.assertEqual(
                {t["bus"] for t in self.contract["classes"][klass]["terminals"]}, set(TERMINALS)
            )
        for code in self.placed:
            row = self.contract["codes"][str(code)]
            with self.subTest(code=code):
                self.assertEqual(row["status"], "built")
                self.assertEqual(
                    sorted(row["pins"][str(code)]),
                    sorted(dut_pin.format(bus=t, address=code) for t in TERMINALS),
                )
        for code, row in self.structures["codes"].items():
            if row["status"] != "built":
                self.assertFalse(any(n.endswith(f"_{int(code):03d}") for n in names), code)

    def test_socket_positions_are_the_gds_pin_squares(self):
        labels = [
            (s.text.string, s.text.trans.disp.x, s.text.trans.disp.y)
            for s in self.top.shapes(self.layout.layer(*LABEL)).each()
        ]
        squares = [
            s.bbox()
            for s in db.Region(
                self.layout.begin_shapes(self.top, self.layout.layer(*PIN))
            ).each()
        ]
        drawn = self.drawn("Metal2")
        for pin in self.socket["pins"]:
            name = pin["name"]
            box = self.square(name)
            with self.subTest(pin=name):
                self.assertEqual(
                    [round(pin["x"] * 1000), round(pin["y"] * 1000)],
                    [box.center().x, box.center().y],
                )
                self.assertEqual(pin["layer"], list(LABEL))
                at = [(x, y) for n, x, y in labels if n == name]
                self.assertEqual(at, [(box.center().x, box.center().y)])
                self.assertEqual(squares.count(box), 1)
                self.assertEqual((drawn & db.Region(box)).area(), box.area())

    def test_lef_pins_are_the_drawn_pin_squares(self):
        lef = (FAMILY / f"{BANK}.lef").read_text()
        self.assertIn("ORIGIN 0 0 ;", lef)
        self.assertIn(
            f"SIZE {self.outline.width() / 1000:.3f} BY {self.outline.height() / 1000:.3f} ;", lef
        )
        self.assertEqual(sorted(self.pins), sorted(p["name"] for p in self.socket["pins"]))
        for name, ports in self.pins.items():
            box = self.square(name)
            with self.subTest(pin=name):
                self.assertEqual([(layer, r.bbox()) for layer, r in ports], [("Metal2", box)])
                self.assertEqual((self.drawn("Metal2") & db.Region(box)).area(), box.area())

    def test_no_obstruction_covers_a_pin_or_its_approach(self):
        self.assertEqual(len(self.pins), 48)
        for name, ports in self.pins.items():
            ((_, port),) = ports
            box = port.bbox()
            approach = (
                db.Box(box.left, box.top, box.right, self.outline.top)
                if box.bottom > self.outline.center().y
                else db.Box(box.left, self.outline.bottom, box.right, box.bottom)
            )
            for layer in ("Metal2", "Metal3"):
                with self.subTest(pin=name, layer=layer):
                    obs = self.obs.get(layer, db.Region())
                    self.assertFalse(any((port - db.Region(s)).is_empty() for s in obs.each()))
                    self.assertEqual((obs & port).area(), 0)
                    self.assertEqual((obs & db.Region(approach)).area(), 0)
        # The empty band between the top pins and the outline, and the one
        # below the bottom pins, carry no Metal2 or Metal3 obstruction at all.
        for band in (
            db.Box(0, 48000, self.outline.right, self.outline.top),
            db.Box(0, 0, self.outline.right, 1000),
        ):
            for layer in ("Metal2", "Metal3"):
                with self.subTest(band=str(band), layer=layer):
                    self.assertEqual((self.obs.get(layer, db.Region()) & db.Region(band)).area(), 0)

    def test_obstructions_are_the_drawn_metal_the_pins_do_not_claim(self):
        claimed = db.Region([port.bbox() for ports in self.pins.values() for _, port in ports])
        self.assertEqual(
            set(self.obs), {layer for layer in LEF_LAYERS if not self.drawn(layer).is_empty()}
        )
        for layer, obs in self.obs.items():
            drawn = self.drawn(layer)
            with self.subTest(layer=layer):
                self.assertTrue((obs.merged() - drawn).is_empty())
                self.assertTrue(((drawn - claimed) - obs.merged()).is_empty())
                for shape in obs.each():
                    self.assertGreater((db.Region(shape) & drawn).area(), 0)
