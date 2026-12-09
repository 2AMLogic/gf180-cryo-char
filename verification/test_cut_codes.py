"""T3 evidence for the reserved Run 3 cut codes 454 and 455 (Decision 0004).

The earlier gate netlist, ``rtl/cryo_char_ctrl.gl.v``, is synthesized with the
default CUT_PATHS=0, so the reserved codes still enable a path. That recorded
result stays pinned to its digest (it is superseded, not deleted). The v1
controller, ``layout/block/controller/cryo_char_ctrl.gl.v``, is re-synthesized
with both mask bits set: ``test_delivered_netlist_opens_both_cut_codes`` is the
acceptance test and runs on it against its own digest.
"""
import hashlib
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from rtl.regenerate import CELL_DIR, LIB, install_library


ROOT = Path(__file__).resolve().parents[1]
SUPERSEDED_NETLIST = "rtl/cryo_char_ctrl.gl.v"
SUPERSEDED_NETLIST_SHA256 = "edba685c99d6f2383fbadfe49650551380d94787fb3e6564ed735a4ff9952551"
DELIVERED_NETLIST = "layout/block/controller/cryo_char_ctrl.gl.v"
DELIVERED_NETLIST_SHA256 = "be02a3498cf1610898d343be6221c8dd63f68ed8a9f9deb8f589abec2f857610"
OBSERVATION = re.compile(
    r"CUTOBS code=(\d+) edge=(\d+) ready=(\d) banks=(\d+) bank=(-?\d+) "
    r"members=(\d+) member=(-?\d+) ring=([0-9a-f]+) bank_b_ok=(\d) member_b_ok=(\d) open=(\d)")


def run_bench(working, sources, flags=()):
    image = working / "cut.vvp"
    subprocess.run(["iverilog", "-g2012", "-DFUNCTIONAL", *flags, "-s", "tb_cut_codes",
                    "-o", image, ROOT / "verification/tb_cut_codes.v", *sources], check=True)
    out = subprocess.run(["vvp", image], check=True, stdout=subprocess.PIPE, text=True).stdout
    rows = [tuple(int(v, 16) if i == 7 else int(v) for i, v in enumerate(m.groups()))
            for m in OBSERVATION.finditer(out)]
    violations = int(re.search(r"CUT_VIOLATIONS=(\d+)", out).group(1))
    assert "CUTSETUP_FAIL" not in out
    return rows, violations


class CutCodeTest(unittest.TestCase):
    def gate_level(self, path=DELIVERED_NETLIST, digest=DELIVERED_NETLIST_SHA256):
        netlist = ROOT / path
        self.assertEqual(hashlib.sha256(netlist.read_bytes()).hexdigest(), digest,
                         "the gate netlist changed: re-record this module's result against its new digest")
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        working = Path(scratch.name)
        offline = os.environ.get("CRYO_SHUTTLE_PDK")
        pdk = Path(offline) if offline else working / "pdk"
        if not offline:
            install_library(pdk)
        models = pdk / CELL_DIR / "verilog"
        return run_bench(working, [netlist, models / "primitives.v", models / f"{LIB}.v"])

    def test_superseded_netlist_result_is_recorded(self):
        # Row fields: code, edge, ready, banks, bank, members, member, ring,
        # bank_b_ok, member_b_ok, open. Edge 1 is the blank cycle of the
        # two-edge selection; edges 2-4 are the held code.
        rows, violations = self.gate_level(SUPERSEDED_NETLIST, SUPERSEDED_NETLIST_SHA256)
        self.assertEqual(len(rows), 8)
        for code, member in ((454, 6), (455, 7)):
            held = [r for r in rows if r[0] == code]
            self.assertEqual(held[0][2:], (0, 0, -1, 0, -1, 0, 1, 1, 1))
            for row in held[1:]:
                self.assertEqual(row[2:], (1, 1, 28, 1, member, 0, 1, 1, 0),
                                 f"code {code} edge {row[1]}")
        self.assertEqual(violations, 6)

    def test_delivered_netlist_opens_both_cut_codes(self):
        rows, violations = self.gate_level()
        self.assertEqual(len(rows), 8)
        self.assertTrue(all(r[10] == 1 for r in rows))
        self.assertEqual(violations, 0)

    def test_delivered_netlist_blocks_all_cut_and_unmapped_codes(self):
        # The 1024-code bench (80 valid, 944 cut/unmapped) on the delivered
        # gate netlist and the real PDK cell models, not the RTL.
        netlist = ROOT / DELIVERED_NETLIST
        self.assertEqual(hashlib.sha256(netlist.read_bytes()).hexdigest(), DELIVERED_NETLIST_SHA256,
                         "the gate netlist changed: re-record this module's result against its new digest")
        with tempfile.TemporaryDirectory() as scratch:
            working = Path(scratch)
            offline = os.environ.get("CRYO_SHUTTLE_PDK")
            pdk = Path(offline) if offline else working / "pdk"
            if not offline:
                install_library(pdk)
            models = pdk / CELL_DIR / "verilog"
            image = working / "ctrl_gl.vvp"
            subprocess.run(["iverilog", "-g2012", "-DFUNCTIONAL", "-s", "tb_ctrl_v1", "-o", image,
                            ROOT / "layout/block/controller/tb_ctrl_v1.v", netlist,
                            models / "primitives.v", models / f"{LIB}.v"], check=True)
            out = subprocess.run(["vvp", image], check=True, stdout=subprocess.PIPE, text=True).stdout
        self.assertIn("SIM PASS: valid_codes=80 blocked_codes=944", out)

    def test_rtl_with_both_mask_bits_opens_both_cut_codes(self):
        sources = [ROOT / "rtl/selector.v", ROOT / "rtl/cryo_char_ctrl.v"]
        with tempfile.TemporaryDirectory() as scratch:
            rows, violations = run_bench(Path(scratch), sources, ["-DCUTS"])
            self.assertEqual(len(rows), 8)
            self.assertTrue(all(r[10] == 1 for r in rows))
            self.assertEqual(violations, 0)
            _, default_violations = run_bench(Path(scratch), sources)
            self.assertEqual(default_violations, 6)


if __name__ == "__main__":
    unittest.main()
