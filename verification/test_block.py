"""The device characterization block the shared Run 3 die places (issues #405, #257)."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from layout import netlist
from layout.block import build, fill, fit, floorplan, interface, receiver
from layout.block import macros as catalogue
from layout import records
from layout.lef import parse_macro
from held_layouts import held

ROOT = Path(__file__).resolve().parents[1]
BLOCK = ROOT / "layout/block"
METALS = (34, 36, 42, 46, 81)
VIAS = ((35, 34, 36), (38, 36, 42), (40, 42, 46), (41, 46, 81))


def _reached(metal: dict, cuts: dict, layer: int, start) -> dict:
    """What ``start`` touches on ``layer``, through every via that joins the layers."""
    import klayout.db as db

    found = {layer: metal[layer].interacting(start).merged()}
    again = True
    while again:
        again = False
        for cut, below, above in VIAS:
            for source, target in ((below, above), (above, below)):
                if source not in found:
                    continue
                through = cuts[cut].interacting(found[source])
                if through.is_empty():
                    continue
                grown = metal[target].interacting(through).merged()
                if not (grown - found.get(target, db.Region())).is_empty():
                    found[target] = (found.get(target, db.Region()) | grown).merged()
                    again = True
    return found


def _probe(point):
    import klayout.db as db

    return db.Region(db.Box(point.x - 1, point.y - 1, point.x + 1, point.y + 1))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ContractTests(unittest.TestCase):
    def test_the_contract_names_the_block_its_region_and_its_pins(self):
        contract = interface.load()
        self.assertEqual(contract["schema"], interface.SCHEMA)
        self.assertEqual(contract["top"], "cryo_char_block")
        self.assertEqual(contract["region"]["name"], "cryo-char")
        self.assertEqual((contract["outline_um"]["width"], contract["outline_um"]["height"]), (3048, 1000))
        names = interface.pin_names(contract)
        self.assertEqual(len(names), 28)
        self.assertEqual(len(set(names)), 28)
        self.assertEqual(names[:9], ["S1", "F1", "F2", "S2", "F3", "S3", "F4", "S4", "GUARD"])
        self.assertEqual(contract["pin_order"]["south"][0], "RO_READ")
        self.assertIn("RO_OUT", contract["pin_order"]["south"])
        self.assertIn("READY", contract["pin_order"]["south"])
        read = contract["pins"]["RO_READ"]
        self.assertEqual((read["side"], read["layer"], read["direction"], read["bound"]),
                         ("S", "Metal2", "INPUT", "dut_ro_bank.read"))
        self.assertIn("SEL1[4]", read["shared"])
        for name in names:
            spec = contract["pins"][name]
            self.assertIn(spec["side"], ("N", "S", "E"))
            self.assertIn(spec["layer"], ("Metal2", "Metal4", "Metal5"))
            self.assertEqual(spec["side"] == "N", name in contract["pin_order"]["north"])
            self.assertEqual(spec["side"] == "S", name in contract["pin_order"]["south"])
        self.assertEqual(contract["pins"]["VDD"]["use"], "POWER")
        self.assertEqual(contract["pins"]["VSS"]["use"], "GROUND")
        self.assertEqual(contract["scenarios"]["region"]["cut"], [454, 455])
        self.assertEqual(contract["scenarios"]["full"]["cut"], [])
        self.assertEqual(contract["oscillator_mode"]["status"], "bound-unratified")
        self.assertEqual(contract["oscillator_mode"]["source_decision_status"], "proposed")
        self.assertEqual(contract["oscillator_mode"]["mode_pin"], "RO_READ")
        self.assertTrue(contract["oscillator_mode"]["reset_default"].startswith("0"))
        self.assertIn("inv_1", contract["oscillator_mode"]["complement"])
        self.assertEqual(contract["pins"]["RO_EN"]["bound"], "ctrl.ro_en")
        self.assertEqual(contract["supply_bindings"]["ro_mode_inv"], {"VDD": "VDD", "VSS": "VSS"})

    def test_the_north_pins_stand_under_the_shared_die_pads_in_pad_order(self):
        contract = interface.load()
        x = interface.north_pin_x(contract)
        self.assertEqual(sorted(x), sorted(contract["pin_order"]["north"]))
        west_to_east = [bus for bus, _ in sorted(x.items(), key=lambda item: item[1])]
        self.assertEqual(west_to_east, contract["pin_order"]["north"])
        for bus, at in x.items():
            self.assertTrue(0 < at < 3_048_000, bus)
        self.assertEqual(x["GUARD"] - x["S1"], 1_620_000)

    def test_the_supply_pins_reach_both_edges_and_overlap_their_rings(self):
        import klayout.db as db

        width, height = 3_048_000, 1_000_000
        segments = interface.supply_segments(width, height)
        self.assertEqual(len(segments), 16)
        rings = interface.rings(width, height)
        metal = {net: ring for net, ring, _ in rings}
        for net, box in segments:
            self.assertTrue(box.left == 0 or box.right == width, (net, box))
            self.assertFalse((metal[net] & db.Region(box)).is_empty())
            self.assertGreater(box.top, box.bottom)
        self.assertEqual([net for net, _, _ in rings], ["VSS", "VDD"])
        ring_width = interface.RING_WIDTH_NM
        for net, ring, inset in rings:
            self.assertEqual(ring.bbox(), db.Box(inset, inset, width - inset, height - inset))
            inside = db.Box(inset + ring_width, inset + ring_width, width - inset - ring_width, height - inset - ring_width)
            self.assertTrue((ring & db.Region(inside)).is_empty(), net)
            outer_w, outer_h = width - 2 * inset, height - 2 * inset
            self.assertEqual(ring.area(), outer_w * outer_h - (outer_w - 2 * ring_width) * (outer_h - 2 * ring_width))


class CatalogueTests(unittest.TestCase):
    def test_the_catalogue_holds_the_forty_five_masters_at_their_abstracts_sizes(self):
        macros = catalogue.catalogue()
        self.assertEqual(len(macros), 45)
        by_group = catalogue.groups(macros)
        self.assertEqual({g: len(m) for g, m in by_group.items()},
                         {"controller": 1, "selection": 29, "mim": 4, "specimen": 11})
        ctrl = macros["cryo_char_ctrl"]
        self.assertEqual((ctrl.width_nm, ctrl.height_nm), (249_470, 249_470))
        self.assertIn("clk", ctrl.pins)
        self.assertEqual(macros["mim_454"].codes, (454,))
        self.assertEqual((macros["mim_455"].width_nm, macros["mim_455"].height_nm), (940_800, 785_000))
        thin = macros["dut_array_nthin"]
        self.assertEqual(thin.codes, tuple(range(1, 81)))
        self.assertTrue(thin.by_origin)
        self.assertEqual(macros["dut_ro_bank"].supplies(), {"vprog": "VDD", "vsub": "VSS"})
        self.assertEqual(macros["dut_isofet_bank"].supplies(), {"VDD": "VDD", "VSS": "VSS"})
        self.assertEqual(macros["sw_bank_00"].supplies(), {"vdd": "VDD", "vss": "VSS"})
        self.assertEqual(sorted(macros["dut_area_diode_bank"].codes), [445, 446, 450, 451])
        self.assertFalse(macros["mim_452"].by_origin)


class FloorplanTests(unittest.TestCase):
    def setUp(self):
        self.contract = interface.load()
        self.macros = catalogue.catalogue()

    def _boxes(self, placed):
        import klayout.db as db

        boxes = {}
        for name, (x, y) in placed.macros.items():
            macro = self.macros[name]
            boxes[name] = db.Box(x, y, x + macro.width_nm, y + macro.height_nm)
        return boxes

    def test_def_import_resolves_every_instance_and_physical_port(self):
        import klayout.db as db

        for scenario in ("region", "full"):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as tmp:
                plan = floorplan.place(scenario, self.macros, self.contract)
                path = BLOCK / "cryo_char_block.def"
                if scenario == "full":
                    path = Path(tmp) / "full.def"
                    _, _, pins, bound = build.assemble(plan, self.macros, self.contract)
                    build.write_def(path, plan, self.macros, self.contract, pins, bound)
                else:
                    abstract = parse_macro(BLOCK / "cryo_char_block.lef")
                    pins = {name: [db.Box(*rect) for _, _, rect in ports]
                            for name, ports in abstract["pins"].items()}
                options = db.LoadLayoutOptions()
                config = options.lefdef_config
                config.read_lef_with_def = False
                config.macro_resolution_mode = 1  # use the LEF shapes, including macros with FOREIGN
                config.lef_files = sorted({str(self.macros[name].lef) for name in plan.kept}
                                          | {str(path) for path in receiver.abstracts().values()})
                config.produce_pins = True
                config.produce_labels = True
                config.pin_property_name = "pin"
                options.lefdef_config = config
                layout = db.Layout()
                layout.read(str(path), options)
                top = layout.cell(self.contract["top"])
                cells = [i.cell for i in top.each_inst()]
                self.assertCountEqual([cell.name for cell in cells],
                                      [self.macros[name].lef_master for name in plan.kept]
                                      + [cell.master for cell in receiver.plan(plan, self.macros).cells.values()])
                for cell in cells:
                    self.assertFalse(cell.is_ghost_cell() or cell.is_empty(), cell.name)

                labels = set()
                shapes = []
                for index in layout.layer_indices():
                    layer = layout.get_info(index).name
                    for shape in top.shapes(index).each():
                        if layer.endswith(".PIN"):
                            shapes.append((shape.property("pin"), layer.removesuffix(".PIN"), shape.bbox()))
                        if layer.endswith(".LABEL") and shape.is_text():
                            labels.add((shape.text.string, layer.removesuffix(".LABEL")))
                expected = [(name, self.contract["pins"][name]["layer"], box)
                            for name, boxes in pins.items() for box in boxes]
                self.assertCountEqual(shapes, expected)
                self.assertEqual(labels, {(name, layer) for name, layer, _ in expected})
                declarations = path.read_text().split("END PINS")[0]
                for name, spec in self.contract["pins"].items():
                    self.assertIn(f"- {name} + NET {name} + DIRECTION {spec['direction']} + USE {spec['use']}\n",
                                  declarations)

    def test_the_region_scenario_fits_every_macro_it_keeps_inside_the_outline(self):
        placed = floorplan.place("region", self.macros, self.contract)
        self.assertEqual((placed.width_nm, placed.height_nm), (3_048_000, 1_000_000))
        self.assertEqual(len(placed.kept), 43)
        self.assertNotIn("mim_454", placed.kept)
        self.assertNotIn("mim_455", placed.kept)
        self.assertIn("mim_452", placed.kept)
        boxes = self._boxes(placed)
        outline = (0, 0, placed.width_nm, placed.height_nm)
        for name, box in boxes.items():
            self.assertGreaterEqual(box.left, 0, name)
            self.assertGreaterEqual(box.bottom, 0, name)
            self.assertLessEqual(box.right, outline[2], name)
            self.assertLessEqual(box.top, outline[3], name)
        names = sorted(boxes)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                first, second = boxes[a], boxes[b]
                gap = max(first.left - second.right, second.left - first.right,
                          first.bottom - second.top, second.bottom - first.top)
                self.assertGreaterEqual(gap, floorplan.GAP_NM, (a, b))

    def test_the_controller_sits_at_the_south_of_its_column_and_the_banks_at_the_north(self):
        placed = floorplan.place("region", self.macros, self.contract)
        self.assertEqual(placed.macros["cryo_char_ctrl"][1], floorplan.SOUTH_MARGIN_NM)
        core = placed.bands[0]
        self.assertEqual(core["name"], "core")
        banks = placed.bands[-1]
        self.assertEqual(banks["name"], "banks")
        self.assertEqual(len(banks["rows"]), 3)
        self.assertEqual({n for r in banks["rows"] for n in r["macros"]} | set(floorplan.CORE_COLUMNS[7][3]) |
                         set(floorplan.CORE_COLUMNS[7][4]),
                         {n for n in placed.kept if n.startswith("sw_bank_")})
        north_margin = placed.height_nm - banks["bottom_nm"] - banks["height_nm"]
        self.assertGreaterEqual(north_margin, floorplan.NORTH_MARGIN_MIN_NM)
        self.assertGreater(north_margin, interface.BUS_PIN_LENGTH_NM + 40_000)

    def test_the_full_scenario_sheds_nothing_and_needs_a_taller_outline(self):
        placed = floorplan.place("full", self.macros, self.contract)
        self.assertEqual(len(placed.kept), 45)
        self.assertEqual(placed.cut, ())
        self.assertEqual(placed.width_nm, 3_048_000)
        self.assertGreater(placed.height_nm, 1_000_000)
        self.assertEqual([b["name"] for b in placed.bands], ["core", "perimeter-mim", "banks"])
        self.assertEqual(placed.bands[1]["height_nm"], 785_000)
        with self.assertRaises(ValueError):
            floorplan.place("no-such-scenario", self.macros, self.contract)

    def test_the_receiver_abstracts_describe_the_foundry_cells_the_controller_holds(self):
        abstracts = receiver.abstracts()
        self.assertEqual(sorted(abstracts), sorted([receiver.INVERTER_MASTER, receiver.TAP_MASTER]))
        for master, path in abstracts.items():
            self.assertEqual(parse_macro(path, master)["size_nm"][1], 3920)
        inverter = parse_macro(abstracts[receiver.INVERTER_MASTER], receiver.INVERTER_MASTER)
        self.assertEqual(sorted(inverter["pins"]), ["I", "VDD", "VSS", "ZN"])
        self.assertEqual(inverter["pins"]["I"], [("Metal1", "RECT", (710, 1200, 1035, 2200))])
        self.assertEqual(parse_macro(abstracts[receiver.TAP_MASTER], receiver.TAP_MASTER)["pins"].keys(), {"VDD", "VSS"})

    def test_a_cut_code_no_mim_serves_is_refused(self):
        contract = json.loads(interface.CONTRACT.read_text())
        contract["scenarios"]["odd"] = {"cut": [123], "outline_um": None}
        with self.assertRaises(ValueError):
            floorplan.place("odd", self.macros, contract)


class FitStudyTests(unittest.TestCase):
    def test_the_committed_study_replays_from_the_catalogue_and_the_contract(self):
        committed = json.loads((BLOCK / "fit-study.json").read_text())
        self.assertEqual(committed, fit.study())
        region = committed["scenarios"]["region"]
        self.assertTrue(region["fits_region"])
        self.assertEqual(region["cut_codes"], [454, 455])
        self.assertLess(region["footprint_share"], 0.5)
        full = committed["scenarios"]["full"]
        self.assertFalse(full["fits_region"])
        self.assertGreater(full["outline_um"]["height"], 1_500)
        for retained, cut in ((454, 455), (455, 454)):
            single = committed["scenarios"][f"keep_{retained}"]
            self.assertEqual(single["cut_codes"], [cut])
            self.assertEqual(single["macros"], 44)
            self.assertEqual(single["outline_um"], {"width": 3048, "height": 1830})
        self.assertEqual(committed["groups"]["mim"]["codes"], [452, 453, 454, 455])
        perimeter = committed["groups"]["mim"]["footprint_um2"] - 2 * 286_800 * 130_000 / 1e6
        self.assertAlmostEqual(perimeter / committed["footprint_um2"]["all_macros"], 0.5165, places=3)


class FillTests(unittest.TestCase):
    @staticmethod
    def placement_of(layout, name):
        """The lower-left corner of a macro's box in the block, as placed."""
        import klayout.db as db

        top = layout.cell("cryo_char_block")
        instance = next(i for i in top.each_inst() if i.cell.name == name)
        cell_box = instance.cell.bbox()
        return instance.trans.disp.x - cell_box.left, instance.trans.disp.y - cell_box.bottom

    def test_wrap_pads_the_deck_s_border_and_transplant_brings_the_fill_back(self):
        import klayout.db as db

        with tempfile.TemporaryDirectory() as tmp:
            stream = Path(tmp) / "block.gds"
            stream.write_bytes(held("block").raw())
            wrapped = Path(tmp) / "wrap.gds"
            fill.wrap(stream, wrapped)
            layout = db.Layout()
            layout.read(str(wrapped))
            self.assertEqual([c.name for c in layout.top_cells()], [fill.WRAPPER])
            wrapper = layout.cell(fill.WRAPPER)
            boundary = db.Region(wrapper.shapes(layout.layer(*fill.BOUNDARY)))
            self.assertEqual(boundary.bbox(), db.Box(-fill.PAD_NM, -fill.PAD_NM, 3_048_000 + fill.PAD_NM, 1_000_000 + fill.PAD_NM))
            self.assertEqual([i.cell.name for i in wrapper.each_inst()], ["cryo_char_block"])

            # A deck's fill: fill cells instanced in the wrapper, one through a
            # child cell, one of whose shapes reaches past the block's edge.
            unit = layout.create_cell("COMP_fill_cell")
            unit.shapes(layout.layer(22, 4)).insert(db.Box(0, 0, 400, 400))
            comp = layout.create_cell("COMP_FILL")
            comp.insert(db.CellInstArray(unit.cell_index(), db.Trans(1_000, 1_000)))
            comp.insert(db.CellInstArray(unit.cell_index(), db.Trans(-200, 500)))
            comp.shapes(layout.layer(22, 4)).insert(db.Box(3_000_000, 500_000, 3_000_400, 500_400))
            wrapper.insert(db.CellInstArray(comp.cell_index(), db.Trans()))
            # DPF.1: the deck's own COMP fill covers one poly2 fill shape, the
            # block's dummy COMP inside a macro covers another, and a third is
            # covered by neither.
            comp.shapes(layout.layer(22, 4)).insert(db.Box(3_000, 3_000, 3_200, 3_200))
            bank = layout.cell("dut_ro_bank")
            bank.shapes(layout.layer(22, 4)).insert(db.Box(9_000, 9_000, 9_400, 9_400))
            for name, layer in fill.FILL_LAYERS.items():
                if name != "COMP_FILL":
                    cell = layout.create_cell(name)
                    cell.shapes(layout.layer(layer, 4)).insert(db.Box(3_000, 3_000, 3_200, 3_200))
                    if name == "POLY2_FILL":
                        x, y = self.placement_of(layout, "dut_ro_bank")
                        cell.shapes(layout.layer(layer, 4)).insert(db.Box(x + 9_100, y + 9_100, x + 9_300, y + 9_300))
                        cell.shapes(layout.layer(layer, 4)).insert(db.Box(5_000, 5_000, 5_200, 5_200))
                    wrapper.insert(db.CellInstArray(cell.cell_index(), db.Trans()))
            filled_wrap = Path(tmp) / "wrap.filled.gds"
            layout.write(str(filled_wrap))
            filled = Path(tmp) / "filled.gds"
            counts = fill.transplant(filled_wrap, filled)
            self.assertEqual(sorted(counts), sorted(fill.FILL_LAYERS))
            self.assertEqual(counts["COMP_FILL"], {"kept": 3, "dropped_at_edge": 1, "dropped_uncovered": 0})
            self.assertEqual(counts["METAL1_FILL"], {"kept": 1, "dropped_at_edge": 0, "dropped_uncovered": 0})
            self.assertEqual(counts["POLY2_FILL"], {"kept": 2, "dropped_at_edge": 0, "dropped_uncovered": 1})
            layout = db.Layout()
            layout.read(str(filled))
            self.assertEqual([c.name for c in layout.top_cells()], ["cryo_char_block"])
            top = layout.cell("cryo_char_block")
            self.assertIsNone(layout.cell(fill.WRAPPER))
            self.assertTrue(top.shapes(layout.layer(*fill.BOUNDARY)).is_empty())
            self.assertEqual(sorted(i.cell.name for i in top.each_inst() if i.cell.name.endswith("_FILL")),
                             sorted(fill.FILL_LAYERS))
            self.assertEqual(top.bbox(), db.Box(0, 0, 3_048_000, 1_000_000))
            self.assertEqual(len([i for i in top.each_inst() if not i.cell.name.endswith("_FILL")]), 45)

            # A fill cell emptied at the edge, and a stream that is no wrapper, are refused.
            layout = db.Layout()
            layout.read(str(filled_wrap))
            layout.cell("COMP_FILL").clear()
            empty = Path(tmp) / "empty.gds"
            layout.write(str(empty))
            with self.assertRaises(ValueError):
                fill.transplant(empty, Path(tmp) / "x.gds")
            with self.assertRaises(ValueError):
                fill.wrap(wrapped, Path(tmp) / "again.gds")


