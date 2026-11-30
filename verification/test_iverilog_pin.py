"""The Icarus Verilog version lives in signoff/iverilog-pin.txt alone: the
evidence workflow installs that package and the item-9 inventory names it."""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIN = ROOT / "signoff/iverilog-pin.txt"
INVENTORY = ROOT / "signoff/attest/item9-digital.json"
WORKFLOW = ROOT / ".github/workflows/evidence.yml"
BARE_IVERILOG = r'(?<![\w"/.-])iverilog(?![\w=.-])'


class IverilogPinTest(unittest.TestCase):
    def test_pin_is_one_debian_package_version(self):
        pin = PIN.read_text()
        self.assertRegex(pin, r"^\d[0-9A-Za-z.+:~]*(-[0-9A-Za-z.+:~]+)?\n$")

    def test_inventory_names_the_pin_and_binds_the_pin_file(self):
        inventory = json.loads(INVENTORY.read_text())
        self.assertEqual(
            inventory["pins"]["tools"]["iverilog"], PIN.read_text().strip()
        )
        self.assertIn("signoff/iverilog-pin.txt", inventory["testbenches"])

    def test_evidence_workflow_installs_the_pinned_package(self):
        workflow = WORKFLOW.read_text()
        self.assertRegex(workflow, r"iverilog=\$\(cat signoff/iverilog-pin\.txt\)")
        self.assertNotRegex(workflow, "apt-get install[^\n]*" + BARE_IVERILOG)

    def test_cold_starts_name_the_pinned_release(self):
        release = PIN.read_text().strip().split("-")[0]
        for document in ("rtl/README.md", "README.md"):
            with self.subTest(document):
                self.assertIn(
                    f"Icarus Verilog {release}", (ROOT / document).read_text()
                )
