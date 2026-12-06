"""Fault controls for the oscillator carrier's measurement benches and bond probe."""

import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
from subprocess import CompletedProcess
import sys
import tempfile
import unittest
from unittest.mock import patch

import klayout.db as db

FLOW = Path(__file__).resolve().parents[1] / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
import measure_bank_release as release
import measure_pad_drive as drive
import measure_receiver_mode as single
from place_specimens import blockages
from probe_carrier import check_receiver_signal, extract, receiver_bond
from route_receiver import RECEIVER_NETS, save_routes

CARRIER = FLOW / "device-carrier"
# Default routing widths of the two receiver metals, in the DEF's half-nanometres.
WIRE_WIDTH = {"Metal1": 460, "Metal2": 560}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def record(name):
    return json.loads((CARRIER / name).read_text())


def route_wires(text):
    """Centre-line wires of a routed NETS section by metal, in DEF units."""
    wires = {metal: db.Region() for metal in WIRE_WIDTH}
    segment = re.compile(
        r"(?:ROUTED|NEW) (Metal\d) \( (\d+) (\d+)(?: \d+)? \) \( (\S+) (\S+)(?: \d+)? \)"
    )
    for metal, x1, y1, x2, y2 in segment.findall(text):
        start = db.Point(int(x1), int(y1))
        end = db.Point(int(x1 if x2 == "*" else x2), int(y1 if y2 == "*" else y2))
        half = WIRE_WIDTH[metal] // 2
        wires[metal].insert(db.Path([start, end], 2 * half, half, half).polygon())
    return wires


