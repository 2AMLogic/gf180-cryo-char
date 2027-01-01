"""Verification of the 100% wired 45-macro cryo_char_block v2 release bundle (Release A.3)."""

import difflib
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from layout import netlist, records
from layout.block import interface
from layout.lef import parse_macro
from held_layouts import held
from rtl.regenerate import CELL_DIR, LIB, install_library

ROOT = Path(__file__).resolve().parents[1]
BLOCK = ROOT / "layout/block"
V1 = BLOCK / "v1"
V2 = BLOCK / "v2"
CTRL_V2 = BLOCK / "controller_v2"
HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha(path: Path) -> str:
    return _sha_bytes(path.read_bytes())


def _array_stages(defn: dict, codes: dict, banks: dict) -> tuple[dict[str, set[str]], list[str]]:
    """The array nets a block DEF connects, by array bank, and those it does not.

    An array net is a terminal of a cell of one of the five array banks. Connected,
    it joins the pin of its own name on that bank to the same pin on the selector
    bank of its address, ``sw_bank_<address >> 4>``, and to nothing else.
    """
    stages: dict[str, set[str]] = {}
    faults: list[str] = []
    for bank in banks.values():
        for cell in bank["cells"].values():
            address = str(cell["code"])
            selector = f"sw_bank_{cell['code'] >> 4:02d}"
            for name in codes[address]["pins"][address]:
                pins = set(defn["nets"].get(name, []))
                array = next((inst for inst, _ in pins if inst.startswith("dut_array_")), None)
                if array is None or pins != {(array, name), (selector, name)}:
                    faults.append(f"{name}: {sorted(pins)}")
                else:
                    stages.setdefault(array, set()).add(name)
    return stages, faults


def _undrawn(names, correspondence) -> list[str]:
    """The names no conductor of the layout answers for in a compare report.

    A ``net_correspondence`` entry that is not a pin is a net the layout draws,
    named or anonymous, matched to the reference net of that name.
    """
    drawn = {entry["reference"] for entry in correspondence if not entry["pin"]}
    return sorted(set(names) - drawn)


