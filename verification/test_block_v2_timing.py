"""The v2 Liberty abstract must bound the committed v2 controller STA (no klayout needed)."""
import hashlib
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "layout/block/v2"
STA_PATH = ROOT / "layout/block/controller_v2/sta/ctrl_v2_sta.json"


def constraints(lib: str, pin: str, kind: str) -> list[float]:
    start = lib.index(f'pin ("{pin}")')
    nxt = lib.find("pin (", start + 5)
    text = lib[start:nxt if nxt > 0 else len(lib)]
    sec = re.search(rf"timing_type : {kind};(.*?)\n\s*\}}\n", text, re.S).group(1)
    found = [float(v) for v in re.findall(r'values \("([\d.]+)"\)', sec)]
    assert found, (pin, kind)
    return found


class BlockV2TimingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = (V2 / "cryo_char_block.lib").read_text()
        cls.sta = json.loads(STA_PATH.read_text())["worst"]

    def test_nominal_voltage_and_area_match_v2_block(self):
        self.assertIn("nom_voltage : 3.3;", self.lib)
        self.assertIn("area : 5181600.0;", self.lib)

    def test_addr_constraints_bound_the_sta(self):
        for i in range(10):
            pin = f"ADDR[{i}]"
            self.assertTrue(all(v >= self.sta["ADDR"]["setup_requirement_ns"] for v in constraints(self.lib, pin, "setup_rising")))
            self.assertTrue(all(v >= self.sta["ADDR"]["hold_requirement_ns"] for v in constraints(self.lib, pin, "hold_rising")))

    def test_control_constraints_bound_the_sta(self):
        for pin in ("MEAS_EN", "RST_N"):
            self.assertTrue(all(v >= self.sta[pin]["setup_requirement_ns"] for v in constraints(self.lib, pin, "setup_rising")), pin)
            self.assertTrue(all(v >= self.sta[pin]["hold_requirement_ns"] for v in constraints(self.lib, pin, "hold_rising")), pin)

    def test_ready_clock_to_output_bounds_the_sta(self):
        delay = float(re.search(r'cell_rise \(scalar\) \{ values \("([\d.]+)"\)', self.lib).group(1))
        self.assertGreaterEqual(delay, self.sta["READY"]["clk_to_out_ns"])

    def test_manifest_binds_the_lib_digest_and_provenance(self):
        m = json.loads((V2 / "manifest.json").read_text())
        self.assertEqual(m["files"]["lib"]["sha256"], hashlib.sha256((V2 / "cryo_char_block.lib").read_bytes()).hexdigest())
        self.assertEqual(m["timing_provenance"]["nom_voltage"], 3.3)
        self.assertTrue((ROOT / m["timing_provenance"]["report"]).is_file())
        self.assertEqual(
            m["sources"]["controller_sta"]["sha256"],
            hashlib.sha256(STA_PATH.read_bytes()).hexdigest(),
        )


if __name__ == "__main__":
    unittest.main()