class CarrierReceiver(unittest.TestCase):
    def test_carrier_decks_and_double_toggle_fault(self):
        # Small flat extraction with an idle pass device and the selected
        # shifter, pass gate and two series devices of its enable NAND.
        ports = [f"en_{code}" for code in single.CODES] + ["read", "read_b"]
        ports += [f"ro_clk_{code}" for code in single.CODES] + [
            "vprog",
            "vro",
            "vss",
            "vsub",
        ]
        pex = (
            ".SUBCKT ro_bank "
            + " ".join(ports)
            + """
Xout ro_clk_482__t0 shift__t1 vss vsub nfet_06v0
Xinv shift__t0 rx__t0 vss vss nfet_03v3
Xpass raw__t2 read__t7 rx__t3 vss nfet_03v3
Xidle raw2 read__t1 rx2 vss nfet_03v3
Xenable stack en_482 vss vsub nfet_06v0
Xfeedback next feedback__t0 stack vsub nfet_06v0
Rout ro_clk_482__t0 ro_clk_482 40
Rshift0 shift__t0 shift 3
Rshift1 shift__t1 shift 3
Rrx0 rx__t0 rx 3
Rrx3 rx__t3 rx 3
Rraw raw__t2 raw 3
Rfeedback feedback__t0 feedback 3
.ENDS ro_bank
"""
        )

        with self.assertRaisesRegex(ValueError, "oscillator output resistance"):
            single.bank_cards(pex.replace("Rraw raw__t2 raw 3", ""), "high")

        # Two divider transitions in each measured oscillator period.
        # The former one-toggle-window check classified this as quiet.
        def simulate(command, cwd, **kwargs):
            deck = (cwd / command[-1]).read_text()
            source = (
                "VEN en 0 0"
                if state == "stopped"
                else "VEN en 0 PWL(0 0 10n 0 10.2n 3.3)"
            )
            self.assertIn(source, deck.splitlines())
            lines = deck.splitlines()
            self.assertIn(
                "Xbank en 0 0 0 0 0 0 0 read readb clk482 clk483 clk484 "
                "clk487 clk994 clk995 clk996 clk999 vc vv 0 0 ro_bank",
                lines,
            )
            self.assertIn("Xidle raw2 read__t1 rx2 vss nfet_03v3", lines)
            raw = "vss" if state == "bare" else "raw__t2"
            self.assertIn(f"Xpass {raw} read__t7 rx__t3 vss nfet_03v3", lines)
            self.assertEqual(
                "Vfault feedback vss 0.9" in lines, state == "feedback_stalled"
            )
            self.assertIn("Eraw observed_raw vss raw vss 1", lines)
            loads = [line for line in lines if line.startswith("Cidle")]
            expected = []
            for port, code in enumerate((483, 484, 487, 994, 995, 996, 999), 1):
                load, _ = single.routed_ring.tree(port)
                expected.append(f"Cidle{code} clk{code} 0 {load}f")
            self.assertEqual(loads, expected)
            rows = []
            for ns in range(501):
                raw = 1.8 if ns % 70 >= 20 else 0
                if state in ("stopped", "feedback_stalled"):
                    raw = 1.8
                divider = 3.3 if 30 <= ns % 70 < 45 else 0
                high = 3.3 if state == "high" else 0
                rows.append(
                    f"{ns * 1e-9} {raw} {divider} -0.00002 0 0 {high} {high} {3.3 - high}"
                )
            (cwd / "wave.dat").write_text("\n".join(rows))
            return CompletedProcess(command, 0, "", "")

        with patch("subprocess.run", side_effect=simulate):
            for state in single.NOMINAL + single.CONTROLS:
                with self.subTest(state=state):
                    with self.assertRaisesRegex(
                        ValueError, "Unexpected divider activity"
                    ):
                        single.run(state, pex, "", Path("/pdk"), "ngspice")

    def test_spare_digital_package_bond_to_internal_receiver_wire(self):
        # Coupon of the pad802 fault path in stream nanometres. The spare bond
        # has access on Metal2. The receiver wire crosses its far end on Metal1.
        layout = db.Layout()
        layout.dbu = 0.001
        top = layout.create_cell("fault")
        start = db.Point(1420250, 296250)
        end = db.Point(1397250, 558250)

        def square(pt, half):
            return db.Box(pt.x - half, pt.y - half, pt.x + half, pt.y + half)

        top.shapes(layout.layer(34, 0)).insert(square(end, 200))
        for metal in (36, 38, 42, 40, 46, 41, 81):
            top.shapes(layout.layer(metal, 0)).insert(square(start, 200))
        path = [
            start,
            db.Point(1413750, 296250),
            db.Point(1413750, 303250),
            db.Point(1397250, 303250),
            end,
        ]
        top.shapes(layout.layer(36, 0)).insert(db.Path(path, 80))
        for bridged in (False, True):
            if bridged:
                top.shapes(layout.layer(35, 0)).insert(square(end, 40))
            graph, metal = extract(layout, top)
            groups = {graph.probe_net(metal[34], end).cluster_id}
            bond = graph.probe_net(metal[81], start).cluster_id
            bonds = {"bidir_PAD[3]": [bond]}
            if bridged:
                with self.assertRaisesRegex(
                    ValueError, r"ro_read is shorted to package bond bidir_PAD\[3\]"
                ):
                    check_receiver_signal("ro_read", groups, groups, bonds, set())
            else:
                check_receiver_signal("ro_read", groups, groups, bonds, set())

    def test_bank_reference_distinguishes_local_return_and_guard(self):
        pins = {
            f"en_{code}": f"ring_enable[{i}]" for i, code in enumerate(single.CODES)
        }
        pins.update(
            {f"ro_clk_{code}": f"ro_clk[{i}]" for i, code in enumerate(single.CODES)}
        )
        pins.update(
            read="ro_read",
            read_b="ro_read_b",
            vprog="VDD",
            vro="ring_vro",
            vss="ring_vss",
            vsub="VSS",
        )
        single.check_bank_reference(pins)
        for override in (
            {"vss": "VSS"},
            {"vsub": "ring_vss"},
            {"ro_clk_482": "ro_clk[1]"},
        ):
            with (
                self.subTest(override=override),
                self.assertRaisesRegex(ValueError, "bench connections"),
            ):
                single.check_bank_reference({**pins, **override})

    def test_bond_rejects_bridges_to_other_package_conductors(self):
        for other in ("VSS", "VDD", "analog_PAD[0]", "bidir_PAD[1]", "plate"):
            with self.subTest(other=other):
                layout = db.Layout()
                cell = layout.create_cell("pads")
                metal = cell.shapes(layout.layer(81, 0))
                metal.insert(db.Box(0, 0, 10, 10))
                metal.insert(db.Box(20, 0, 30, 10))
                for bridged in (False, True):
                    if bridged:
                        metal.insert(db.Box(9, 3, 21, 7))
                    graph = db.LayoutToNetlist("pads", layout.dbu)
                    layer = db.Region(metal).merged()
                    graph.register(layer, "Metal5")
                    graph.connect(layer)
                    graph.extract_netlist()

                    def cluster(x):
                        return graph.probe_net(layer, db.Point(x, 5)).cluster_id

                    bonds = {"bidir_PAD[2]": [cluster(2)]}
                    plates = []
                    if other == "plate":
                        plates.append(cluster(22))
                    else:
                        bonds[other] = [cluster(22)]
                    if bridged:
                        with self.assertRaisesRegex(ValueError, "bond is shorted"):
                            receiver_bond(bonds, {cluster(8)}, plates)
                    else:
                        self.assertEqual(
                            receiver_bond(bonds, {cluster(8)}, plates), cluster(2)
                        )

    def test_reference_rail_signal_and_package_assignment(self):
        lib = single.routed_ring.LIBRARY
        controls = ("A", "CS", "IE", "OE", "PD", "PU", "SL")
        sc = f""".subckt {lib}__inv_1 I ZN VDD VNW VPW VSS
.subckt {lib}__tieh Z VDD VNW VPW VSS
.subckt {lib}__tiel ZN VDD VNW VPW VSS
"""
        pad = f".SUBCKT {single.IO} A CS DVDD DVSS IE OE PAD PD PU SL VDD VSS Y\n.ENDS"
        reference = [
            pad.splitlines()[0].replace(".SUBCKT", ".subckt"),
            sc.replace(" VNW VPW", ""),
            ".subckt dut_ro_bank read read_b",
            f"Xro_mode_inv ro_read ro_read_b VDD VSS {lib}__inv_1",
            "Xdut_ro_bank ro_read ro_read_b dut_ro_bank",
        ]
        reference.append(
            "Xpad802 static_pad802_A static_pad802_CS VDD VSS "
            "static_pad802_IE static_pad802_OE bidir_PAD[2] static_pad802_PD "
            f"static_pad802_PU static_pad802_SL VDD VSS ro_read {single.IO}"
        )
        for pin in controls:
            master = "tieh" if pin in ("IE", "PD") else "tiel"
            reference.append(
                f"Xtie_pad802_{pin} static_pad802_{pin} VDD VSS {lib}__{master}"
            )
        original = "\n".join(reference)
        spef = FLOW / "device-carrier/receiver.spef"
        with tempfile.TemporaryDirectory() as tmp:
            pdk = Path(tmp)
            standard_cells = pdk / single.ring_clock.cell_path(lib)
            pad_library = pdk / "libs.ref/gf180mcu_fd_io/spice/gf180mcu_fd_io.spice"
            for path, content in ((standard_cells, sc), (pad_library, pad)):
                path.parent.mkdir(parents=True)
                path.write_text(content)
            ref = pdk / "chip_top.spice"
            ref.write_text(original)
            self.assertIn(
                "Xchip_ro_mode_inv ro_mode_inv_I ro_mode_inv_ZN vc vc 0 0",
                single.receiver_cards(pdk, ref, spef),
            )
            for old, new, message in (
                ("ro_read_b VDD VSS", "ro_read_b VSS VSS", "ro_mode_inv.VDD"),
                ("Xro_mode_inv ro_read ", "Xro_mode_inv open ", "endpoints differ"),
                (
                    "Xdut_ro_bank ro_read ro_read_b",
                    "Xdut_ro_bank ro_read_b ro_read",
                    "endpoints differ",
                ),
                ("bidir_PAD[2]", "bidir_PAD[0]", "pad802.PAD"),
            ):
                with self.subTest(fault=new):
                    ref.write_text(original.replace(old, new, 1))
                    with self.assertRaisesRegex(ValueError, message):
                        single.receiver_cards(pdk, ref, spef)


