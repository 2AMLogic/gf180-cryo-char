"""Check routed simulation evidence offline, including the parts klt 0.9.2 does not bind."""

import hashlib
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from flow import post_layout as post
from layout import klt
from layout.records import sha256_file
from rtl.regenerate import FILES


class PostLayout(unittest.TestCase):
    def test_sdf_from_fixed_route(self):
        timing = post.read(post.MACRO / "timing.json")
        clocks = {c["port"]: c["period_ns"] for c in timing["constraints"]["clocks"]}
        self.assertLessEqual(clocks.pop("clk"), 100)
        self.assertEqual(set(clocks), {f"ro_clk[{i}]" for i in range(8)})
        self.assertLessEqual(max(clocks.values()), 12)
        for key in ("def", "spef"):
            timing[key] = "../" + timing[key]
        timing["pdk"]["corners"] = list(post.CORNERS)
        self.assertEqual(post.read(post.OUT / "sta.json"), dict(timing, sdf=True))

        report = post.read(post.OUT / "sta.report.json")
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["geometry_source"], "routed")
        self.assertEqual(report["hdl_toplevel"], post.TOP)
        self.assertEqual(report["clock_mode"], "propagated")
        for key in ("clocks", "clock_groups"):
            self.assertEqual(report["clock_targets"][key], timing["constraints"][key])
        self.assertEqual(report["provenance"]["klt_version"], post.KLT_VERSION)
        self.assertEqual(
            report["provenance"]["input"]["content_hash"],
            "sha256:" + sha256_file(post.OUT / timing["def"]),
        )
        self.assertEqual(
            report["spef_content_hash"],
            "sha256:" + sha256_file(post.OUT / timing["spef"]),
        )
        self.assertEqual([c["corner"] for c in report["corners"]], list(post.CORNERS))
        for corner in report["corners"]:
            self.assertTrue(corner["spef_annotation"]["annotation_complete"])
            self.assertEqual(
                corner["sdf"]["content_hash"],
                "sha256:" + sha256_file(post.sdf_file(corner["corner"])),
            )

    def check_evidence(self, bench, corner):
        name = f"{bench}.{corner}"
        request = post.read(post.OUT / f"{name}.json")
        path = post.OUT / f"{name}.report.json"
        report = post.read(path)
        post.check_run(report, bench, corner)
        canonical = json.dumps(request, sort_keys=True, separators=(",", ":"))
        self.assertEqual(
            report["provenance"]["request_sha256"],
            hashlib.sha256(canonical.encode()).hexdigest(),
        )
        env = report["environment"]
        self.assertEqual(
            {s["sha256"] for s in env["sources"] if s["scope"] == "external"},
            {v for k, v in FILES.items() if k.startswith("verilog/")},
        )
        defines = request["options"].get("defines", {})
        if bench == "selector":
            self.assertEqual(env["env"]["SELECTOR_CUTS"], "")
            self.assertEqual(report["tests"][0]["sim_time_ns"], 311800)
        else:
            self.assertEqual(defines["ROUTED"], "1")
            self.assertNotIn("CHECK_RING_CUTS", defines)
        if corner != "zero":
            self.assertNotIn("FUNCTIONAL", defines)
            self.assertEqual(
                request["options"]["sdf"],
                {"file": post.sdf_file(corner).name, "corner": post.CORNERS[corner]},
            )
            self.assertTrue(env["sdf"]["partial"])
            self.assertEqual(
                {k: v["count"] for k, v in env["sdf"]["dropped"].items()},
                {
                    "iopath_cond_expression": 1012,
                    "iopath_ifnone_edge_modpath": 300,
                    "timingcheck": 160,
                    "zero_delay_bus_port_source_interconnect": 33,
                    "zero_delay_internal_bus_net_interconnect": 687,
                },
            )
        return {
            "file": str(path.relative_to(post.ROOT)),
            "content_hash": report["provenance"]["input"]["content_hash"],
        }

    def test_both_benches_and_item_7(self):
        evidence = []
        for bench in ("selector", "ring"):
            self.check_evidence(bench, "zero")
            for corner in post.CORNERS:
                with self.subTest(bench=bench, corner=corner):
                    evidence.append(self.check_evidence(bench, corner))
        manifest = post.read(post.ROOT / "signoff/block-manifest.json")
        self.assertCountEqual(manifest["evidence"]["7.digital"], evidence)

    def test_omissions(self):
        omissions = post.read(post.OUT / "omissions.json")
        paths = Counter(omissions["dropped_iopath_counts"])
        wires = Counter(omissions["dropped_interconnect"])
        self.assertEqual(len(omissions["instances_without_iopath"]), 114 + 75)
        self.assertEqual(paths.total(), 1012 + 300)
        self.assertEqual(wires.total(), 33 + 687)
        self.assertEqual(len(omissions["unsupported_timingcheck"]), 160)
        for corner in post.CORNERS:
            with self.subTest(corner=corner):
                raw = post.sdf_file(corner).read_text()
                exported = post.arc_list(raw, "IOPATH")
                self.assertFalse(paths - exported)
                self.assertFalse(wires - post.arc_list(raw, "INTERCONNECT"))
                retained = exported - paths
                self.assertEqual(retained.total(), 1097)
                self.assertEqual(
                    omissions["instances_without_iopath"],
                    post.instances_without_iopath(retained),
                )
                self.assertCountEqual(
                    omissions["unsupported_timingcheck"],
                    [i for i, block in post.instances(raw) if "(TIMINGCHECK" in block],
                )

    def test_fault_controls(self):
        faults = post.read(post.OUT / "faults.json")
        source = post.NETLIST.read_text()
        for bench in ("selector", "ring"):
            fault = faults[bench]
            self.assertEqual(fault["status"], "fail")
            self.assertIs(fault["annotated"], True)
            self.assertEqual(fault["corner"], "ss_125C_3v00")
            self.assertEqual(source.count(fault["replace"]), 1)
            mutant = source.replace(fault["replace"], fault["with"])
            self.assertNotEqual(source, mutant)
            self.assertEqual(
                hashlib.sha256(mutant.encode()).hexdigest(), fault["netlist_sha256"]
            )
            self.assertEqual(
                sha256_file(post.sdf_file("ss_125C_3v00")), fault["sdf_sha256"]
            )

    def test_stale_netlist(self):
        report = post.read(post.OUT / "ring.ff_n40C_3v60.report.json")
        for source in report["environment"]["sources"]:
            if source["path"] == str(post.NETLIST.relative_to(post.ROOT)):
                source["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "netlist"):
            post.check_run(report, "ring", "ff_n40C_3v60")

    def test_missing_changed_and_unapplied_sdf(self):
        corner = "ss_125C_3v00"
        report = post.read(post.OUT / f"selector.{corner}.report.json")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / post.sdf_file(corner).name
            with self.assertRaises(FileNotFoundError):
                post.check_annotation(report, corner, path)
            path.write_text("(DELAYFILE)\n")
            with self.assertRaisesRegex(ValueError, "SDF"):
                post.check_annotation(report, corner, path)
        report["environment"]["sdf"]["annotated"] = False
        with self.assertRaisesRegex(ValueError, "SDF"):
            post.check_run(report, "selector", corner)

    def test_zero_delay_is_not_post_layout(self):
        manifest = post.read(post.ROOT / "signoff/block-manifest.json")
        path = post.OUT / "ring.zero.report.json"
        manifest["evidence"] = {
            "7.digital": {
                "file": str(path.relative_to(post.ROOT)),
                "content_hash": post.read(path)["provenance"]["input"]["content_hash"],
            }
        }
        result = klt.run(
            ["signoff", "--manifest", "-"], request=manifest, cwd=post.ROOT, codes=(3,)
        )
        item = next(
            i for i in result["items"] if i["id"] == 7 and i["partition"] == "digital"
        )
        self.assertEqual((item["status"], item["reason"]), ("unmet", "not_post_layout"))
