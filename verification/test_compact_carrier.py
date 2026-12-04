"""Check the fixed carrier routes, tie moves and routing prerequisites in the staged DEF."""

import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from layout import netlist
from layout.selection import route

FLOW = route.ROOT / "flow/shuttle-stream"
DATA = FLOW / "selection-carrier"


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