class RegeneratedReceiver(unittest.TestCase):
    def test_receiver_is_routed_and_built_on_the_committed_placement(self):
        placement = record("placement.json")
        routing = record("receiver-routing.json")
        route = record("receiver-route.json")
        physical = record("receiver-interfaces.json")
        with gzip.open(CARRIER / "input.def.gz", "rb") as f:
            parent = hashlib.sha256(f.read()).hexdigest()
        self.assertEqual(placement["def_sha256"], parent)
        for evidence in (routing, route):
            self.assertEqual(evidence["parent_def_sha256"], parent)
            self.assertEqual(
                evidence["routes_sha256"], sha256(CARRIER / "receiver-routes.def")
            )
        self.assertEqual(routing["parent_gds_sha256"], placement["gds_sha256"])
        keepouts = (
            placement["inherited_dummy_keepouts"] + placement["specimen_dummy_keepouts"]
        )
        self.assertEqual((route["blockages"], keepouts), (6262, 6262))
        self.assertEqual((route["routed_nets"], route["router_drc_findings"]), (9, 0))
        self.assertEqual(route["routing_layers"], ["Metal1", "Metal2"])
        self.assertEqual(routing["signal_nets"], placement["signal_nets"] + 2)
        self.assertEqual(routing["placements"], 1490)
        self.assertEqual(physical["gds_sha256"], routing["gds_sha256"])
        self.assertEqual(physical["placed_instances"], 1490)
        self.assertEqual(
            (physical["specimen_contacts"], physical["specimen_bias_contacts"]),
            (1287, 12),
        )
        # The receiver stream repeats the placement's substrate-return check.
        returned = physical["oscillator_return"]
        self.assertEqual(
            returned["substrate_paths"],
            {"package_nets": [], "grounded_specimen_contacts": []},
        )
        self.assertIn("VSS", returned["without_isolation_wells"]["package_nets"])
        self.assertEqual(
            returned, record("physical-interfaces.json")["oscillator_return"]
        )

    def test_fixed_receiver_wires_clear_every_blockage_of_the_committed_input(self):
        with gzip.open(CARRIER / "input.def.gz", "rt") as f:
            count, blocked = blockages(f.read())
        self.assertEqual(count, 6262)
        routes = (CARRIER / "receiver-routes.def").read_text()
        wires = route_wires(routes)
        for metal, drawn in wires.items():
            with self.subTest(metal=metal):
                self.assertGreater(drawn.area(), 0)
                self.assertTrue((drawn & blocked[metal]).is_empty())
        # A wire drawn through a keepout is reported by the same comparison.
        box = next(blocked["Metal2"].each()).bbox()
        fault = (
            f"NEW Metal2 ( {box.left} {box.center().y} ) ( {box.right} * )"
        )
        self.assertFalse((route_wires(fault)["Metal2"] & blocked["Metal2"]).is_empty())

    def test_route_record_refuses_dropped_blockages_findings_and_open_nets(self):
        keepouts = (
            "BLOCKAGES 2 ;\n    - LAYER Metal1 RECT ( 0 0 ) ( 10 10 ) ;\n"
            "    - LAYER Metal2 RECT ( 0 0 ) ( 10 10 ) ;\nEND BLOCKAGES\n"
        )
        nets = "".join(
            f"    - {name} ( a Z ) ( b A ) + USE SIGNAL\n"
            "      + ROUTED Metal2 ( 0 0 ) ( 100 * ) ;\n"
            for name in RECEIVER_NETS
        )
        routed = keepouts + f"NETS 9 ;\n{nets}END NETS\n"
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            parent, router, out = here / "parent.def", here / "router.def", here / "out"
            out.mkdir()
            parent.write_text(keepouts)
            router.write_text(keepouts)
            (out / "routed.def").write_text(routed)
            (out / "detail.drc").write_text("")
            result = save_routes(parent, router, out, here / "routes.def", "image")
            self.assertEqual((result["blockages"], result["routed_nets"]), (2, 9))
            self.assertEqual(result["routes_sha256"], sha256(here / "routes.def"))
            one = keepouts.replace("BLOCKAGES 2", "BLOCKAGES 1").replace(
                "    - LAYER Metal2 RECT ( 0 0 ) ( 10 10 ) ;\n", ""
            )
            for path, text, message in (
                (router, one, "changed the parent's blockages"),
                (out / "routed.def", routed.replace(keepouts, one), "dropped a blockage"),
                (out / "detail.drc", "violation type: Metal Spacing\n", "design-rule"),
                (
                    out / "routed.def",
                    routed.replace("+ ROUTED Metal2 ( 0 0 ) ( 100 * )", "", 1),
                    "nine routed receiver nets",
                ),
            ):
                with self.subTest(fault=message):
                    original = path.read_text()
                    path.write_text(text)
                    with self.assertRaisesRegex(ValueError, message):
                        save_routes(parent, router, out, here / "routes.def", "image")
                    path.write_text(original)

    def test_analog_records_share_the_regenerated_reference_and_parasitics(self):
        spef = sha256(CARRIER / "receiver.spef")
        references = set()
        for name, key in (
            ("receiver-measurements.json", "reference_sha256"),
            ("receiver-driven-1p4.json", "reference_sha256"),
            ("fixture-release.json", "reference_sha256"),
            ("bank-receiver-measurements.json", "reference_sha256"),
            ("bank-current-spectrum.json", "reference_sha256"),
            ("bank-fixture-release.json", "receiver_reference_sha256"),
        ):
            with self.subTest(record=name):
                evidence = record(name)
                self.assertEqual(evidence["spef_sha256"], spef)
                references.add(evidence[key])
        release = record("fixture-release.json")
        toolchain = json.loads((FLOW.parents[1] / "layout/toolchain.json").read_text())
        pin = (FLOW.parents[1] / "signoff/klt-pin.txt").read_text().strip()
        pad = CARRIER / "fixture-drive.csv"
        bank = CARRIER / "bank-fixture-drive-1p4.csv"
        engines = set()
        for report in (pad, bank):
            with self.subTest(record=report.name), report.open() as source:
                rows = list(csv.DictReader(source))
                self.assertTrue(rows)
                references.update(row["reference_sha256"] for row in rows)
                engines.update(row["ngspice_sha256"] for row in rows)
                expected = {
                    "spef_sha256": spef,
                    "mos_model_sha256": release["mos_model_sha256"],
                    "pad_library_sha256": release["pad_library_sha256"],
                    "pdk_sources": "open_pdks " + toolchain["macro"]["open_pdks_commit"],
                    "ngspice": "ngspice-47",
                }
                if report == bank:
                    expected.update(
                        klt=pin.replace("klayout-tools==", "klt "),
                        bank_gds_sha256=record("bank-fixture-release.json")["bank_gds_sha256"],
                        pad_screen_sha256=sha256(pad),
                    )
                    extractions = {row["bank_pex_sha256"] for row in rows}
                    self.assertEqual(len(extractions), 1)
                    self.assertRegex(extractions.pop(), r"^[0-9a-f]{64}$")
                for key, value in expected.items():
                    self.assertEqual({row[key] for row in rows}, {value}, key)
        self.assertEqual(len(engines), 1)
        self.assertRegex(engines.pop(), r"^[0-9a-f]{64}$")
        self.assertEqual(len(references), 1)

    def test_driven_screen_covers_all_corners_and_tied_adverse_cases(self):
        pad = CARRIER / "fixture-drive.csv"
        with pad.open() as source:
            provenance = next(csv.DictReader(source))["reference_sha256"]
        inputs = {"reference_sha256": provenance}
        expected = drive.adverse_points(pad, inputs)
        with self.assertRaisesRegex(ValueError, "provenance"):
            drive.adverse_points(pad, {"reference_sha256": "stale"})
        with (CARRIER / "bank-fixture-drive-1p4.csv").open() as source:
            bank = list(csv.DictReader(source))
        self.assertEqual(sorted(tuple(row[k] for k in drive.FIELDS[:6]) for row in bank), expected)
        with tempfile.TemporaryDirectory() as tmp:
            partial = Path(tmp) / "partial.csv"
            partial.write_text("\n".join(pad.read_text().splitlines()[:-1]) + "\n")
            with self.assertRaisesRegex(ValueError, "complete"):
                drive.adverse_points(partial)
            old_pad = Path(tmp) / "legacy.csv"
            with pad.open() as source, old_pad.open("w") as out:
                writer = csv.DictWriter(out, drive.FIELDS, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(csv.DictReader(source))
            self.assertEqual(drive.adverse_points(old_pad), expected)
            with self.assertRaisesRegex(ValueError, "provenance"):
                drive.adverse_points(old_pad, inputs)
            points, metadata = drive.read_pad_screen(old_pad, inputs)
            self.assertEqual(points, expected)
            self.assertEqual(metadata, {"pad_screen_provenance": "unverified"})

    def test_driven_dc_range_requires_contiguous_valid_levels_from_each_rail(self):
        rows = []
        for i in range(331):
            read, clamp = (0, 3.3) if i <= 90 else (3.3, 0)
            rows.append((i / 100, i / 100, read, clamp))
        rows[80] = (0.8, 0.8, 1.65, 1.65)
        rows[120] = (1.2, 1.2, 1.65, 1.65)
        self.assertEqual(drive.dc_range(rows), (0.79, 1.21))
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            drive.dc_range(rows[:-1])

    def test_settling_requires_the_last_gate_to_stay_valid(self):
        valid = [0] * 8 + [3.3] * 8
        late_clamp = [*valid[:-1], 0.0]
        trace = [(t * 1e-9, 0, *gates) for t, gates in
                 [(1, late_clamp), (2, valid), (3, late_clamp), (4, valid), (5, valid)]]
        self.assertEqual(drive.settle(trace, 1, drive.low), 3)
        self.assertFalse(drive.high((0, 3.3, *([3.3] * 7 + [0.0] * 9))))

    def test_bank_release_bench_extracts_the_placed_isolated_mask(self):
        evidence = record("bank-fixture-release.json")
        placed = json.loads((single.RECORD / "evidence.json").read_text())
        self.assertEqual(evidence["bank_gds_sha256"], placed["gds_sha256"])
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                single.placed_bank(Path(tmp) / "bank.gds"), placed["gds_sha256"]
            )
            pins = "en_482 read read_b vss vro vprog " + " ".join(
                f"p{i}" for i in range(15)
            )
            gates = "".join(
                f"X{i} d {net}__t{i} s b nfet_06v0\n"
                for i, net in enumerate(["read"] * 8 + ["read_b"] * 8)
            )
            pex = Path(tmp) / "bank.spi"
            pex.write_text(f".SUBCKT ro_bank {pins} vsub\n{gates}.ENDS\n")
            found, instance = release.gates_and_instance(pex)
            self.assertEqual(len(found), 16)
            # Enable, local return and substrate guard at ground, vprog on logic.
            self.assertEqual(instance.split()[:7], ["Xbank", "0", "read", "readb", "0", "vro", "vc"])
            self.assertEqual(instance.split()[-2:], ["0", "ro_bank"])
            pex.write_text(f".SUBCKT ro_bank {pins} p15\n{gates}.ENDS\n")
            with self.assertRaisesRegex(ValueError, "22 bank pins"):
                release.gates_and_instance(pex)

    def test_packing_record_predates_the_isolated_oscillator_footprint(self):
        left, bottom, right, top = record("placement.json")["placements_nm"]["dut_ro_bank"]
        for name in ("packed-footprints.csv", "packed-low-wirelength.csv"):
            with (CARRIER / name).open() as f:
                rows = {row["id"]: row for row in csv.DictReader(f)}
            packed = int(rows["dut_ro_bank"]["width_nm"]), int(rows["dut_ro_bank"]["height_nm"])
            self.assertEqual(packed, (201320, 403860))
            self.assertGreater(right - left, packed[0])
            self.assertGreater(top - bottom, packed[1])
