"""Verification of the 100% wired 38-macro cryo_char_block v1 release bundle (#405, #422)."""

import difflib
import gzip
import hashlib
import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from layout import netlist, records
from layout.block import interface
from layout.lef import parse_macro

ROOT = Path(__file__).resolve().parents[1]
BLOCK = ROOT / "layout/block"
V1 = BLOCK / "v1"
CTRL_V1 = BLOCK / "controller"
HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha(path: Path) -> str:
    return _sha_bytes(path.read_bytes())


class CryoCharBlockV1BundleTests(unittest.TestCase):
    """Host-portable (no klayout dependency) v1 bundle, netlist and controller checks."""

    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((V1 / "manifest.json").read_text())
        cls.contract = json.loads((V1 / "contract.json").read_text())
        cls.raw_gds = gzip.decompress((V1 / "cryo_char_block.gds.gz").read_bytes())
        cls.gds_sha256 = _sha_bytes(cls.raw_gds)

    def test_v1_manifest_binds_all_librelane_views_by_sha256(self):
        files = self.manifest["files"]
        self.assertEqual(self.gds_sha256, files["gds"]["sha256"])
        self.assertEqual(_sha(V1 / "cryo_char_block.gds.gz"), files["gds"]["gzip_sha256"])
        for key in ("lef", "verilog", "lib", "spice", "def", "pins", "request", "contract"):
            self.assertEqual(_sha(V1 / files[key]["path"]), files[key]["sha256"], key)
        self.assertEqual(self.manifest["macro_count"], 38)
        self.assertEqual(self.manifest["pin_count"], 28)
        self.assertEqual(self.manifest["net_count"], 356)
        self.assertEqual(self.manifest["cut_codes"], sorted([*range(1, 153), *range(249, 401), 454, 455]))

    def test_v1_exposes_28_pins_including_decision_0005_ro_read_and_356_nets(self):
        names = interface.pin_names(self.contract)
        self.assertEqual(len(names), 28)
        self.assertIn("RO_READ", names)
        abstract = parse_macro(V1 / "cryo_char_block.lef", "cryo_char_block")
        self.assertEqual(sorted(abstract["pins"]), sorted(names))
        ro_read_ports = abstract["pins"]["RO_READ"]
        self.assertEqual(len(ro_read_ports), 1)
        self.assertEqual(ro_read_ports[0][0], "Metal2")
        self.assertEqual(ro_read_ports[0][2], (1_142_670, 0, 1_142_950, 40_200))

        vlog = (V1 / "cryo_char_block.v").read_text()
        self.assertIn("input  wire       RO_READ,", vlog)
        lib = (V1 / "cryo_char_block.lib").read_text()
        self.assertIn('pin ("RO_READ")', lib)
        self.assertIn("timing_type : hold_rising;", lib)

        defn = netlist.read_def((V1 / "cryo_char_block.def").read_text())
        self.assertEqual(len(defn["components"]), 38)
        self.assertEqual(len(defn["ports"]), 28)
        self.assertIn("GUARD", defn["ports"])
        self.assertEqual(len(defn["nets"]), 355)
        self.assertIn(("dut_ro_bank", "read"), defn["nets"]["RO_READ"])
        self.assertIn(("ctrl", "ro_read"), defn["nets"]["RO_READ"])
        self.assertEqual(defn["nets"]["ro_read_b"], [("ctrl", "ro_read_b"), ("dut_ro_bank", "read_b")])

        pins = json.loads((V1 / "pins.json").read_text())
        spice = (V1 / "cryo_char_block.spice").read_text()
        self.assertEqual(spice, netlist.emit(defn, pins["cells"], [], joined=pins["joined"], top="cryo_char_block"))

    def test_v1_controller_differs_from_the_attested_rtl_only_as_documented(self):
        """layout/block/controller/README.md names the v1 copy as the block's controller.

        Its source may differ from rtl/cryo_char_ctrl.v only in the CUT_PATHS
        default, the two Decision 0005 ports and inverter, and one comment.
        """
        base = (ROOT / "rtl/cryo_char_ctrl.v").read_text().splitlines()
        v1 = (CTRL_V1 / "cryo_char_ctrl.v").read_text().splitlines()
        removed, added = [], []
        for line in difflib.unified_diff(base, v1, lineterm="", n=0):
            if line.startswith(("---", "+++", "@@")):
                continue
            (removed if line[0] == "-" else added).append(line[1:].strip())
        self.assertEqual(removed[0], "parameter [1023:0] CUT_PATHS = 1024'b0")
        self.assertTrue(removed[1].startswith("input  wire clk, rst_n, meas_en, ro_en,"))
        self.assertTrue(removed[2].startswith("output wire ready, ro_out,"))
        self.assertEqual(removed[3:], ["// Clear with the ring stopped. Release in its own clock domain."])
        self.assertIn("ro_read,", added[1])
        self.assertIn("ro_read_b,", added[2])
        self.assertTrue(any("ro_mode_inv" in line for line in added))
        self.assertEqual(len(added), 3 + 10)

    def test_v1_controller_masks_cut_codes_and_instantiates_ro_mode_inv(self):
        asbuilt = (CTRL_V1 / "cryo_char_ctrl.asbuilt.v").read_text()
        self.assertIn("gf180mcu_fd_sc_mcu7t5v0__inv_1 ro_mode_inv", asbuilt)
        if not (shutil.which("iverilog") and shutil.which("vvp")):
            self.skipTest("iverilog/vvp not installed: the controller bench was not run")
        with tempfile.TemporaryDirectory() as tmp:
            inv_stub = Path(tmp) / "inv_1_stub.v"
            inv_stub.write_text(
                "module gf180mcu_fd_sc_mcu7t5v0__inv_1(input I, output ZN, inout VDD, inout VSS);\n"
                "  assign ZN = ~I;\n"
                "endmodule\n"
            )
            vvp = Path(tmp) / "ctrl_v1.vvp"
            subprocess.run(
                [
                    "iverilog", "-g2012", "-o", str(vvp),
                    str(inv_stub),
                    str(ROOT / "rtl/selector.v"),
                    str(CTRL_V1 / "tb_ctrl_v1.v"),
                    str(CTRL_V1 / "cryo_char_ctrl.v"),
                ],
                check=True,
            )
            out = subprocess.check_output(["vvp", str(vvp)], text=True)
            self.assertIn("SIM PASS: valid_codes=80 blocked_codes=944", out)


