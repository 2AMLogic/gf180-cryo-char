"""The way out of selector bank 30 for Kelvin site 481, measured on the committed routing input."""

import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
import unittest

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
from assemble import stream
from verification.held_layouts import held
from place_specimens import blockages
from prepare_carrier import section
from selection_power import ROUTING_DUMMY
from trial_route import RECEIVER, STAGES, findings, protect_fixed

DEVICE = FLOW / "device-carrier"
BANKS = json.loads((ROOT / "layout/selection/switch-banks.json").read_text())["banks"]
METALS = ("Metal1", "Metal2", "Metal3", "Metal4", "Metal5")
PORTS = ("F1_481", "S1_481", "F2_481", "S2_481")
# A minimum-width wire keeps half its width and one spacing from a blockage:
# the router adds its spacing to a keepout that already holds the 2 µm
# dummy-metal clearance. In DEF units of 0.5 nm, Metal2 to Metal4.
HALF, SPACING = 280, 560
NORTH = 60.0  # µm above the bank edge that counts as out of the pocket


def routing_input():
    with gzip.open(DEVICE / "input.def.gz", "rt") as f:
        return f.read()


def bank_origin(text, number):
    name = f"sw_bank_{number:02d}"
    x, y = re.search(rf"- {name} {name} \+ FIXED \( (\d+) (\d+) \) N ;", text).groups()
    return int(x), int(y)


def vss_strap_east(text, pin_x, top):
    """East edge, in DEF units, of the VSS Metal4 stripe just west of the pins."""
    edges = []
    for width, x, y1, y2 in re.findall(
        r"Metal4 (\d+) \+ SHAPE STRIPE \( (\d+) (\d+) \) \( \2 (\d+) \)",
        section(text, "SPECIALNETS")["VSS"],
    ):
        east = int(x) + int(width) // 2
        if int(y1) < top < int(y2) and east < pin_x:
            edges.append(east)
    return max(edges)


def reach(blocked, x, top, west, clearance):
    """How far north of the bank edge a wire centre starting above a pin gets."""
    window = db.Box(west, top, x + 60000, top + round(NORTH * 2000))
    free = (db.Region(window) - blocked.sized(clearance)).merged()
    start = db.Point(x, top + 1000)
    found = [p.bbox() for p in free.each() if p.inside(start)]
    return (found[0].top - top) / 2000 if found else 0.0