class CryoCharBlockV2BundleTests(unittest.TestCase):
    """Host-portable (no klayout dependency) v2 bundle, socket, netlist and controller checks."""

    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((V2 / "manifest.json").read_text())
        cls.contract = json.loads((V2 / "contract.json").read_text())
        cls.raw_gds = held("block-v2").raw()
        cls.gds_sha256 = _sha_bytes(cls.raw_gds)

    def test_v2_manifest_binds_all_45_macros_386_codes_and_librelane_views(self):
        files = self.manifest["files"]
        self.assertEqual(self.gds_sha256, files["gds"]["sha256"])
        if files["gds"]["path"].endswith(".gz"):  # Git-held: the committed gzip is bound too
            self.assertEqual(_sha(V2 / "cryo_char_block.gds.gz"), files["gds"]["gzip_sha256"])
        else:
            self.assertEqual(held("block-v2").revision.manifest, ROOT / files["gds"]["stored"])
        for key in ("lef", "verilog", "lib", "spice", "def", "pins", "request", "contract"):
            self.assertEqual(_sha(V2 / files[key]["path"]), files[key]["sha256"], key)
        self.assertEqual((V2 / "contract.json").stat().st_size, files["contract"]["bytes"])
        self.assertEqual(_sha(BLOCK / "contract.json"), self.manifest["sources"]["contract"]["sha256"])
        self.assertEqual(self.manifest["macro_count"], 45)
        self.assertEqual(self.manifest["pin_count"], 28)
        self.assertEqual(self.manifest["net_count"], 1412)
        self.assertEqual(self.manifest["active_code_count"], 386)
        self.assertEqual(self.manifest["cut_codes"], [])
        self.assertEqual(self.manifest["outline_um"], {"width": 3048, "height": 1700})
        self.assertEqual(self.manifest["north_metal5_ring_top_um"], 1670.0)
        for key in ("contract", "selection_routing", "pin_groups", "controller_sta"):
            self.assertIn(key, self.manifest["sources"])

    def test_v2_preserves_28_pin_socket_convention_and_restores_arrays_and_mims(self):
        names = interface.pin_names(self.contract)
        self.assertEqual(len(names), 28)
        self.assertIn("RO_READ", names)
        ab_v2 = parse_macro(V2 / "cryo_char_block.lef", "cryo_char_block")
        ab_v1 = parse_macro(V1 / "cryo_char_block.lef", "cryo_char_block")
        self.assertEqual(ab_v2["size_nm"], (3_048_000, 1_700_000))
        self.assertEqual(ab_v2["origin_nm"], (0, 0))
        self.assertEqual(sorted(ab_v2["pins"]), sorted(names))

        # All 17 South Metal2 pins match v1 byte-for-byte in coordinates!
        for spin in self.contract["pin_order"]["south"]:
            self.assertEqual(ab_v2["pins"][spin], ab_v1["pins"][spin], spin)

        # All 9 North Metal4 pins match v1 X-coordinates shifted to y = [1_680_000, 1_700_000]
        for npin in self.contract["pin_order"]["north"]:
            (l2, k2, (x1, y1, x2, y2)), = ab_v2["pins"][npin]
            (l1, _, (vx1, _, vx2, _)), = ab_v1["pins"][npin]
            self.assertEqual((l2, k2, x1, x2, y1, y2), (l1, "RECT", vx1, vx2, 1_680_000, 1_700_000), npin)

        defn = netlist.read_def((V2 / "cryo_char_block.def").read_text())
        self.assertEqual(len(defn["components"]), 45)
        for restored in (
            "dut_array_nthin", "dut_array_pthin", "dut_array_nthick",
            "dut_array_pthick", "dut_array_nnative", "mim_454", "mim_455",
        ):
            self.assertIn(restored, defn["components"])
        self.assertEqual(len(defn["ports"]), 28)
        self.assertEqual(len(defn["nets"]), 1411)  # 1409 component-connected signal nets + VDD + VSS (GUARD is a boundary shield port)

        pins = json.loads((V2 / "pins.json").read_text())
        spice = (V2 / "cryo_char_block.spice").read_text()
        self.assertEqual(spice, netlist.emit(defn, pins["cells"], [], joined=pins["joined"], top="cryo_char_block"))

    def test_v2_oscillator_contract_matches_delivered_connections(self):
        self.assertEqual(self.contract["oscillator_mode"]["open"], [
            "Decision 0005 ratification",
            "verification of divided-frequency readout at RO_OUT",
        ])
        defn = netlist.read_def((V2 / "cryo_char_block.def").read_text())
        nets = defn["nets"]
        self.assertIn("RO_READ", defn["ports"])
        self.assertCountEqual(nets["RO_READ"], [("ctrl", "ro_read"), ("dut_ro_bank", "read")])
        self.assertCountEqual(nets["ro_read_b"], [("ctrl", "ro_read_b"), ("dut_ro_bank", "read_b")])
        self.assertIn("RO_OUT", defn["ports"])
        self.assertEqual(nets["RO_OUT"], [("ctrl", "ro_out")])

        ring_codes = (482, 483, 484, 487, 994, 995, 996, 999)
        for index, code in enumerate(ring_codes):
            clock = f"ro_clk[{index}]"
            self.assertCountEqual(nets[clock], [("ctrl", clock), ("dut_ro_bank", f"ro_clk_{code}")], clock)
        for pin, force in (("vro", "F1"), ("vss", "F2")):
            switches = [(f"sw_bank_{code >> 4}", f"{force}_{code}") for code in ring_codes]
            self.assertCountEqual(nets[f"ring_{pin}"], [("dut_ro_bank", pin), *switches], pin)

    def test_v2_wires_all_386_codes_bank26_moscaps_zero_floating_switch_enables_and_cal_short_511(self):
        defn = netlist.read_def((V2 / "cryo_char_block.def").read_text())
        pins = json.loads((V2 / "pins.json").read_text())
        conn = netlist.connections(defn, pins["cells"])
        bi = json.loads((ROOT / "layout/selection/bus-interface.json").read_text())

        # 1. Defect #1 regression: sw_bank_26 men02/11/12/13 + men_b02/11/12/13 and 11 MOScap nets
        for m in (2, 11, 12, 13):
            self.assertEqual(conn[("sw_bank_26", f"men{m:02d}")], f"member_enable[{m}]")
            self.assertEqual(conn[("sw_bank_26", f"men_b{m:02d}")], f"member_enable_b[{m}]")
        for mpin in (
            "F1_418", "F2_418",
            "F1_427", "F2_427", "F3_427",
            "F1_428", "F2_428", "F3_428",
            "F1_429", "F2_429", "F3_429",
        ):
            self.assertEqual(conn[("sw_bank_26", mpin)], mpin)
            self.assertEqual(conn[("dut_moscap_bank", mpin)], mpin)

        # 2. Defect #2 regression: sw_bank_31 ADDR=511 4-wire Kelvin CAL-SHORT star bridge
        for kpin in ("F1_511", "S1_511", "F2_511", "S2_511"):
            self.assertEqual(conn[("sw_bank_31", kpin)], "cal_short_511")

        # 3. Exhaustive check across all 386 active codes & all 258 expected unconnected pins
        active_addrs = 0
        for entry in bi["codes"].values():
            for addr_s, pin_list in entry.get("pins", {}).items():
                addr = int(addr_s)
                active_addrs += 1
                bank, member = addr >> 4, addr & 15
                sw = f"sw_bank_{bank:02d}"
                self.assertEqual(conn[(sw, "ben")], f"bank_enable[{bank}]")
                self.assertEqual(conn[(sw, "ben_b")], f"bank_enable_b[{bank}]")
                self.assertEqual(conn[(sw, f"men{member:02d}")], f"member_enable[{member}]")
                self.assertEqual(conn[(sw, f"men_b{member:02d}")], f"member_enable_b[{member}]")
                if addr == 510:
                    for p in pin_list:
                        self.assertNotIn((sw, p), conn)
                    continue
                shared = bi["classes"][entry["class"]]["sense_contact"] == "shared"
                for p in pin_list:
                    if shared and p.startswith("S"):
                        continue
                    self.assertIn((sw, p), conn, f"Unconnected {sw}.{p} for ADDR={addr}")
        self.assertEqual(active_addrs, 386)

        # Every remaining unconnected pin in cryo_char_block must be either:
        # - one of ctrl's 70 bank_enable/bank_enable_b outputs for unpopulated bank indices,
        # - one of the 184 internal bank-local bus probe labels (F*_Bxx / S*_Bxx), or
        # - one of the 4 CAL-OPEN (ADDR=510) terminals on sw_bank_31.
        unconnected = []
        for inst, master in sorted(defn["components"].items()):
            gmaster = netlist.gds_master(master, pins["cells"])
            for p in pins["cells"][gmaster]:
                if (inst, p) not in conn:
                    unconnected.append((inst, p))
        self.assertEqual(len(unconnected), 258)
        for inst, p in unconnected:
            if inst == "ctrl" and p.startswith("bank_enable"):
                continue
            if inst.startswith("sw_bank_") and p.endswith(f"_B{inst[-2:]}"):
                continue
            self.assertEqual((inst, p), ("sw_bank_31", p))
            self.assertIn(p, {"F1_510", "S1_510", "F2_510", "S2_510"})

    def test_v2_controller_differs_from_attested_rtl_only_in_decision_0005_ports(self):
        base = (ROOT / "rtl/cryo_char_ctrl.v").read_text().splitlines()
        v2 = (CTRL_V2 / "cryo_char_ctrl.v").read_text().splitlines()
        removed, added = [], []
        for line in difflib.unified_diff(base, v2, lineterm="", n=0):
            if line.startswith(("---", "+++", "@@")):
                continue
            (removed if line[0] == "-" else added).append(line[1:].strip())
        self.assertTrue(removed[0].startswith("input  wire clk, rst_n, meas_en, ro_en,"))
        self.assertTrue(removed[1].startswith("output wire ready, ro_out,"))
        self.assertEqual(removed[2:], ["// Clear with the ring stopped. Release in its own clock domain."])
        self.assertIn("ro_read,", added[0])
        self.assertIn("ro_read_b,", added[1])
        self.assertTrue(any("ro_mode_inv" in line for line in added))
        self.assertEqual(len(added), 2 + 10)

    def test_v2_controller_rtl_and_delivered_gate_netlist_pass_1024_code_bench(self):
        asbuilt = (CTRL_V2 / "cryo_char_ctrl.asbuilt.v").read_text()
        self.assertIn("gf180mcu_fd_sc_mcu7t5v0__inv_1 ro_mode_inv", asbuilt)
        if not (shutil.which("iverilog") and shutil.which("vvp")):
            self.skipTest("iverilog/vvp not installed: the controller bench was not run")
        with tempfile.TemporaryDirectory() as tmp:
            working = Path(tmp)
            # 1. RTL 1024-code simulation
            inv_stub = working / "inv_1_stub.v"
            inv_stub.write_text(
                "module gf180mcu_fd_sc_mcu7t5v0__inv_1(input I, output ZN, inout VDD, inout VSS);\n"
                "  assign ZN = ~I;\n"
                "endmodule\n"
            )
            rtl_vvp = working / "ctrl_v2_rtl.vvp"
            subprocess.run(
                [
                    "iverilog", "-g2012", "-o", str(rtl_vvp),
                    str(inv_stub),
                    str(ROOT / "rtl/selector.v"),
                    str(CTRL_V2 / "tb_ctrl_v2.v"),
                    str(CTRL_V2 / "cryo_char_ctrl.v"),
                ],
                check=True,
            )
            out_rtl = subprocess.check_output(["vvp", str(rtl_vvp)], text=True)
            self.assertIn("SIM PASS: valid_codes=386 blocked_codes=638", out_rtl)

            # 2. Gate-level (.gl.v) 1024-code simulation against real GF180D standard-cell models
            offline = os.environ.get("CRYO_SHUTTLE_PDK")
            pdk = Path(offline) if offline else working / "pdk"
            if not offline:
                install_library(pdk)
            models = pdk / CELL_DIR / "verilog"
            gl_vvp = working / "ctrl_v2_gl.vvp"
            subprocess.run(
                [
                    "iverilog", "-g2012", "-DFUNCTIONAL", "-s", "tb_ctrl_v2", "-o", str(gl_vvp),
                    str(CTRL_V2 / "tb_ctrl_v2.v"),
                    str(CTRL_V2 / "cryo_char_ctrl.gl.v"),
                    str(models / "primitives.v"),
                    str(models / f"{LIB}.v"),
                ],
                check=True,
            )
            out_gl = subprocess.check_output(["vvp", str(gl_vvp)], text=True)
            self.assertIn("SIM PASS: valid_codes=386 blocked_codes=638", out_gl)


