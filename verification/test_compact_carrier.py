"""Check the fixed carrier routes, tie moves and routing prerequisites in the staged DEF."""

import gzip
import hashlib
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import klayout.db as db

from layout.gds import write_gds
from layout import netlist
from layout.selection import bus_interface, route

FLOW = route.ROOT / "flow/shuttle-stream"
DATA = FLOW / "selection-carrier"
sys.path.insert(0, str(FLOW))
from assemble import stream
from prepare_carrier import dummy_keepouts, section, write_section
from probe_carrier import probe
import earlier_selection
from verification.held_layouts import held
from selection_power import build


class CompactCarrier(unittest.TestCase):
    def test_physical_report_matches_the_saved_preview(self):
        preview = json.loads((DATA / "placement.json").read_text())
        report = json.loads((DATA / "physical-interfaces.json").read_text())
        self.assertEqual(report["gds_sha256"], preview["gds_sha256"])
        self.assertEqual(report["digital_nets"], preview["signal_nets"])
        self.assertEqual(report["digital_nets_physically_connected"], 0)
        self.assertEqual(report["bank_supply_contacts"], 87)
        self.assertEqual(report["bank_bus_contacts"], 184)
        self.assertEqual(report["power_bonds"], {"VDD": 8, "VSS": 10})
        self.assertEqual(report["isolated_capacitor_plates"], 8)
        self.assertEqual(report["capacitor_contacts"], 16)

    def test_staged_def_connects_the_package_and_sparse_decoder(self):
        with gzip.open(DATA / "carrier-input.def.gz", "rt") as f:
            staged = f.read()
        record = json.loads((DATA / "preparation.json").read_text())

        self.assertEqual(
            hashlib.sha256(staged.encode()).hexdigest(),
            record["carrier_input_def_sha256"],
        )
        placement = json.loads((DATA / "placement.json").read_text())
        drc = json.loads((DATA / "pad-strap-drc.json").read_text())
        self.assertEqual(placement["def_sha256"], drc["before"]["def_sha256"])
        # The strap repair is recorded on the routing input it was made on. The
        # current input replays the same deck and names the one it supersedes.
        self.assertEqual(drc["current"]["supersedes"], drc["after"]["def_sha256"])
        self.assertEqual(record["carrier_input_def_sha256"], drc["current"]["def_sha256"])
        for state in ("after", "current"):
            self.assertEqual(set(drc[state]["counts"]), set(drc["before"]["counts"]))
            self.assertEqual(set(drc[state]["counts"].values()), {0})
        d = netlist.read_def(staged)
        self.assertEqual(len(d["components"]), 1478)
        for name in ["F1", "S1", "F2", "S2", "F3", "S3", "F4", "S4", "GUARD"]:
            pads = [p for p, term in d["nets"][name] if term == "ASIG5V"]
            self.assertEqual(len(pads), 1)
            row = next(
                p
                for p in json.loads(route.RECORD.read_text())["floorplan"]["pads"]
                if p["bus"] == name
            )
            self.assertEqual(d["positions"][pads[0]][0], 2 * row["x0_nm"])
        controls = {
            n: pins
            for n, pins in d["nets"].items()
            if n.startswith(("bank_enable", "member_enable"))
        }
        self.assertEqual(len(controls), 90)
        self.assertEqual(sum(len(pins) - 1 for pins in controls.values()), 822)
        for name, pins in controls.items():
            self.assertIn(("ctrl", name), pins)
        for code in range(452, 456):
            for pair in ("1", "2"):
                name = f"F{pair}_{code}"
                self.assertEqual(
                    set(d["nets"][name]),
                    {
                        ("sw_bank_28", name),
                        (f"spec_{code}", "F" + pair),
                        (f"spec_{code}", "S" + pair),
                    },
                )
        self.assertEqual(record["moved_tie_cells_and_taps"], 65)
        for pad in (6, 79, 80, 155, 156, 157, 160):
            self.assertEqual(d["positions"][f"tap_pad{pad}"][1], 2 * 4668720)
        for pad in (454, 520, 521):
            self.assertEqual(d["positions"][f"tap_pad{pad}"][0], 2 * 464240)

    def test_all_pad_straps_enclose_the_ring_vias(self):
        with gzip.open(DATA / "carrier-input.def.gz", "rt") as f:
            power = section(f.read(), "SPECIALNETS")
        sites = json.loads((FLOW / "findings-93-five-macro-precheck.json").read_text())
        locations = sites["findings"]["V2.3b"]["locations"]
        self.assertEqual(len(locations), 108)
        # Each serialized strap runs from the pad contact to the via's far edge.
        # The two constrained Via3/Via4 stacks move 5 nm along the Metal5 ring.
        for site in locations:
            with self.subTest(pad=site["pad"], finger=site["finger"]):
                x, y = (2 * v for v in site["via_centre_nm"])
                vertical = site["ring_layer"] == "Metal5"
                narrow = site["pad"] in ("pad2", "pad3") and site["finger"] == 2
                at = x + 10 if narrow else x
                rail = power[site["net"]]
                via2 = f"NEW Metal2 0 + SHAPE STRIPE ( {at} {y} ) Via2_2X2_0_60_10_60_H_H"
                self.assertEqual(rail.count(via2), 1)
                strap = rail[:rail.index(via2)].rstrip().splitlines()[-1].strip()
                m = re.fullmatch(r"NEW Metal2 8000 \+ SHAPE STRIPE \( (\d+) (\d+) \) \( (\d+) (\d+) \)", strap)
                self.assertIsNotNone(m)
                px, py, end_x, end_y = map(int, m.groups())
                if vertical:
                    self.assertEqual((px, end_x), (x, x))
                    self.assertEqual(end_y, y + (900 if py < y else -900))
                else:
                    self.assertEqual((py, end_y), (y, y))
                    self.assertEqual(end_x, x + (900 if px < x else -900))
                for level in range(3, 5 if vertical else 4):
                    array = "10_60_10_60" if level == 4 else "0_60_10_60"
                    name = f"Via{level}_2CUT_V" if narrow else f"Via{level}_2X2_{array}_H_H"
                    self.assertIn(f"NEW Metal{level} 0 + SHAPE STRIPE ( {at} {y} ) {name}", rail)

    def test_floorplan_cannot_be_emitted_as_routed(self):
        with tempfile.TemporaryDirectory() as temp:
            d = Path(temp)
            floor = d / "input.def"
            with gzip.open(DATA / "carrier-input.def.gz", "rb") as f:
                floor.write_bytes(f.read())
            result = subprocess.run(
                [
                    sys.executable,
                    str(FLOW / "stream_carrier.py"),
                    "frame.gds",
                    "powered.gds",
                    str(floor),
                    "lef",
                    "tech.lyt",
                    str(d / "out.gds"),
                    str(d / "record.json"),
                ],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Only 0 of 363", result.stderr)
            self.assertFalse((d / "out.gds").exists())


class CompactCarrierGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        cls.interface = earlier_selection.interface()
        with gzip.open(DATA / "carrier-input.def.gz", "rt") as f:
            cls.staged = f.read()

    @property
    def powered(self):
        """The powered selection, built for the first test that reads it: the
        tests that do not run without the bytes of its two inputs."""
        target = self.work / "powered.gds"
        if not target.exists():
            build(
                held("power-selection").path,
                FLOW.parent / "readout/cryo_char_ctrl.gds",
                held("power-mesh").path,
                self.work / "building.gds",
            )
            (self.work / "building.gds").rename(target)
        return target

    def test_staged_keepouts_cover_bank_and_capacitor_fill(self):
        layout = stream(self.powered)
        instances = list(layout.top_cell().each_inst())
        banks = [i for i in instances if i.cell.name.startswith("sw_bank_")]
        capacitors = [i for i in instances if i.cell.name.startswith("mim_")]
        self.assertCountEqual(
            [i.cell.name for i in capacitors],
            [f"mim_{code}" for code in range(452, 456)],
        )
        self.assertEqual(len(banks), 29)
        block = re.search(
            r"^BLOCKAGES (\d+) ;\n(.*?)^END BLOCKAGES$", self.staged, re.M | re.S
        )
        rects = re.findall(
            r"- LAYER (Metal\d+)\s+RECT \( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \) ;",
            block[2],
        )
        self.assertEqual(len(rects), int(block[1]))
        record = json.loads((DATA / "preparation.json").read_text())
        self.assertEqual(len(rects), record["dummy_keepouts"])
        for i, gds_layer in enumerate((34, 36, 42, 46, 81), 1):
            metal = f"Metal{i}"
            with self.subTest(metal=metal):
                blocked = db.Region()
                for layer, *coords in rects:
                    if layer == metal:
                        blocked.insert(db.Box(*(int(v) for v in coords)))
                clearance = db.Region()
                for inst in banks + capacitors:
                    local = db.Region(
                        inst.cell.begin_shapes_rec(layout.layer(gds_layer, 4))
                    )
                    clearance += local.sized(2000).transformed(inst.trans)
                # GDS uses nanometres, DEF uses half-nanometres.
                expected = clearance.transformed(db.ICplxTrans(2))
                self.assertFalse(expected.is_empty())
                self.assertTrue((expected ^ blocked).is_empty(), metal)
        self.assertCountEqual(
            re.findall(r"- LAYER [^;]+;", block[2]),
            dummy_keepouts(layout.top_cell()),
        )

    def core_preview(self):
        layout = stream(self.powered)
        top = layout.top_cell()
        top.name = "chip_top"
        # Substitute package bond markers at the core interfaces. The switch banks,
        # capacitors, controller, and their fixed wiring are the physical masters.
        bonds = top.shapes(layout.layer(81, 10))
        for rail, count in (("VDD", 8), ("VSS", 10)):
            mesh = layout.cell("core_mesh_" + rail)
            stripes = list(mesh.shapes(layout.layer(81, 0)).each())
            for stripe in stripes[:count]:
                pt = stripe.bbox().center()
                bonds.insert(db.Text(rail, pt.x, pt.y))
        buses = {b["name"]: b["analog_pad"] for b in bus_interface.load()["buses"]}
        for sh in top.shapes(layout.layer(36, 10)).each():
            if sh.is_text() and sh.text.string in buses:
                x, y = sh.text.x, sh.text.y
                for layer in (38, 42, 40, 46, 41, 81):
                    top.shapes(layout.layer(layer, 0)).insert(
                        db.Box(x - 130, y - 130, x + 130, y + 130)
                    )
                bonds.insert(db.Text(f"analog_PAD[{buses[sh.text.string]}]", x, y))

        # Retain only the placed core and its decoder nets from the carrier DEF.
        core_def = "VERSION 5.8 ;\n"
        for name, prefixes in (
            ("COMPONENTS", ("ctrl ", "spec_", "sw_bank_")),
            ("NETS", ("bank_enable", "member_enable")),
        ):
            rows = {
                k: v
                for k, v in section(self.staged, name).items()
                if v.startswith(prefixes)
            }
            core_def += write_section(f"{name} 0 ;\nEND {name}\n", name, rows)
        routed = self.work / "core.def"
        routed.write_text(core_def)
        return layout, routed

    def test_preview_rejects_bridges_between_distinct_contacts(self):
        layout, routed = self.core_preview()
        top = layout.top_cell()
        gds = self.work / "preview.gds"
        write_gds(layout, gds)
        clean = probe(gds, routed, self.work, preview=True, interface=self.interface)
        self.assertEqual(clean["digital_nets"], 90)
        self.assertEqual(clean["digital_nets_physically_connected"], 0)
        self.assertEqual(clean["isolated_capacitor_plates"], 8)

        # Add one 0.28 µm-wide Metal2 bridge to the clean layout per readback.
        for points, error in (
            (
                [(536000, 4659600), (551000, 4659600)],
                r"sw_bank_28\.F1_451.*sw_bank_28\.F1_452",
            ),
            (
                [(721500, 4601400), (727500, 4601400)],
                r"bank_enable\[28\] and bank_enable_b\[28\] share a component",
            ),
            (
                [(3082000, 4554600), (3082800, 4554600)],
                r"sw_bank_31\.F1_510.*sw_bank_31\.S1_510",
            ),
            (
                [
                    (2744500, 4559400),
                    (2744500, 4557000),
                    (2748000, 4557000),
                    (2748000, 4554600),
                ],
                r"sw_bank_05\.men_b00.*sw_bank_24\.F1_384",
            ),
            (
                [(536000, 4659600), (536800, 4659600)],
                r"sw_bank_28\.F1_451.*sw_bank_28\.F2_451",
            ),
        ):
            with self.subTest(bridge=error):
                shape = top.shapes(layout.layer(36, 0)).insert(
                    db.Path([db.Point(x, y) for x, y in points], 280)
                )
                write_gds(layout, gds)
                shape.delete()
                with self.assertRaisesRegex(ValueError, error):
                    probe(gds, routed, self.work, preview=True, interface=self.interface)

    def test_preview_rejects_dut_bridge_to_an_isolated_standard_cell_input(self):
        layout, routed = self.core_preview()
        top = layout.top_cell()
        # Place an extra decoder load north of F1_451, with a Via1 at its input.
        # A bridge here reaches a digital endpoint without reaching any bank input.
        load = layout.cell("gf180mcu_fd_sc_mcu7t5v0__inv_1")
        x, y = 535160, 4663000
        top.insert(db.CellInstArray(load.cell_index(), db.Trans(x, y)))
        port = db.Point(x + 840, y + 1960)
        top.shapes(layout.layer(35, 0)).insert(db.Box(port, port).enlarged(130))
        top.shapes(layout.layer(36, 0)).insert(db.Box(port, port).enlarged(280))
        core_def = routed.read_text()
        rows = section(core_def, "COMPONENTS")
        rows["load"] = f"load {load.name} + FIXED ( {2 * x} {2 * y} ) N"
        core_def = write_section(core_def, "COMPONENTS", rows)
        nets = section(core_def, "NETS")
        net = "bank_enable[0]"
        nets[net] = nets[net].replace(" + USE ", " ( load I ) + USE ")
        routed.write_text(write_section(core_def, "NETS", nets))

        gds = self.work / "standard-cell.gds"
        write_gds(layout, gds)
        self.assertEqual(
            probe(
                gds, routed, self.work, preview=True, interface=self.interface
            )["digital_nets"],
            90,
        )
        top.shapes(layout.layer(36, 0)).insert(
            db.Path([db.Point(536000, 4659600), port], 280)
        )
        write_gds(layout, gds)
        with self.assertRaisesRegex(
            ValueError, r"bank_enable\[0\] reaches DUT contact sw_bank_28\.F1_451"
        ):
            probe(gds, routed, self.work, preview=True, interface=self.interface)

    def test_preview_requires_the_short_standard_strap(self):
        layout, routed = self.core_preview()
        bank = layout.cell("sw_bank_31")
        sense = next(
            sh.text
            for sh in bank.shapes(layout.layer(36, 10)).each()
            if sh.is_text() and sh.text.string == "S1_511"
        )
        # Open the via from the Metal2 sense contact to the strapped node.
        (via,) = (
            sh
            for sh in bank.shapes(layout.layer(38, 0)).each()
            if sh.bbox().contains(db.Point(sense.x, sense.y))
        )
        via.delete()
        gds = self.work / "open-strap.gds"
        write_gds(layout, gds)
        with self.assertRaisesRegex(
            ValueError,
            r"expects sw_bank_31\.F1_511, sw_bank_31\.S1_511 .*found sw_bank_31\.F1_511$",
        ):
            probe(gds, routed, self.work, preview=True, interface=self.interface)
