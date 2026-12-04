"""Distinguish intrinsic resistor metal from carrier force/sense shorts."""

import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest

import klayout.db as db

FLOW = Path(__file__).resolve().parents[1] / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
from assemble import digest
from fixture_routes import install
from kelvin_probe import BANK, CODES, PORTS, carrier_metals, verify_bank
from prepare_carrier import section


class KelvinCarrierRouting(unittest.TestCase):
    def test_published_routes_replay_on_their_measured_parents(self):
        with gzip.open(FLOW / "device-carrier/input.def.gz", "rt") as src:
            base = section(src.read(), "NETS")
        receiver_dir = FLOW / "device-carrier"
        receiver = section((receiver_dir / "receiver-routes.def").read_text(), "NETS")
        base.update({n: e.replace("+ ROUTED ", "+ FIXED ", 1) for n, e in receiver.items()})
        parent = json.loads((receiver_dir / "receiver-routing.json").read_text())
        pads_dir = FLOW / "pad-control-routing"
        pads = base.copy()
        with gzip.open(pads_dir / "routes.def.gz", "rt") as data:
            install(pads, section(data.read(), "NETS"))
        pad_parent = json.loads((pads_dir / "routing.json").read_text())
        meander_parent = json.loads((FLOW / "meander-routing/routing.json").read_text())
        for stage, folder, nets, before, count in (
            ("oscillators", "oscillator-routing", pads, pad_parent, 277),
            ("fixture-and-kelvin", "meander-routing", base, parent, 325),
            ("passives", "passive-routing", base, meander_parent, 428),
        ):
            with self.subTest(stage=stage):
                root = FLOW / folder
                with gzip.open(root / "routes.def.gz", "rt") as data:
                    added = install(nets, section(data.read(), "NETS"), stage)
                record = json.loads((root / "routing.json").read_text())
                actual = json.loads((root / "interfaces.json").read_text())
                self.assertEqual(record["new_fixed_nets"], len(added))
                self.assertEqual(record["parent_gds_sha256"], before["gds_sha256"])
                self.assertEqual(record["parent_def_sha256"], before["def_sha256"])
                self.assertEqual(record["routes_sha256"], digest(root / "routes.def.gz"))
                self.assertEqual(record["gds_sha256"], actual["gds_sha256"])
                self.assertEqual(record["total_fixed_nets"], count)
                self.assertEqual(actual["signal_nets_physically_connected"], count)
                self.assertEqual(actual["signal_nets"], len(nets))
                if stage == "fixture-and-kelvin":
                    self.assertTrue(PORTS.keys() <= set(added))
                    self.assertEqual(actual["kelvin_meanders"]["independently_routed_ports"], 48)

    def test_intrinsic_connections_and_a_premature_carrier_bridge(self):
        layout = db.Layout()
        layout.dbu = 0.001
        top = layout.create_cell("chip_top")
        master = layout.create_cell(BANK)
        metal = layout.layer(36, 0)
        labels = layout.layer(36, 10)
        lef = [f"MACRO {BANK}"]
        for row, code in enumerate(CODES):
            y = row * 10000
            master.shapes(metal).insert(db.Box(0, y, 7000, y + 1000))
            for column, role in enumerate(("F1", "S1", "F2", "S2")):
                name = f"{role}_{code}"
                x = column * 2000
                master.shapes(labels).insert(db.Text(name, db.Trans(x + 500, y + 500)))
                lef.extend([f"  PIN {name}", "    PORT", "      LAYER Metal2 ;",
                            f"      RECT {x/1000} {y/1000} {x/1000+1} {y/1000+1} ;",
                            "    END", f"  END {name}"])
        lef.append(f"END {BANK}")
        bank = top.insert(db.CellInstArray(master.cell_index(), db.Trans(200, 900)))
        with tempfile.TemporaryDirectory() as tmp:
            lefs = Path(tmp)
            (lefs / (BANK + ".lef")).write_text("\n".join(lef))
            ports = verify_bank(layout, bank, lefs)
            self.assertEqual(carrier_metals(layout, top)[36].count(), 12)
            self.assertEqual(carrier_metals(layout, top, ports)[36].count(), 48)
            top.shapes(metal).insert(db.Box(700, 1300, 2700, 1500))
            self.assertEqual(carrier_metals(layout, top)[36].count(), 12)
            self.assertEqual(carrier_metals(layout, top, ports)[36].count(), 47)
            master.shapes(metal).insert(db.Box(0, 0, 200, 11000))
            with self.assertRaisesRegex(ValueError, "Intrinsic Kelvin conductors"):
                verify_bank(layout, bank, lefs)


class NamedSignalRouting(unittest.TestCase):
    def test_selects_only_requested_signals_and_preserves_fixed_wires(self):
        from fixture_routes import selected

        fixed = "old ( a O ) ( b I ) + USE SIGNAL + FIXED Metal1 ( 0 0 ) ( 1000 * )"
        open_net = "first ( a Y ) ( c I ) + USE SIGNAL"
        nets = {"old": fixed, "first": open_net, "second": "second ( a X ) ( d I ) + USE SIGNAL"}
        chosen = selected(nets, names=["first"])
        self.assertEqual(set(chosen), {"old", "first"})
        chosen["first"] += " + ROUTED Metal1 ( 0 0 ) ( 2000 * )"
        self.assertEqual(install(nets, chosen, names=["first"]), ["first"])
        self.assertEqual(nets["old"], fixed)
        self.assertNotIn("+ FIXED", nets["second"])
        with self.assertRaisesRegex(ValueError, "Unknown requested"):
            selected(nets, names=["misspelled"])
