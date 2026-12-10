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

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
import check_receiver_mode as digital
import measure_mode_settle as settle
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
            level = 3.3 if state == "high" else 0
            self.assertIn(f"VREAD read 0 {level}", lines)
            self.assertIn("XCOMP read readb vc vc 0 0 gf180mcu_fd_sc_mcu7t5v0__inv_1", lines)
            self.assertFalse(any(line.startswith("VPIN") or "bi_24t" in line for line in lines))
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
                    f"{ns * 1e-9} {raw} {divider} -0.00002 0 0 {high} {3.3 - high}"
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
            read="read",
            read_b="read_b",
            vprog="VDD",
            vro="ring_vro",
            vss="ring_vss",
            vsub="VSS",
        )
        digital.check_bank_reference(pins)
        for override in (
            {"vss": "VSS"},
            {"vsub": "ring_vss"},
            {"ro_clk_482": "ro_clk[1]"},
        ):
            with (
                self.subTest(override=override),
                self.assertRaisesRegex(ValueError, "bench connections"),
            ):
                digital.check_bank_reference({**pins, **override})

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

    def test_register_driven_receiver_binding(self):
        lib = single.routed_ring.LIBRARY
        controls = ("A", "CS", "IE", "OE", "PD", "PU", "SL")
        sc = f""".subckt {lib}__inv_1 I ZN VDD VSS
.subckt {lib}__tiel ZN VDD VSS
.subckt {lib}__tieh Z VDD VSS
.subckt {lib}__buf_1 I Z VDD VSS
"""
        pad = f".subckt {digital.IO} A CS DVDD DVSS IE OE PAD PD PU SL VDD VSS Y\n.ends"
        codes = single.CODES
        ports = [f"en_{c}" for c in codes] + ["read", "read_b"]
        ports += [f"ro_clk_{c}" for c in codes] + ["vprog", "vro", "vss", "vsub"]
        nets = [f"ring_enable[{i}]" for i in range(8)] + ["read", "read_b"]
        nets += [f"ro_clk[{i}]" for i in range(8)] + ["VDD", "ring_vro", "ring_vss", "VSS"]

        def reference(inverter_vdd="VDD", inverter_input="read", ie_tie="tiel",
                      pad_output="open", buffer=False, tie_vss="VSS", top_read=True):
            top = ["read"] * top_read + ["VDD", "VSS", "bidir_PAD[2]"]
            lines = [pad, sc, ".subckt dut_ro_bank " + " ".join(ports),
                     f".subckt {digital.TOP} " + " ".join(top)]
            lines.append("Xdut_ro_bank " + " ".join(nets) + " dut_ro_bank")
            if buffer:
                lines.append(f"Xro_mode_buf read buffered VDD VSS {lib}__buf_1")
            lines.append(
                f"Xro_mode_inv {inverter_input} read_b {inverter_vdd} VSS {lib}__inv_1"
            )
            lines.append(
                "Xpad802 static_pad802_A static_pad802_CS VDD VSS static_pad802_IE "
                "static_pad802_OE bidir_PAD[2] static_pad802_PD static_pad802_PU "
                f"static_pad802_SL VDD VSS {pad_output} {digital.IO}"
            )
            for pin in controls:
                master = ie_tie if pin == "IE" else "tiel"
                supply = tie_vss if pin == "OE" else "VSS"
                lines.append(
                    f"Xtie_pad802_{pin} static_pad802_{pin} VDD {supply} {lib}__{master}"
                )
            return "\n".join(lines)

        with tempfile.TemporaryDirectory() as tmp:
            ref = Path(tmp) / "chip_top.spice"
            ref.write_text(reference())
            self.assertEqual(
                digital.receiver_binding(digital.read_reference(ref)), ("read", "read_b")
            )
            for fault, message in (
                ({"inverter_vdd": "VSS"}, "controller supply"),
                ({"pad_output": "read"}, "block input"),
                ({"pad_output": "read_b"}, "block input"),
                ({"ie_tie": "tieh"}, "stay unconnected"),
                ({"buffer": True}, "block input"),
                ({"inverter_input": "VDD"}, "make read_b from read"),
                # Floating mode input: read on the bank and inverter only.
                ({"top_read": False}, "not a chip_top port"),
                # Both supply pins of the pad802.OE tie-low cell on VDD.
                ({"tie_vss": "VDD"}, "VDD and VSS rails"),
            ):
                with self.subTest(fault=fault):
                    ref.write_text(reference(**fault))
                    with self.assertRaisesRegex(ValueError, message):
                        digital.receiver_binding(digital.read_reference(ref))
            nets[8] = "ro_read"
            ref.write_text(reference())
            with self.assertRaisesRegex(ValueError, "bench connections"):
                digital.receiver_binding(digital.read_reference(ref))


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

    def test_superseded_pad_records_share_their_reference_and_parasitics(self):
        spef = sha256(CARRIER / "receiver.spef")
        references = set()
        for name, key in (
            ("receiver-measurements-superseded.json", "reference_sha256"),
            ("fixture-release-superseded.json", "reference_sha256"),
            ("bank-receiver-measurements-superseded.json", "reference_sha256"),
            ("bank-current-spectrum-superseded.json", "reference_sha256"),
            ("bank-fixture-release-superseded.json", "receiver_reference_sha256"),
        ):
            with self.subTest(record=name):
                evidence = record(name)
                self.assertEqual(evidence["spef_sha256"], spef)
                references.add(evidence[key])
        self.assertEqual(len(references), 1)

    def test_register_driven_records_share_the_placed_bank_and_models(self):
        placed = json.loads((single.RECORD / "evidence.json").read_text())
        pex = set()
        for name in ("receiver-measurements.json", "bank-receiver-measurements.json",
                     "bank-current-spectrum.json"):
            with self.subTest(record=name):
                evidence = record(name)
                self.assertEqual(evidence["bank_gds_sha256"], placed["gds_sha256"])
                self.assertNotIn("spef_sha256", evidence)
                self.assertNotIn("reference_sha256", evidence)
                self.assertIn("ideal logic source", evidence["read_drive"])
                pex.add(evidence["bank_pex_sha256"])
        self.assertEqual(len(pex), 1)
        settle_record = record("bank-mode-settle.json")
        models = {record(n)["mos_model_sha256"] for n in (
            "receiver-measurements.json", "bank-receiver-measurements.json",
            "bank-current-spectrum.json", "bank-mode-settle.json")}
        self.assertEqual(len(models), 1)
        self.assertEqual(settle_record["bank_gds_sha256"], placed["gds_sha256"])
        self.assertEqual(
            [(c["corner"], c["temperature_c"]) for c in settle_record["cases"]],
            [("typical", 25), ("ss", 125)],
        )
        for case in settle_record["cases"]:
            # One SEL1 frame at the fastest SPI_SCLK is 128 CLK cycles of 40 ns.
            frame_ns = 16 * 8 * 40
            self.assertLess(case["to_frequency_settled_by_ns"], frame_ns)
            self.assertLess(case["to_current_settled_by_ns"], frame_ns)

    def test_frequency_mode_toggles_the_bench_flip_flop_and_current_mode_keeps_it_quiet(self):
        # divider_transitions counts a bench toggle flip-flop, not the cryo_char_ctrl divider.
        nominal = record("receiver-measurements.json")
        states = nominal["states"]
        self.assertEqual(tuple(states), single.NOMINAL)
        self.assertGreater(states["high"]["capture_windows"], 0)
        self.assertEqual(
            states["high"]["divider_transitions"], states["high"]["capture_windows"]
        )
        self.assertEqual(states["low"]["divider_transitions"], 0)
        self.assertEqual(states["bare"]["divider_transitions"], 0)
        self.assertGreater(
            states["low"]["average_vro_current_ua"], states["stopped"]["average_vro_current_ua"]
        )
        self.assertEqual(
            nominal["low_minus_bare_ua"],
            states["low"]["average_vro_current_ua"] - states["bare"]["average_vro_current_ua"],
        )
        spectrum = record("bank-current-spectrum.json")
        self.assertEqual(spectrum["current_spectrum"]["feedback_fault_v"], 0.9)
        self.assertEqual(
            spectrum["states"]["feedback_stalled"]["divider_transitions"], 0
        )

    def test_mode_settle_bench_times_both_edges_at_the_sixteen_gates(self):
        placed = json.loads((single.RECORD / "evidence.json").read_text())
        evidence = record("bank-mode-settle.json")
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
            found, instance = settle.gates_and_instance(pex)
            self.assertEqual(len(found), 16)
            # Enable, local return and substrate guard at ground, vprog on logic.
            self.assertEqual(instance.split()[:7], ["Xbank", "0", "read", "readb", "0", "vro", "vc"])
            self.assertEqual(instance.split()[-2:], ["0", "ro_bank"])
            pex.write_text(f".SUBCKT ro_bank {pins} p15\n{gates}.ENDS\n")
            with self.assertRaisesRegex(ValueError, "22 bank pins"):
                settle.gates_and_instance(pex)

        gates = ["read", "read_b", "read__t1", "read_b__t1"]
        low, high = 0.0, 3.3
        rows = []
        for step in range(settle.END_NS * 1000 // settle.STEP_PS + 1):
            t = step * settle.STEP_PS * 1e-3
            if t < 10.05:
                levels = [low, high, low, high]
            elif t < 10.08:
                levels = [high, high, high, high]
            elif t < 30.06:
                levels = [high, low, high, low]
            elif t < 30.09:
                levels = [low, low, low, low]
            else:
                levels = [low, high, low, high]
            rows.append([t * 1e-9, levels[0], levels[1], *levels])
        self.assertEqual(
            [round(x, 6) for x in settle.settle_times(rows, gates)], [0.08, 0.09]
        )
        # A sample one step late delays the bound to the next sample.
        late = [list(row) for row in rows]
        next(r for r in late if abs(r[0] * 1e9 - 10.08) < 1e-6)[3] = low
        self.assertEqual(
            [round(x, 6) for x in settle.settle_times(late, gates)], [0.085, 0.09]
        )
        # A clamp gate that never reaches its mode leaves the change unsettled.
        stuck = [list(row) for row in rows]
        for r in stuck:
            if r[0] >= 10e-9:
                r[4] = high
        with self.assertRaisesRegex(ValueError, "never settled"):
            settle.settle_times(stuck, gates)
        deck = settle.settle_deck("ss", 125, Path("/pdk"), "CARDS", gates, instance)
        self.assertIn("VREAD read 0 PWL(0 0 10n 0 10.2n 3.3 30n 3.3 30.2n 0)", deck.splitlines())
        self.assertIn("XCOMP read readb vc vc 0 0 gf180mcu_fd_sc_mcu7t5v0__inv_1", deck.splitlines())
        self.assertIn(".lib \"/pdk/libs.tech/ngspice/sm141064.ngspice\" ss", deck.splitlines())
        self.assertIn(".temp 125", deck.splitlines())
        self.assertIn(f"tran {settle.STEP_PS}p {settle.END_NS}n", deck.splitlines())
        self.assertNotIn("bi_24t", deck)

    def test_packing_record_predates_the_isolated_oscillator_footprint(self):
        left, bottom, right, top = record("placement.json")["placements_nm"]["dut_ro_bank"]
        for name in ("packed-footprints.csv", "packed-low-wirelength.csv"):
            with (CARRIER / name).open() as f:
                rows = {row["id"]: row for row in csv.DictReader(f)}
            packed = int(rows["dut_ro_bank"]["width_nm"]), int(rows["dut_ro_bank"]["height_nm"])
            self.assertEqual(packed, (201320, 403860))
            self.assertGreater(right - left, packed[0])
            self.assertGreater(top - bottom, packed[1])


class ReceiverModeSpec(unittest.TestCase):
    def test_decision_record_names_the_register_bit_and_the_unconnected_bond(self):
        record = (ROOT / "spec/0005-oscillator-receiver-mode.md").read_text()
        # The ratifying PR changes the status line; both valid states pass.
        self.assertRegex(record, r"(?m)^Status: (proposed|RATIFIED)$")
        for text in (
            "SEL1[4]", "Reset default", "0 = isolated supply-current measurement",
            "One GF180 7-track inverter", "Unconnected on the standalone package",
            "Stop the oscillator first, change the mode while it is stopped",
            "with `RO_EN` = 0 and the **old** `RO_READ`", "**two-sided** normal tolerance factor",
            "bench toggle flip-flop", "Terminal ripple", "Bank spread",
            "Unqualified pending fixture or silicon",
            "b7d9956a6028427a4d05a774179bfd4df812e250bf9fabf51ecbcfc21eeae125",
        ):
            with self.subTest(text=text):
                self.assertIn(text, record)
        self.assertNotIn("0004-oscillator-receiver-mode", record)
        plan = (ROOT / "spec/die-plan.md").read_text()
        self.assertIn("| Remaining bidir[2:32] | NC |", plan)
        self.assertNotIn("| RO_READ |", plan)
        self.assertIn("SEL1[4]", plan)
        self.assertIn("(0005-oscillator-receiver-mode.md)", (ROOT / "spec/README.md").read_text())
        readout = (ROOT / "spec/selection-readout.md").read_text()
        self.assertIn("before claiming a frequency point", readout)
        self.assertIn("receiver output below the divider threshold", readout)

    def test_flow_text_no_longer_assigns_the_bond_to_the_receiver(self):
        flow = (FLOW / "README.md").read_text()
        self.assertNotIn("The south `bidir_PAD[2]` bond drives RO_READ.", flow)
        self.assertIn("select register, bit `SEL1[4]`", flow)
        for name in ("measure_pad_release.py", "measure_bank_release.py"):
            self.assertFalse((FLOW / name).exists())
        check = (FLOW / "check_receiver_mode.py").read_text()
        self.assertNotIn("bidir_PAD[2]\", else signal", check)