class CryoCharBlockV1RecordTests(unittest.TestCase):
    """Committed Spot blockcheck record binding the delivered v1 GDS, DEF and SPICE (#405 AC4)."""

    def test_the_v1_block_check_record_passes_for_the_delivered_v1_block(self):
        bundles = sorted((BLOCK / "records").glob("*/record.json"))
        self.assertTrue(bundles, "no block check record under layout/block/records")
        manifest = json.loads((V1 / "manifest.json").read_text())
        files = manifest["files"]
        accepted_gds_shas = {files["gds"]["sha256"], files["gds"]["gzip_sha256"]}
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
                matches.append(record)
        self.assertTrue(matches, "no passing Spot record for the delivered v1 GDS, DEF and SPICE")
        record = matches[-1]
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
        pins = json.loads((V1 / "pins.json").read_text())
        self.assertEqual(record["pins"]["joined"], pins["joined"])
        self.assertEqual(record["pins"]["boundary"], 28)
        self.assertEqual(record["lvs"]["status"], "match")
        self.assertEqual(record["lvs"]["counts"]["nets"]["layout"], 1654)
        self.assertEqual(record["lvs"]["counts"]["nets"]["reference"], 1654)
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


@unittest.skipUnless(HAS_KLAYOUT, "klayout Python module not installed on this host")
class CryoCharBlockV1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import klayout.db as db

        raw_gds = gzip.decompress((V1 / "cryo_char_block.gds.gz").read_bytes())
        with tempfile.TemporaryDirectory() as tmp:
            stream = Path(tmp) / "cryo_char_block.gds"
            stream.write_bytes(raw_gds)
            cls.layout = db.Layout()
            cls.layout.read(str(stream))
        cls.top = cls.layout.cell("cryo_char_block")

    def test_v1_outline_origin_zero_passivation_and_inset_north_metal5_ring(self):
        import klayout.db as db

        self.assertEqual([c.name for c in self.layout.top_cells()], ["cryo_char_block"])
        self.assertEqual(self.layout.dbu, 0.001)
        box = self.top.bbox()
        self.assertEqual((box.left, box.bottom, box.right, box.top), (0, 0, 3_048_000, 1_000_000))
        abstract = parse_macro(V1 / "cryo_char_block.lef", "cryo_char_block")
        self.assertEqual(abstract["size_nm"], (3_048_000, 1_000_000))
        self.assertEqual(abstract["origin_nm"], (0, 0))

        pad_li = self.layout.find_layer(37, 0)
        if pad_li is not None:
            self.assertTrue(db.Region(self.top.begin_shapes_rec(pad_li)).is_empty())

        m5_reg = db.Region(self.top.begin_shapes_rec(self.layout.layer(81, 0)))
        north_keepout = db.Region(db.Box(0, 976_000, 3_048_000, 1_000_000))
        self.assertTrue((m5_reg & north_keepout).is_empty(), "Found Metal5 at y >= 976 um")

    def test_missing_m5_net_stops_v1_but_v2_routes_the_present_nets(self):
        from layout.block import build_v1, build_v2, routing

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            router_def = work / "router_input.def"
            router_def.write_text(
                "VERSION 5.8 ;\nNETS 4 ;\n"
                " - VDD + USE SIGNAL ;\n - VSS + USE SIGNAL ;\n"
                " - F1_452 + USE SIGNAL ;\n - CLK + USE SIGNAL ;\n"
                "END NETS\nEND DESIGN\n"
            )
            pass1_def = work / "router_pass1_m5.def"
            with mock.patch.object(routing.subprocess, "run", side_effect=InterruptedError) as openroad:
                with self.assertRaises(KeyError) as missing:
                    routing.run_openroad_block_route(work, work, router_def, None, build_v1.ROUTE_PROFILE)
                self.assertEqual(missing.exception.args, ("F1_453",))
                openroad.assert_not_called()
                self.assertFalse(pass1_def.exists())

                with self.assertRaises(InterruptedError):
                    routing.run_openroad_block_route(work, work, router_def, None, build_v2.ROUTE_PROFILE)
                openroad.assert_called_once()
                self.assertEqual(
                    pass1_def.read_text().split("NETS ", 1)[1].split("END NETS", 1)[0].splitlines(),
                    ["3 ;", "   - F1_452 + USE SIGNAL ;", "   - VDD + USE SIGNAL ;", "   - VSS + USE SIGNAL ;"],
                )

    def test_v1_main_reaches_catalogue_construction_before_routing(self):
        """The normal entry point must get past the contract helper to the catalogue (#462)."""
        from layout.block import build_v1

        class CatalogueReached(Exception):
            pass

        def bundle_state():
            return {p: (p.stat().st_mtime_ns, _sha(p)) for p in sorted(V1.rglob("*")) if p.is_file()}

        before = bundle_state()
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(build_v1, "ROOT", Path(tmp)),
            mock.patch.object(build_v1, "build_v1_catalogue", side_effect=CatalogueReached) as catalogue,
            mock.patch.object(build_v1.routing, "run_openroad_block_route") as route,
        ):
            with self.assertRaises(CatalogueReached):
                build_v1.main()
            self.assertEqual(catalogue.call_args.args, (Path(tmp) / "layout/_work/block_v1",))
            route.assert_not_called()
        self.assertEqual(bundle_state(), before)


if __name__ == "__main__":
    unittest.main()
