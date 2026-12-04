"""Fault controls for the oscillator carrier's measurement benches and bond probe."""

from pathlib import Path
from subprocess import CompletedProcess
import sys
import tempfile
import unittest
from unittest.mock import patch

import klayout.db as db

FLOW = Path(__file__).resolve().parents[1] / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
import measure_bank_receiver as bank
import measure_receiver_mode as single
from probe_carrier import receiver_bond


class CarrierReceiver(unittest.TestCase):
    def test_carrier_decks_and_double_toggle_fault(self):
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
            if bench is bank.run:
                codes = [483, 484, 487, 994, 995, 996, 999]
                loads = [line for line in deck.splitlines() if line.startswith("Cidle")]
                self.assertIn("Cidle483 clk483 0 13.681018f", loads)
                expected = []
                for port, code in enumerate(codes, 1):
                    load, _ = bank.measure.routed_ring.tree(port)
                    expected.append(f"Cidle{code} clk{code} 0 {load}f")
                self.assertEqual(loads, expected)
            rows = []
            for ns in range(501):
                raw = 1.8 if ns % 70 >= 20 else 0
                if state in ("stopped", "feedback_stalled"):
                    raw = 1.8
                divider = 3.3 if 30 <= ns % 70 < 45 else 0
                rows.append(f"{ns * 1e-9} {raw} {divider} -0.00002 0 0 0 0")
            (cwd / "wave.dat").write_text("\n".join(rows))
            (cwd / "ctrl.dat").write_text("0 0 0 3.3\n5e-7 0 0 3.3\n")
            return CompletedProcess(command, 0, "", "")

        with patch("subprocess.run", side_effect=simulate):
            for bench in (single.run_fixture, bank.run):
                states = ("released", "bare")
                if bench is bank.run:
                    states += ("stopped", "feedback_stalled")
                for state in states:
                    with self.subTest(bench=bench, state=state):
                        with self.assertRaisesRegex(
                            ValueError, "Unexpected divider activity"
                        ):
                            bench(state, "", Path("/pdk"), "ngspice")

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
        lib = single.measure.routed_ring.LIBRARY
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
            standard_cells = pdk / single.measure.ring_clock.cell_path(lib)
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