class CryoCharBlockV2RecordTests(unittest.TestCase):
    """Committed Spot blockcheck record binding the delivered v2 GDS, DEF and SPICE."""

    def _passing_bundles(self) -> list[Path]:
        """Intact Spot blockcheck bundles that bind the delivered v2 GDS, DEF and SPICE, oldest first."""
        bundles = sorted((BLOCK / "records").glob("*/record.json"))
        self.assertTrue(bundles, "no block check record under layout/block/records")
        manifest = json.loads((V2 / "manifest.json").read_text())
        files = manifest["files"]
        accepted_gds_shas = {files["gds"]["sha256"], files["gds"].get("gzip_sha256")}
        matches = []
        for path in bundles:
            self.assertEqual(records.check_intact(path.parent), [], path)
            record = records.load_record(path.parent)
            if (
                record.get("status") == "pass"
                and record["input"]["unfilled"]["sha256"] in accepted_gds_shas
                and record["input"]["def"]["sha256"] == files["def"]["sha256"]
                and _sha(path.parent / "cryo_char_block.spice") == files["spice"]["sha256"]
            ):
                matches.append(path.parent)
        return matches

    def test_the_v2_block_check_record_passes_for_the_delivered_v2_block(self):
        matches = self._passing_bundles()
        self.assertTrue(matches, "no passing Spot record for the delivered v2 GDS, DEF and SPICE")
        record = records.load_record(matches[-1])
        self.assertEqual(record["schema"], records.SCHEMA_BLOCKCHECK)
        self.assertEqual(record["top"], "cryo_char_block")
        self.assertEqual(record["input"]["fill"]["sha256"]["unfilled"], record["input"]["unfilled"]["sha256"])
        self.assertEqual(record["input"]["fill"]["sha256"]["filled"], record["gds"]["sha256"])
        self.assertEqual(record["open_control"]["break"], "ctrl.clk")
        self.assertEqual(record["open_control"]["status"], "mismatch")
        self.assertEqual(
            [e["net"]["reference"] for e in record["open_control"]["opened_net_entries"]],
            ["OPEN_CTRL_CLK"],
        )
        pins = json.loads((V2 / "pins.json").read_text())
        self.assertEqual(record["pins"]["joined"], pins["joined"])
        self.assertEqual(record["pins"]["boundary"], 28)
        self.assertEqual(record["lvs"]["status"], "match")
        self.assertEqual(
            record["lvs"]["counts"]["nets"]["layout"],
            record["lvs"]["counts"]["nets"]["reference"],
        )
        self.assertEqual(record["lvs"]["counts"]["pins"]["layout"], 28)
        self.assertEqual(record["lvs"]["counts"]["pins"]["reference"], 28)
        self.assertEqual(record["drc"]["status"], "clean")
        self.assertEqual(
            [(s["stage"], s["violation_count"], s["clean"]) for s in record["drc"]["stages"]],
            [("drc", 0, True), ("density", 0, True), ("antenna", 0, True)],
        )
        self.assertEqual(record["check"]["status"], "match")
        toolchain = json.loads((ROOT / "layout/toolchain.json").read_text())
        klt_commit = "g" + toolchain["klt_last_verified_commit"][:12]
        self.assertIn(klt_commit, record["lvs"]["provenance"]["klt_version"])
        for stage in record["drc"]["stages"]:
            self.assertIn(klt_commit, stage["provenance"]["klt_version"])
            self.assertEqual(
                stage["provenance"]["pdk"],
                "open_pdks " + toolchain["wafer_space"]["pdk"]["open_pdks_commit"],
            )
        self.assertEqual(record["gds"]["sha256"], record["input"]["gds"]["sha256"])
        self.assertIn("artifact", record["gds"], "passing v2 blockcheck record must publish its filled GDS artifact")
        self.assertEqual(record["gds"]["artifact"]["sha256"], record["gds"]["sha256"])
        artifacts = json.loads((ROOT / "layout/artifacts.json").read_text())["entries"]
        self.assertIn(record["gds"]["artifact"]["sha256"], {e["sha256"] for e in artifacts})

    def test_every_net_of_the_five_array_stages_is_drawn_in_the_delivered_block(self):
        codes = json.loads((ROOT / "layout/selection/bus-interface.json").read_text())["codes"]
        banks = json.loads((ROOT / "design/array-banks/interface.json").read_text())["banks"]
        defn = netlist.read_def((V2 / "cryo_char_block.def").read_text())
        stages, faults = _array_stages(defn, codes, banks)
        self.assertEqual(faults, [])
        names = set().union(*stages.values())
        self.assertEqual(len(names), 1040)
        self.assertEqual(sorted(stages), sorted("dut_" + bank["top"] for bank in banks.values()))

        trial = json.loads((ROOT / "flow/shuttle-stream/device-carrier/array-trial.json").read_text())
        for stage in trial["stage_order"]:
            bank = "dut_" + stage.replace("-", "_")
            self.assertEqual(len(stages[bank]), trial["stages"][stage]["global"]["nets"], stage)
        native = trial["stages"]["array-nnative"]["detailed"]
        self.assertEqual(stages["dut_array_nnative"], set(native["routed"]) | set(native["left_open"]))

        bundles = self._passing_bundles()
        self.assertTrue(bundles, "no passing Spot record for the delivered v2 GDS, DEF and SPICE")
        for bundle in bundles:
            lvs = json.loads((bundle / "lvs.json").read_text())
            self.assertEqual((lvs["status"], lvs["error_count"]), ("match", 0), bundle)
            self.assertEqual(_undrawn(names, lvs["net_correspondence"]), [], bundle)

        left_out = {**defn, "nets": {n: p for n, p in defn["nets"].items() if n != "F1_256"}}
        stages, faults = _array_stages(left_out, codes, banks)
        self.assertEqual((sum(map(len, stages.values())), faults), (1039, ["F1_256: []"]))
        stray = [("dut_array_nthick", "F1_256"), ("sw_bank_17", "F1_256")]
        stages, faults = _array_stages({**defn, "nets": {**defn["nets"], "F1_256": stray}}, codes, banks)
        self.assertEqual((sum(map(len, stages.values())), faults), (1039, [f"F1_256: {sorted(stray)}"]))
        correspondence = json.loads((bundles[-1] / "lvs.json").read_text())["net_correspondence"]
        self.assertEqual(_undrawn(names, [e for e in correspondence if e["reference"] != "F1_256"]), ["F1_256"])


