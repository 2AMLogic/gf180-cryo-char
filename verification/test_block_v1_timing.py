"""The v1 Liberty abstract must bound the committed controller STA (no klayout needed)."""
import hashlib
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
V1 = ROOT / "layout/block/v1"
STA = json.loads((ROOT / "layout/block/controller/sta/ctrl_v1_sta.json").read_text())["worst"]


def constraints(lib: str, pin: str, kind: str) -> list:
    start = lib.index('pin ("%s")' % pin)
    nxt = lib.find("pin (", start + 5)
    text = lib[start:nxt if nxt > 0 else len(lib)]
    sec = re.search(r"timing_type : %s;(.*?)\n\s*\}\n" % kind, text, re.S).group(1)
    found = [float(v) for v in re.findall(r'values \("([\d.]+)"\)', sec)]
    assert found, (pin, kind)
    return found


class BlockV1TimingTest(unittest.TestCase):
    lib = (V1 / "cryo_char_block.lib").read_text()

    def test_nominal_voltage_is_the_controller_domain(self):
        self.assertIn("nom_voltage : 3.3;", self.lib)

    def test_addr_constraints_bound_the_sta(self):
        for i in range(10):
            pin = f"ADDR[{i}]"
            self.assertTrue(all(v >= STA["ADDR"]["setup_requirement_ns"] for v in constraints(self.lib, pin, "setup_rising")))
            self.assertTrue(all(v >= STA["ADDR"]["hold_requirement_ns"] for v in constraints(self.lib, pin, "hold_rising")))

    def test_control_constraints_bound_the_sta(self):
        for pin in ("MEAS_EN", "RST_N"):
            self.assertTrue(all(v >= STA[pin]["setup_requirement_ns"] for v in constraints(self.lib, pin, "setup_rising")), pin)
            self.assertTrue(all(v >= STA[pin]["hold_requirement_ns"] for v in constraints(self.lib, pin, "hold_rising")), pin)

    def test_ready_clock_to_output_bounds_the_sta(self):
        delay = float(re.search(r'cell_rise \(scalar\) \{ values \("([\d.]+)"\)', self.lib).group(1))
        self.assertGreaterEqual(delay, STA["READY"]["clk_to_out_ns"])

    def test_manifest_binds_the_lib_digest_and_provenance(self):
        m = json.loads((V1 / "manifest.json").read_text())
        self.assertEqual(m["files"]["lib"]["sha256"], hashlib.sha256((V1 / "cryo_char_block.lib").read_bytes()).hexdigest())
        self.assertEqual(m["timing_provenance"]["nom_voltage"], 3.3)
        self.assertTrue((ROOT / m["timing_provenance"]["report"]).is_file())


if __name__ == "__main__":
    unittest.main()