class NetlistBlockTests(unittest.TestCase):
    PINS = {"VDD": "VDD", "VSS": "VSS", "clk": "clk", "a": "a", "b": "b", "c": "c"}
    PINS_CTRL = {"cryo_char_ctrl": ["VDD", "VSS", "clk", "a", "b", "c"], "leaf": ["p", "q"]}

    def _def(self, nets):
        return (
            "COMPONENTS 2 ;\n - ctrl cryo_char_ctrl + FIXED ( 1000 2000 ) N ;\n - u1 leaf + FIXED ( 0 0 ) N ;\n"
            "END COMPONENTS\nNETS %d ;\n%sEND NETS\nSPECIALNETS 0 ;\nEND SPECIALNETS\n" % (len(nets), nets)
        )

    def test_a_def_port_is_read_once_and_must_carry_its_own_name(self):
        defn = netlist.read_def(self._def(
            " - CLK ( PIN CLK ) ( ctrl clk ) + USE SIGNAL ;\n - F1 ( PIN F1 ) + USE SIGNAL ;\n"
            " - CLK ( PIN CLK ) ( ctrl a ) ;\n"))
        self.assertEqual(defn["ports"], ["CLK", "F1"])
        self.assertEqual(defn["nets"], {"CLK": [("ctrl", "clk"), ("ctrl", "a")]})
        with self.assertRaises(netlist.NetlistError):
            netlist.read_def(self._def(" - CLK ( PIN CLKA ) + USE SIGNAL ;\n"))

    def test_the_reference_names_the_block_top_and_its_boundary_pins(self):
        defn = netlist.read_def(self._def(" - CLK ( PIN CLK ) ( ctrl clk ) + USE SIGNAL ;\n - F1 ( PIN F1 ) ;\n"))
        text = netlist.emit(defn, self.PINS_CTRL, [], top="cryo_char_block")
        self.assertTrue(text.startswith("* cryo_char_block reference netlist"))
        self.assertIn(".subckt cryo_char_block CLK F1", text)
        self.assertIn("Xctrl n1 n2 CLK n3 n4 n5 cryo_char_ctrl", text)
        self.assertIn("Xu1 n6 n7 leaf", text)
        self.assertIn("boundary pins 2", text)

    def test_break_opens_the_controller_pin_on_the_block(self):
        defn = netlist.read_def(self._def(" - CLK ( PIN CLK ) ( ctrl clk ) + USE SIGNAL ;\n"))
        text = netlist.emit(defn, self.PINS_CTRL, [], break_pin=("ctrl", "clk"), top="cryo_char_block")
        self.assertIn("Xctrl n1 n2 open_ctrl_clk n4 n5 n6 cryo_char_ctrl", text)

    def test_joined_pins_share_one_net_and_follow_a_def_net(self):
        defn = netlist.read_def(self._def(" - N ( PIN N ) ( u1 p ) + USE SIGNAL ;\n"))
        joined = {"leaf": [["p", "q"]], "cryo_char_ctrl": [["a", "b"]]}
        text = netlist.emit(defn, self.PINS_CTRL, [], joined=joined, top="cryo_char_block")
        self.assertIn("Xctrl n1 n2 n3 joined_ctrl_1 joined_ctrl_1 n4 cryo_char_ctrl", text)
        self.assertIn("Xu1 N N leaf", text)
        self.assertIn("pins joined inside a master 2", text)
        with self.assertRaises(netlist.NetlistError):
            netlist.emit(defn, self.PINS_CTRL, [], joined={"cryo_char_ctrl": [["clk", "nope"]]}, top="t")
        with self.assertRaises(netlist.NetlistError):
            netlist.emit(defn, self.PINS_CTRL, [], joined={"absent": [["a", "b"]]}, top="t")

    def test_two_instances_have_independent_joined_nets_and_open_controls(self):
        defn = netlist.read_def(self._def("").replace("ctrl cryo_char_ctrl", "a leaf"))
        pins = {"leaf": ["p", "q"]}
        joined = {"leaf": [["p", "q"]]}
        text = netlist.emit(defn, pins, [], joined=joined)
        self.assertIn("Xa joined_a_1 joined_a_1 leaf", text)
        self.assertIn("Xu1 joined_u1_1 joined_u1_1 leaf", text)
        defn["nets"] = {"N": [("a", "p")]}
        text = netlist.emit(defn, pins, [], joined=joined, break_pin=("a", "p"))
        self.assertIn("Xa open_a_p N leaf", text)
        self.assertIn("Xu1 joined_u1_1 joined_u1_1 leaf", text)

    def test_a_declared_group_must_be_backed_by_one_conductor(self):
        cells = {"m": ["a", "b", "c", "d"]}
        conductors = {"m": [["a", "b", "d"], ["c"]]}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "groups.json"
            path.write_text(json.dumps({"_comment": "x", "m": [["a", "b"]]}))
            self.assertEqual(netlist.declared_groups(path, conductors, cells), {"m": [["a", "b"]]})
            for bad in ({"m": [["a", "c"]]}, {"m": [["a"]]}, {"m": [["a", "b"], ["b", "d"]]},
                        {"m": [["a", "zz"]]}, {"other": [["a", "b"]]}):
                path.write_text(json.dumps(bad))
                with self.assertRaises(netlist.NetlistError):
                    netlist.declared_groups(path, conductors, cells)

    def test_the_request_takes_its_top_from_the_pins_document(self):
        request = netlist.request({"abstract_cells": ["m"], "top": "cryo_char_block"}, "n.spice", "b.gds")
        self.assertEqual(request["layout"]["top"], "cryo_char_block")
        self.assertEqual(request["reference"]["top"], "cryo_char_block")
        self.assertEqual(request["layout"]["file"], "b.gds")
        die = netlist.request({"abstract_cells": ["m"]}, "n.spice")
        self.assertEqual(die["layout"]["top"], netlist.TOP)


class CommittedBlockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import klayout.db as db

        cls.manifest = json.loads((BLOCK / "manifest.json").read_text())
        cls.contract = interface.load()
        with tempfile.TemporaryDirectory() as tmp:
            stream = Path(tmp) / "block.gds"
            stream.write_bytes(held("block").raw())
            cls.gds_sha256 = _sha(stream)
            cls.layout = db.Layout()
            cls.layout.read(str(stream))
        cls.top = cls.layout.cell(cls.contract["top"])
        cls.macros = catalogue.catalogue()
        cls.mode = receiver.plan(floorplan.place("region", cls.macros, cls.contract), cls.macros)

    def _stream(self, *names: str):
        """The top's metal and via cuts with the named instances' flattened into it, by layer."""
        import klayout.db as db

        metal = {n: db.Region(self.top.shapes(self.layout.layer(n, 0))) for n in METALS}
        cuts = {n: db.Region(self.top.shapes(self.layout.layer(n, 0))) for n, _, _ in VIAS}
        for inst in self.top.each_inst():
            if inst.cell.name in names:
                for n in metal:
                    metal[n] |= db.Region(inst.cell.begin_shapes_rec(self.layout.layer(n, 0))).transformed(inst.trans)
                for n in cuts:
                    cuts[n] |= db.Region(inst.cell.begin_shapes_rec(self.layout.layer(n, 0))).transformed(inst.trans)
        return {n: r.merged() for n, r in metal.items()}, {n: r.merged() for n, r in cuts.items()}

    def _labels(self, instance: str, layer: tuple[int, int]) -> dict:
        """The named master's labels on ``layer``, in the block."""
        import klayout.db as db

        found = {}
        for inst in self.top.each_inst():
            if inst.cell.name != instance:
                continue
            for shape in inst.cell.shapes(self.layout.layer(*layer)).each():
                if shape.is_text():
                    found[shape.text.string] = _probe(inst.trans * db.Point(shape.text.x, shape.text.y))
        return found

    def test_the_manifest_binds_the_committed_files_by_digest(self):
        files = self.manifest["files"]
        self.assertEqual(self.gds_sha256, files["gds"]["sha256"])
        if files["gds"]["path"].endswith(".gz"):  # Git-held: the committed gzip is bound too
            self.assertEqual(_sha(BLOCK / "cryo_char_block.gds.gz"), files["gds"]["gzip_sha256"])
        else:
            self.assertEqual(held("block").revision.manifest, ROOT / files["gds"]["stored"])
        for name in ("lef", "def", "reference", "request", "pins"):
            self.assertEqual(_sha(BLOCK / files[name]["path"]), files[name]["sha256"], name)
        self.assertEqual(self.manifest["schema"], build.SCHEMA_MANIFEST)
        self.assertEqual(self.manifest["scenario"], "region")
        self.assertEqual(self.manifest["cut_codes"], [454, 455])
        self.assertEqual(self.manifest["sources"]["pin_groups"]["sha256"], _sha(BLOCK / "pin-groups.json"))
        for name, macro in self.manifest["macros"].items():
            self.assertEqual(_sha(ROOT / macro["source"]["path"]), macro["source"]["sha256"], name)
            self.assertEqual(_sha(ROOT / macro["lef"]["path"]), macro["lef"]["sha256"], name)

    def test_the_gds_and_the_lef_agree_on_the_top_cell_and_the_outline(self):
        self.assertEqual([c.name for c in self.layout.top_cells()], ["cryo_char_block"])
        self.assertEqual(self.layout.dbu, 0.001)
        box = self.top.bbox()
        self.assertEqual((box.left, box.bottom, box.right, box.top), (0, 0, 3_048_000, 1_000_000))
        abstract = parse_macro(BLOCK / "cryo_char_block.lef")
        self.assertEqual(abstract["size_nm"], (3_048_000, 1_000_000))
        self.assertEqual(abstract["origin_nm"], (0, 0))
        self.assertEqual(set(abstract["obs"]), {"Metal1", "Metal2", "Metal3", "Metal4", "Metal5"})

    def test_every_macro_the_manifest_names_is_placed_where_it_says(self):
        placed = {}
        for inst in self.top.each_inst():
            placed[inst.cell.name] = inst
        receiver_cells = {entry["master"]: entry for entry in self.manifest["receiver"]["cells"].values()}
        self.assertEqual(set(placed), set(self.manifest["macros"]) | set(receiver_cells))
        self.assertEqual(len(placed), 45)
        self.assertEqual(len(self.manifest["macros"]), 43)
        for master, entry in receiver_cells.items():
            origin = placed[master].trans.disp
            self.assertEqual((origin.x, origin.y), tuple(entry["origin_nm"]), master)
            box = placed[master].bbox()
            self.assertEqual((box.left + 430, box.bottom + 430), tuple(entry["lower_left_nm"]), master)
            self.assertEqual((box.width(), box.height()), (entry["size_nm"][0] + 860, entry["size_nm"][1] + 860), master)
            self.assertEqual(placed[master].trans.to_s().split()[0], "m90", master)
        for name, inst in placed.items():
            if name not in self.manifest["macros"]:
                continue
            entry = self.manifest["macros"][name]
            box = inst.bbox()
            origin = inst.trans.disp
            if entry["master"].startswith("dut_"):
                self.assertEqual((origin.x, origin.y), tuple(entry["lower_left_nm"]), name)
                self.assertGreaterEqual(box.left, entry["lower_left_nm"][0], name)
            else:
                self.assertEqual((box.left, box.bottom), tuple(entry["lower_left_nm"]), name)
            self.assertEqual((box.width(), box.height()) <= tuple(entry["size_nm"]) or
                             (box.width(), box.height()) == tuple(entry["size_nm"]), True, name)

    def test_the_pins_are_the_contract_s_on_their_sides_layers_and_bound_to_the_controller(self):
        import klayout.db as db

        labels = {}
        for number, layer in ((34, "Metal1"), (36, "Metal2"), (42, "Metal3"), (46, "Metal4"), (81, "Metal5")):
            for shape in self.top.shapes(self.layout.layer(number, 10)).each():
                if shape.is_text():
                    labels[shape.text.string] = (layer, shape.text.x, shape.text.y)
        names = interface.pin_names(self.contract)
        self.assertEqual(sorted(labels), sorted(names))
        height = self.manifest["outline_um"]["height"] * 1000
        width = self.manifest["outline_um"]["width"] * 1000
        for name in names:
            spec = self.contract["pins"][name]
            layer, x, y = labels[name]
            self.assertEqual(layer, spec["layer"], name)
            if name in ("VDD", "VSS"):
                self.assertLess(min(x, y, width - x, height - y), 30_000, name)
            else:
                self.assertTrue({"N": y > height - 30_000, "S": y < 30_000}[spec["side"]], (name, x, y))
            metal = db.Region(self.top.shapes(self.layout.layer(*{
                "Metal2": interface.METAL2, "Metal4": interface.METAL4, "Metal5": interface.METAL5}[layer])))
            self.assertFalse(metal.interacting(db.Region(db.Box(x - 1, y - 1, x + 1, y + 1))).is_empty(), name)
        abstract = parse_macro(BLOCK / "cryo_char_block.lef", "cryo_char_block")
        self.assertEqual(sorted(abstract["pins"]), sorted(names))
        for name in names:
            spec = self.contract["pins"][name]
            ports = abstract["pins"][name]
            self.assertTrue(ports, name)
            self.assertEqual({layer for layer, _, _ in ports}, {spec["layer"]}, name)
            for layer, _, (x1, y1, x2, y2) in ports:
                metal = db.Region(self.top.shapes(self.layout.layer(*{
                    "Metal2": interface.METAL2, "Metal4": interface.METAL4, "Metal5": interface.METAL5}[layer])))
                self.assertTrue((metal & db.Region(db.Box(x1, y1, x2, y2))).area() >= (x2 - x1) * (y2 - y1) * 0.99, name)
        self.assertEqual(len(abstract["pins"]["VDD"]), 8)
        self.assertEqual(len(abstract["pins"]["VSS"]), 8)

    def test_external_supply_routes_follow_the_published_ports_to_separate_rings(self):
        import klayout.db as db

        lef = parse_macro(BLOCK / "cryo_char_block.lef")
        width = lef["size_nm"][0]
        metal5 = db.Region(self.top.shapes(self.layout.layer(81, 0))).merged()
        rings = sorted(metal5.each(), key=lambda poly: poly.bbox().left)
        self.assertEqual(len(rings), 2)
        via4 = db.Region(self.top.shapes(self.layout.layer(41, 0)))
        for net, number in (("VSS", 81), ("VDD", 46)):
            layer = "Metal5" if net == "VSS" else "Metal4"
            obs = db.Region()
            for _, coords in lef["obs"][layer]:
                obs.insert(db.Box(*coords))
            drawn = db.Region(self.top.begin_shapes_rec(self.layout.layer(number, 0))).merged()
            for _, _, coords in lef["pins"][net]:
                port = db.Box(*coords)
                west = port.left == 0
                self.assertTrue(west or port.right == width)
                y = port.center().y
                # A 2 µm wide host stripe crossing the outline into this port.
                route = db.Region(db.Box(-5_000 if west else width - 2_000, y - 1_000,
                                         2_000 if west else width + 5_000, y + 1_000))
                self.assertTrue((route.sized(500) & obs).is_empty(), (net, port))
                self.assertTrue((db.Region(port) - drawn).is_empty())
                conductor = drawn.interacting(route)
                self.assertEqual(conductor.count(), 1)
                if net == "VSS":
                    self.assertEqual(conductor.bbox(), rings[0].bbox())
                else:
                    cuts = via4 & conductor
                    self.assertEqual(cuts.count(), 4)
                    self.assertTrue((cuts.sized(200) - conductor).is_empty())
                    self.assertTrue((cuts.sized(200) - db.Region(rings[1])).is_empty())
                    self.assertTrue((cuts & db.Region(rings[0])).is_empty())

    def test_every_south_pin_reaches_the_controller_pin_it_is_bound_to(self):
        import klayout.db as db

        instance = next(i for i in self.top.each_inst() if i.cell.name == "cryo_char_ctrl")
        ctrl = self.layout.cell("cryo_char_ctrl")
        metal = self.layout.layer(36, 0)
        ctrl_m2 = db.Region(ctrl.begin_shapes_rec(metal)).merged().transformed(db.ICplxTrans(instance.trans))
        top_m2 = db.Region(self.top.shapes(metal)).merged()
        labels = {
            shape.text.string: instance.trans * db.Point(shape.text.x, shape.text.y)
            for shape in ctrl.shapes(self.layout.layer(36, 10)).each()
            if shape.is_text()
        }
        self.assertEqual(self.manifest["connected"], {
            name: self.contract["pins"][name]["bound"] for name in self.contract["pin_order"]["south"]})
        for name, bound in self.manifest["connected"].items():
            if not bound.startswith("ctrl."):
                self.assertEqual(name, receiver.PIN)
                continue
            pin = bound.split(".")[1]
            at = labels[pin]
            bottom = instance.bbox().bottom
            # The top-level stub below the controller pin, as far as the block's south edge.
            stub = top_m2.interacting(db.Region(db.Box(at.x - 1, bottom - 500, at.x + 1, bottom - 400))).merged()
            self.assertEqual(stub.count(), 1, (name, pin))
            box = stub.bbox()
            self.assertEqual((box.left, box.bottom, box.right), (at.x - 140, 0, at.x + 140), (name, pin))
            self.assertGreater(box.top, bottom)
            # ... reaching exactly the controller pin it is bound to, and no other.
            reaching = ctrl_m2.interacting(stub).merged()
            touched = sorted(
                other for other, point in labels.items()
                if not reaching.interacting(db.Region(db.Box(point.x - 1, point.y - 1, point.x + 1, point.y + 1))).is_empty()
            )
            self.assertEqual(touched, [pin], (name, touched))

    def test_the_receiver_section_of_the_manifest_replays_from_the_streams(self):
        self.assertEqual(receiver.describe(self.mode, self.macros), self.manifest["receiver"])
        self.assertEqual(self.manifest["receiver"]["decision"], "spec/0005-oscillator-receiver-mode.md")
        for entry in self.manifest["receiver"]["cells"].values():
            self.assertEqual(entry["source"]["sha256"], self.manifest["macros"]["cryo_char_ctrl"]["source"]["sha256"])

    def test_ro_read_runs_from_the_south_edge_into_read_and_the_inverter_input(self):
        import klayout.db as db

        metal, cuts = self._stream("dut_ro_bank", receiver.INVERTER_MASTER, receiver.TAP_MASTER)
        bank = self._labels("dut_ro_bank", interface.METAL2_TEXT)
        x, y = self.mode.read_nm
        stub = self.mode.stub
        self.assertEqual(y, self.mode.edge_nm + 200)
        self.assertEqual((stub[1], stub[3], stub[2] - stub[0]), (0, self.mode.edge_nm + 200, 280))
        self.assertTrue(stub[0] <= x <= stub[2], "the RO_READ stub does not sit under the bank's read label")
        found = _reached(metal, cuts, 36, db.Region(db.Box(stub[0], 0, stub[2], 1)))
        width = self.manifest["outline_um"]["width"] * 1000
        for ring in (_probe(db.Point(width // 2, 500)), _probe(db.Point(width // 2, 22_000))):
            self.assertTrue(found.get(81, db.Region()).interacting(ring).is_empty())
        self.assertTrue((db.Region(db.Box(*self.mode.stub)) - found[36]).is_empty())
        self.assertFalse(found[36].interacting(bank["read"]).is_empty())
        for name, probe in bank.items():
            if name != "read":
                self.assertTrue(found[36].interacting(probe).is_empty(), name)
        gate = self._labels(receiver.INVERTER_MASTER, (34, 10))
        self.assertFalse(found[34].interacting(gate["I"]).is_empty())
        for name, probe in gate.items():
            if name != "I":
                self.assertTrue(found[34].interacting(probe).is_empty(), name)
        for probe in self._labels(receiver.TAP_MASTER, (34, 10)).values():
            self.assertTrue(found[34].interacting(probe).is_empty())
        self.assertNotIn(receiver.COMPLEMENT, self.manifest["connected"])

    def test_the_inverter_output_reaches_read_b_and_no_other_pin(self):
        import klayout.db as db

        metal, cuts = self._stream("dut_ro_bank", receiver.INVERTER_MASTER, receiver.TAP_MASTER)
        bank = self._labels("dut_ro_bank", interface.METAL2_TEXT)
        gate = self._labels(receiver.INVERTER_MASTER, (34, 10))
        output = [box for box in self.manifest["receiver"]["wiring_nm"]["36"] if box[3] == self.mode.edge_nm + 200]
        self.assertEqual(len(output), 2)
        output = max(output, key=lambda box: box[1])
        self.assertEqual(output[3] - output[1] > 20_000, True)
        found = _reached(metal, cuts, 36, db.Region(db.Box(output[0], output[1] + 100, output[2], output[1] + 200)))
        width = self.manifest["outline_um"]["width"] * 1000
        for ring in (_probe(db.Point(width // 2, 500)), _probe(db.Point(width // 2, 22_000))):
            self.assertTrue(found.get(81, db.Region()).interacting(ring).is_empty())
        self.assertFalse(found[36].interacting(bank["read_b"]).is_empty())
        self.assertFalse(found[34].interacting(gate["ZN"]).is_empty())
        for name, probe in bank.items():
            if name != "read_b":
                self.assertTrue(found[36].interacting(probe).is_empty(), name)
        for name, probe in gate.items():
            if name != "ZN":
                self.assertTrue(found[34].interacting(probe).is_empty(), name)
        stub = self.mode.stub
        read = _reached(metal, cuts, 36, db.Region(db.Box(stub[0], 0, stub[2], 1)))
        self.assertTrue(found[36].separation_check(read[36], 280, False).is_empty())
        self.assertTrue(found[34].separation_check(read[34], 230, False).is_empty())

    def test_the_receiver_cells_take_their_supply_from_the_rings(self):
        import klayout.db as db

        metal, cuts = self._stream("dut_ro_bank", receiver.INVERTER_MASTER, receiver.TAP_MASTER)
        width = self.manifest["outline_um"]["width"] * 1000
        rings = {"VSS": _probe(db.Point(width // 2, 500)), "VDD": _probe(db.Point(width // 2, 22_000))}
        for master in (receiver.TAP_MASTER, receiver.INVERTER_MASTER):
            labels = self._labels(master, (34, 10))
            self.assertTrue({"VDD", "VSS"} <= set(labels), master)
            for rail in ("VSS", "VDD"):
                found = _reached(metal, cuts, 34, labels[rail])
                self.assertFalse(found[81].interacting(rings[rail]).is_empty(), (master, rail))
                other = "VDD" if rail == "VSS" else "VSS"
                self.assertTrue(found[81].interacting(rings[other]).is_empty(), (master, rail))
                self.assertTrue(found[34].interacting(labels[other]).is_empty(), (master, rail))
                self.assertIn(36, found)
                self.assertIn(46, found)

    def test_the_def_the_reference_and_the_request_describe_the_same_block(self):
        defn = netlist.read_def((BLOCK / "cryo_char_block.def").read_text())
        for name, entry in self.manifest["macros"].items():
            component = "ctrl" if name == catalogue.CONTROLLER else name
            master = defn["components"][component]
            self.assertEqual(master, entry["lef"]["master"])
        self.assertEqual(len(defn["components"]), 45)
        self.assertEqual(sorted(defn["ports"]), sorted(interface.pin_names(self.contract)))
        self.assertEqual(len(defn["nets"]), 20)
        self.assertEqual(defn["nets"]["CLK"], [("ctrl", "clk")])
        self.assertEqual(defn["nets"]["RO_EN"], [("ctrl", "ro_en")])
        self.assertEqual(defn["components"]["ro_mode_inv"], receiver.INVERTER_MASTER)
        entry = self.manifest["receiver"]["cells"]["ro_mode_inv"]
        self.assertEqual((defn["positions"]["ro_mode_inv"], defn["orientations"]["ro_mode_inv"]),
                         (tuple(entry["lower_left_nm"]), entry["orientation"]))
        self.assertEqual(defn["nets"][receiver.PIN], self.mode.nets()[receiver.PIN])
        for net, terms in self.mode.nets().items():
            self.assertEqual([list(term) for term in defn["nets"][net]], [list(term) for term in terms], net)
        pins = json.loads((BLOCK / "pins.json").read_text())
        self.assertEqual(pins["top"], "cryo_char_block")
        self.assertEqual(sorted(pins["boundary"]), sorted(defn["ports"]))
        self.assertEqual(set(pins["joined"]), {"dut_area_diode_bank", "dut_meander_via_bank", "sw_bank_31"})
        for master, groups in pins["joined"].items():
            for group in groups:
                self.assertTrue(any(set(group) <= set(c) for c in pins["shared_conductors"][master]), (master, group))
        text = (BLOCK / "cryo_char_block.spice").read_text()
        self.assertEqual(text, netlist.emit(defn, pins["cells"], [], joined=pins["joined"], top="cryo_char_block"))
        ports = text.split(".subckt cryo_char_block ")[1].split("\n")[0].split()
        self.assertEqual(sorted(ports), sorted(defn["ports"]))
        self.assertIn("Xctrl n1 n2 ADDR[0] ADDR[1] ADDR[2] ADDR[3] ADDR[4] ADDR[5] ADDR[6] ADDR[7] ADDR[8] ADDR[9] ", text)
        self.assertIn(f"X{receiver.INVERTER} {receiver.PIN} VDD VSS {receiver.COMPLEMENT} {receiver.INVERTER_MASTER}\n", text)
        self.assertIn(f"X{receiver.TAP} VDD VSS {receiver.TAP_MASTER}\n", text)
        self.assertIn(" RO_READ RO_READ_B ", text.split("\nXdut_ro_bank ")[1].split("\n")[0])
        self.assertEqual(pins["cells"][receiver.INVERTER_MASTER], ["I", "VDD", "VSS", "ZN"])
        self.assertEqual(pins["cells"][receiver.TAP_MASTER], ["VDD", "VSS"])
        request = json.loads((BLOCK / "lvs.req.json").read_text())
        self.assertEqual(request, netlist.request(pins, "cryo_char_block.spice", "cryo_char_block.gds"))
        self.assertEqual(request["layout"]["abstract_cells"], pins["abstract_cells"])
        for master in (receiver.INVERTER_MASTER, receiver.TAP_MASTER):
            self.assertIn(master, pins["abstract_cells"])


class BlockRecordTests(unittest.TestCase):
    """The committed block check: a passing record on the Spot pool that names
    the committed stream and DEF, under the pinned klt and the precheck's decks."""

    def test_the_block_check_record_passes_for_the_committed_block(self):
        bundles = sorted((BLOCK / "records").glob("*/record.json"))
        self.assertTrue(bundles, "no block check record under layout/block/records")
        manifest = json.loads((BLOCK / "manifest.json").read_text())
        files = manifest["files"]
        accepted_gds_shas = {files["gds"]["sha256"], files["gds"].get("gzip_sha256")}
        matches = []
        for path in bundles:
            self.assertEqual(records.check_intact(path.parent), [], path)
            record = records.load_record(path.parent)
            if (record.get("status") == "pass"
                    and record["input"]["unfilled"]["sha256"] in accepted_gds_shas
                    and record["input"]["def"]["sha256"] == files["def"]["sha256"]
                    and _sha(path.parent / files["reference"]["name"]) == files["reference"]["sha256"]):
                matches.append(record)
        self.assertTrue(matches, "no passing Spot record for the delivered GDS, DEF and reference")
        record = matches[-1]
        self.assertEqual(record["schema"], records.SCHEMA_BLOCKCHECK)
        self.assertEqual(record["top"], "cryo_char_block")
        self.assertIn(record["input"]["unfilled"]["sha256"], {self.manifest_gds(), _sha(held("block").path)})
        self.assertEqual(record["input"]["def"]["sha256"], _sha(BLOCK / "cryo_char_block.def"))
        self.assertEqual(record["open_control"]["break"], "ctrl.clk")
        pins = json.loads((BLOCK / "pins.json").read_text())
        self.assertEqual(record["pins"]["joined"], pins["joined"])
        self.assertEqual(record["pins"]["boundary"], len(pins["boundary"]))
        self.assertEqual(record["lvs"]["status"], "match")
        self.assertEqual(record["lvs"]["counts"]["pins"], {"layout": 28, "reference": 28, "matched": 4086})
        self.assertEqual(record["pins"]["boundary"], len(pins["boundary"]))
        self.assertIn(receiver.INVERTER_MASTER, record["pins"]["abstract_cells"])
        self.assertEqual(record["open_control"]["status"], "mismatch")
        self.assertEqual([e["net"]["reference"] for e in record["open_control"]["opened_net_entries"]], ["OPEN_CTRL_CLK"])
        self.assertEqual(record["drc"]["status"], "clean")
        self.assertEqual(
            [(s["stage"], s["violation_count"], s["clean"]) for s in record["drc"]["stages"]],
            [("drc", 0, True), ("density", 0, True), ("antenna", 0, True)],
        )
        self.assertEqual(record["check"]["status"], "match")
        toolchain = json.loads((ROOT / "layout/toolchain.json").read_text())
        klt = "g" + toolchain["klt_last_verified_commit"][:12]
        self.assertIn(klt, record["lvs"]["provenance"]["klt_version"])
        for stage in record["drc"]["stages"]:
            self.assertIn(klt, stage["provenance"]["klt_version"])
            self.assertEqual(stage["provenance"]["pdk"], "open_pdks " + toolchain["wafer_space"]["pdk"]["open_pdks_commit"])
        self.assertEqual(record["gds"]["sha256"], record["input"]["gds"]["sha256"])
        self.assertIn("artifact", record["gds"], "passing blockcheck record must publish its filled GDS artifact")
        self.assertEqual(record["gds"]["artifact"]["sha256"], record["gds"]["sha256"])
        artifacts = json.loads((ROOT / "layout/artifacts.json").read_text())["entries"]
        self.assertIn(record["gds"]["artifact"]["sha256"], {e["sha256"] for e in artifacts})

    @staticmethod
    def manifest_gds():
        with tempfile.TemporaryDirectory() as tmp:
            stream = Path(tmp) / "block.gds"
            stream.write_bytes(held("block").raw())
            return _sha(stream)


if __name__ == "__main__":
    unittest.main()