@unittest.skipUnless(HAS_KLAYOUT, "klayout Python module not installed on this host")
class CryoCharBlockV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import klayout.db as db

        raw_gds = held("block-v2").raw()
        with tempfile.TemporaryDirectory() as tmp:
            stream = Path(tmp) / "cryo_char_block.gds"
            stream.write_bytes(raw_gds)
            cls.layout = db.Layout()
            cls.layout.read(str(stream))
        cls.top = cls.layout.cell("cryo_char_block")

    def test_v2_contract_replays_byte_for_byte(self):
        from layout.block.build_v2 import v2_contract

        expected = json.dumps(v2_contract(), indent=2, sort_keys=True) + "\n"
        self.assertEqual((V2 / "contract.json").read_bytes(), expected.encode())

    def test_v2_outline_origin_zero_passivation_and_inset_north_metal5_ring(self):
        import klayout.db as db

        self.assertEqual([c.name for c in self.layout.top_cells()], ["cryo_char_block"])
        self.assertEqual(self.layout.dbu, 0.001)
        box = self.top.bbox()
        self.assertEqual((box.left, box.bottom, box.right, box.top), (0, 0, 3_048_000, 1_700_000))
        pr_li = self.layout.find_layer(0, 0)
        self.assertIsNotNone(pr_li, "Missing PR_bndry (0/0) layer in cryo_char_block v2 GDS")
        pr_reg = db.Region(self.top.shapes(pr_li))
        self.assertFalse(pr_reg.is_empty(), "Top cell cryo_char_block lacks direct PR_bndry (0/0) shape")
        pr_box = pr_reg.bbox()
        self.assertEqual((pr_box.left, pr_box.bottom, pr_box.right, pr_box.top), (0, 0, 3_048_000, 1_700_000))
        abstract = parse_macro(V2 / "cryo_char_block.lef", "cryo_char_block")
        self.assertEqual(abstract["size_nm"], (3_048_000, 1_700_000))
        self.assertEqual(abstract["origin_nm"], (0, 0))

        pad_li = self.layout.find_layer(37, 0)
        if pad_li is not None:
            self.assertTrue(db.Region(self.top.begin_shapes_rec(pad_li)).is_empty())

        m5_reg = db.Region(self.top.begin_shapes_rec(self.layout.layer(81, 0)))
        north_keepout = db.Region(db.Box(0, 1_676_000, 3_048_000, 1_700_000))
        self.assertTrue((m5_reg & north_keepout).is_empty(), "Found Metal5 at y >= 1676 um (y_max - 24 um)")


if __name__ == "__main__":
    unittest.main()