class Site481(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = routing_input()
        cls.count, cls.blocked = blockages(cls.text)
        x0, y0 = bank_origin(cls.text, 30)
        cls.top = y0 + 2 * BANKS["30"]["outline_nm"][3]
        pins = {name: (x, y) for name, x, y in BANKS["30"]["pins_nm"]}
        cls.pins = {name: x0 + 2 * pins[name][0] for name in PORTS}
        strap = vss_strap_east(cls.text, min(cls.pins.values()), cls.top)
        # Beside the strap: one spacing and half a wire from its edge.
        cls.west = strap + SPACING + HALF

    def test_the_four_pins_sit_at_the_bank_edge_beside_the_vss_strap(self):
        self.assertEqual(self.top / 2000, 4555.0)
        self.assertEqual(
            [x / 2000 for x in self.pins.values()], [1668.0, 1668.8, 1669.6, 1670.4]
        )
        self.assertEqual(self.west / 2000, 1665.14)
        for name, x, y in BANKS["30"]["pins_nm"]:
            if name in PORTS:
                # The 0.8 µm pin pad ends on the bank outline.
                self.assertEqual(y + 400, BANKS["30"]["outline_nm"][3])

    def test_each_kelvin_pin_of_address_481_has_a_legal_escape(self):
        for name, x in self.pins.items():
            far = {
                metal: reach(self.blocked[metal], x, self.top, self.west, HALF + SPACING)
                for metal in METALS
            }
            with self.subTest(pin=name):
                # Metal2 carries the pin and Metal3 crosses the bank row above.
                self.assertEqual((far["Metal2"], far["Metal3"]), (NORTH, NORTH))
                self.assertGreaterEqual(sum(v == NORTH for v in far.values()), 1)
            # The measurement of the recorded router finding, wire edge on the keepout.
            self.assertEqual(reach(self.blocked["Metal3"], x, self.top, self.west, HALF), NORTH)

    def test_the_banks_own_routing_fill_is_what_closed_the_pocket(self):
        for metal in ("Metal1", "Metal4", "Metal5"):
            for name, x in self.pins.items():
                with self.subTest(pin=name, metal=metal):
                    self.assertLess(reach(self.blocked[metal], x, self.top, self.west, HALF), 2.0)
        # The populated block still carries each bank's Metal2 and Metal3 fill.
        # With its 2 µm clearance back in the keepouts the same measurement
        # ends within 2 µm of the pins on every metal, as the router found.
        source = stream(held("selection").path)
        top = source.top_cell()
        window = db.Box(1600000, 4490000, 1790000, 4630000)
        for metal, number in (("Metal2", 36), ("Metal3", 42)):
            self.assertIn(number, ROUTING_DUMMY)
            fill = db.Region(top.begin_shapes_rec_overlapping(source.layer(number, 4), window))
            self.assertFalse(fill.is_empty())
            before = self.blocked[metal] + fill.sized(2000).transformed(db.ICplxTrans(2.0))
            for name, x in self.pins.items():
                with self.subTest(pin=name, metal=metal):
                    self.assertLess(reach(before, x, self.top, self.west, HALF), 2.0)

    def test_no_keepout_on_the_routing_layers_comes_from_a_selector_bank(self):
        record = json.loads((DEVICE / "placement.json").read_text())
        self.assertEqual(
            (self.count, record["inherited_dummy_keepouts"], record["specimen_dummy_keepouts"]),
            (6262, 5910, 352),
        )
        source = stream(held("selection").path)
        top = source.top_cell()
        to_def = db.ICplxTrans(2.0)
        for metal, number in (("Metal2", 36), ("Metal3", 42)):
            fill = db.Region()
            for inst in top.each_inst():
                if inst.cell.name.startswith("sw_bank_"):
                    fill += db.Region(
                        inst.cell.begin_shapes_rec(source.layer(number, 4))
                    ).transformed(inst.trans)
            self.assertGreater(fill.count(), 1000)
            # Not one of those squares is still inside a keepout of the input.
            inside = fill.transformed(to_def).inside(self.blocked[metal])
            with self.subTest(metal=metal):
                self.assertEqual(inside.count(), 0)
        for metal, number in (("Metal1", 34), ("Metal4", 46), ("Metal5", 81)):
            fill = db.Region(top.begin_shapes_rec(source.layer(number, 4))).transformed(to_def)
            with self.subTest(metal=metal):
                self.assertFalse((fill & self.blocked[metal]).is_empty())


class TrialRoute(unittest.TestCase):
    """The staged trial route recorded on this routing input."""

    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((DEVICE / "trial-routing.json").read_text())
        cls.stages = {s["stage"]: s for s in cls.record["stages"]}

    def test_record_is_bound_to_the_committed_routing_input(self):
        text = routing_input()
        placement = json.loads((DEVICE / "placement.json").read_text())
        self.assertEqual(hashlib.sha256(text.encode()).hexdigest(), placement["def_sha256"])
        self.assertEqual(self.record["placement_def_sha256"], placement["def_sha256"])
        self.assertEqual(self.record["placement_gds_sha256"], placement["gds_sha256"])
        self.assertEqual(self.record["specimen_views_sha256"], placement["specimen_views_sha256"])
        self.assertEqual(self.record["blockages"], blockages(text)[0])
        receiver = json.loads((DEVICE / "receiver-routing.json").read_text())
        self.assertEqual(self.record["receiver_reference_def_sha256"], receiver["def_sha256"])
        self.assertEqual(set(self.record["routed_metal_inside_blockages_nm2"].values()), {0})
        self.assertEqual(
            self.record["router_image"],
            "sha256:80baaa1948a240f8d394f03d80ff1762e86dd3810205dac2b9ce41896df94774",
        )
        self.assertEqual(
            hashlib.sha256((FLOW / "trial_route.py").read_bytes()).hexdigest(),
            self.record["driver_sha256"],
        )
        self.assertEqual(
            hashlib.sha256((DEVICE / "trial-route.tcl").read_bytes()).hexdigest(),
            self.record["route_script_sha256"],
        )

    def test_stage_selection_accounts_for_every_signal_of_the_input(self):
        nets = section(routing_input(), "NETS")
        self.assertEqual(len(nets), 1636)
        # The receiver stage adds two nets and re-declares seven; they are not in this input.
        counted, seen = {}, set()
        for stage in self.record["stage_order"]:
            chosen = {n for n, e in nets.items() if n not in seen and STAGES[stage](n, e)}
            counted[stage] = len(chosen)
            seen |= chosen
        self.assertEqual(seen, set(nets))
        self.assertEqual(len(RECEIVER & set(nets)), 7)
        recorded = {s: self.stages[s]["nets"] for s in self.record["stage_order"]}
        self.assertEqual(recorded["receiver"], counted["receiver"] + 2)
        del recorded["receiver"], counted["receiver"]
        self.assertEqual(recorded, counted)
        self.assertEqual(sum(self.stages[s]["nets"] for s in self.stages), 1638)

    def test_every_stage_up_to_the_passive_banks_routes_without_a_finding(self):
        for stage, nets in (
            ("receiver", 9),
            ("pad-controls", 250),
            ("oscillators-and-kelvin", 66),
            ("passives", 103),
        ):
            with self.subTest(stage=stage):
                row = self.stages[stage]
                self.assertTrue(row["detailed_routed"])
                self.assertEqual(
                    (row["nets"], row["router_drc_findings"], row["left_open"]), (nets, 0, [])
                )
        kelvin = self.stages["oscillators-and-kelvin"]
        self.assertEqual(kelvin["fixed_nets_before"], 259)
        self.assertLessEqual(set(PORTS), set(kelvin["routed"]))
        self.assertEqual(self.stages["passives"]["fixed_nets_before"], 325)

    def test_later_stages_are_recorded_as_they_ended_and_not_as_routed(self):
        # Nets, router findings, nets left open and the iteration cap. The
        # stages cut off at 12 or 16 iterations had not converged.
        self.assertEqual(
            {
                s: (r["nets"], r["router_drc_findings"], len(r["left_open"]), r["iteration_limit"])
                for s, r in self.stages.items()
                if r["router_drc_findings"]
            },
            {
                "isolated-fets": (64, 1737, 64, 12),
                "decoder": (90, 8, 2, 64),
                "array-nnative": (120, 308, 39, 16),
                "array-nthick": (168, 832, 81, 16),
                "array-pthick": (224, 2301, 153, 16),
                "array-nthin": (240, 2930, 190, 16),
                "array-pthin": (288, 3367, 244, 16),
            },
        )
        self.assertEqual(self.stages["package"]["router_drc_findings"], 0)
        self.assertEqual(self.stages["decoder"]["left_open"], ["member_enable[7]", "member_enable[9]"])
        self.assertEqual(sum(len(r["left_open"]) for r in self.stages.values()), 773)

    def test_open_nets_are_the_ones_named_in_a_router_finding(self):
        for stage, row in self.stages.items():
            with self.subTest(stage=stage):
                if not row["detailed_routed"]:
                    self.assertIn("reason", row)
                    continue
                self.assertEqual(len(row["routed"]) + len(row["left_open"]), row["nets"])
                self.assertEqual(bool(row["left_open"]), bool(row["router_drc_findings"]))
                self.assertEqual(
                    row["router_drc_findings"],
                    sum(row["findings_by_type_and_layer"].values()),
                )

    def test_findings_and_fixed_route_protection_read_the_router_formats(self):
        report = (
            "violation type: Short\n\tsrcs: net:VSS net:S2_481\n"
            "\tbbox = (1659.7200, 4554.7600) - (1664.7200, 4555.0400) on Layer Metal4\n"
        )
        self.assertEqual(
            findings(report),
            [{"type": "Short", "nets": ["S2_481", "VSS"], "obstructions": 0,
              "layer": "Metal4", "box_um": [1659.72, 4554.76, 1664.72, 4555.04]}],
        )
        with self.assertRaisesRegex(ValueError, "Unreadable"):
            findings("violation type: Short\n\tsrcs: net:S2_481\n")
        text = "BLOCKAGES 1 ;\n- LAYER Metal1\n  RECT ( 0 0 ) ( 2 2 ) ;\nEND BLOCKAGES\n"
        boxes = {"Metal2": [(10, 20, 30, 40)], "Via2": [(12, 22, 14, 24)]}
        guarded = protect_fixed(text, boxes)
        self.assertIn("BLOCKAGES 3 ;", guarded)
        self.assertIn("- LAYER Metal2\n  RECT ( 10 20 ) ( 30 40 ) ;", guarded)


if __name__ == "__main__":
    unittest.main()
