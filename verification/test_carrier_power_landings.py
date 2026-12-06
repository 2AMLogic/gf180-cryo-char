"""Check how the populated carrier's supply repair reads the pad landings and joins the Via4 pairs."""

import contextlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))
import repair_carrier_power as repair  # noqa: E402

CARRIER = ROOT / "flow/shuttle-stream/device-carrier"

# Recorded finger centres in nanometres; the wires below are in DEF units of 0.5 nm.
SITES = [
    {"pad": "pad2", "finger": 2, "net": "VSS", "ring_layer": "Metal5", "via_centre_nm": [1959235, 397760]},
    {"pad": "pad1067", "finger": 0, "net": "VSS", "ring_layer": "Metal4", "via_centre_nm": [3535120, 736110]},
]
NORTH = ["NEW Metal2 8000 + SHAPE STRIPE ( 3918470 751000 ) ( 3918470 796420 )",
         "NEW Metal2 0 + SHAPE STRIPE ( 3918480 795520 ) Via2_2X2_0_60_10_60_H_H",
         "NEW Metal3 0 + SHAPE STRIPE ( 3918480 795520 ) Via3_2CUT_V",
         "NEW Metal4 0 + SHAPE STRIPE ( 3918480 795520 ) Via4_2CUT_V"]
EAST = ["NEW Metal2 8000 + SHAPE STRIPE ( 7113000 1472220 ) ( 7069340 1472220 )",
        "NEW Metal2 0 + SHAPE STRIPE ( 7070240 1472220 ) Via2_2X2_0_60_10_60_H_H",
        "NEW Metal3 0 + SHAPE STRIPE ( 7070240 1472220 ) Via3_2X2_0_60_10_60_H_H"]
ARRAYS = "".join(f"\n      NEW Metal4 0 + SHAPE STRIPE ( 2721960 {y} ) {repair.ARRAY}"
                 for y in (6623740, 6628700, 6773740, 6778700))


class CarrierLandingTests(unittest.TestCase):
    def test_reads_a_narrow_stack_beside_its_strap_centre_and_a_full_stack(self):
        site, finger = repair.landing(NORTH, SITES)
        self.assertEqual((site["pad"], site["finger"]), ("pad2", 2))
        self.assertEqual(finger, {"pad_m2": [3918470, 751000], "ring": [3918480, 795520],
                                  "ring_layer": "Metal5", "cuts": [[2, 4], [3, 2], [4, 2]]})
        site, finger = repair.landing(EAST, SITES)
        self.assertEqual((site["pad"], finger["ring"], finger["cuts"]),
                         ("pad1067", [7070240, 1472220], [[2, 4], [3, 4]]))

    def test_refuses_a_strap_which_stops_at_the_via_centre(self):
        # The form the strap had before the placement fitted it: V2.3b on the far cuts.
        for lines, end, short in ((NORTH, "796420", "795520"), (EAST, "( 7069340", "( 7070240")):
            with self.assertRaisesRegex(ValueError, "does not cover its landing"):
                repair.landing([lines[0].replace(end, short), *lines[1:]], SITES)

    def test_refuses_a_stack_whose_via2_pad_leaves_the_strap(self):
        moved = [NORTH[0], *(line.replace("3918480", "3921570") for line in NORTH[1:])]
        self.assertEqual(repair.landing(moved, SITES)[1]["ring"], [3921570, 795520])
        moved = [NORTH[0], *(line.replace("3918480", "3921580") for line in NORTH[1:])]
        with self.assertRaisesRegex(ValueError, "does not cover its landing"):
            repair.landing(moved, SITES)

    def test_refuses_an_unrecorded_finger_and_a_mixed_stack(self):
        with self.assertRaisesRegex(ValueError, "is on 0 recorded pad fingers"):
            repair.landing(NORTH, SITES[1:])
        with self.assertRaisesRegex(ValueError, "Invalid via stack"):
            repair.landing([*NORTH[:3], NORTH[3].replace("Via4_2CUT_V", "Via4_2X2_10_60_10_60_H_H")], SITES)
        with self.assertRaisesRegex(ValueError, "Unexpected Via2 stack"):
            repair.landing([NORTH[0], NORTH[1].replace("Via2_2X2_0_60_10_60_H_H", "Via2_2CUT_V"), *NORTH[2:]], SITES)

    def test_joins_each_pair_once_across_its_gap(self):
        self.assertEqual(repair.bridges(ARRAYS), [
            "+ RECT Metal4 ( 2719440 6625960 ) ( 2724480 6626480 )",
            "+ RECT Metal4 ( 2719440 6775960 ) ( 2724480 6776480 )"])
        with self.assertRaisesRegex(ValueError, "Missing grounded Via4 array at 1360.98 µm, 3389.35 µm"):
            repair.bridges(ARRAYS.replace("6778700", "6778800"))
        joined = ARRAYS + "\n      " + repair.bridges(ARRAYS)[0]
        with self.assertRaisesRegex(ValueError, "already joined"):
            repair.bridges(joined)

    def test_refuses_a_parent_other_than_the_committed_passive_stream(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "parent.def").write_text("DESIGN chip_top ;\n")
            (root / "parent.gds").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "Stale parent DEF: not the committed parent stage"):
                repair.build(root / "parent.def", root / "parent.gds", root, root / "tech.lyt", root / "out")
            self.assertFalse((root / "out").exists())
            record = root / "record.json"
            digest = repair.digest(root / "parent.def")
            record.write_text(json.dumps({"def_sha256": digest, "gds_sha256": "0" * 64}))
            with self.assertRaisesRegex(ValueError, "Stale parent GDS: not the committed parent stage"):
                repair.build(root / "parent.def", root / "parent.gds", root, root / "tech.lyt", root / "out",
                             record=record)

    def test_record_names_the_committed_parent(self):
        parent = json.loads(repair.PARENT.read_text())
        record = json.loads((CARRIER / "package-power.json").read_text())
        self.assertEqual((record["parent_def_sha256"], record["parent_gds_sha256"]),
                         (parent["def_sha256"], parent["gds_sha256"]))
        self.assertEqual(record["native_drc"]["repaired"], {"categories": 52, "markers": {}})
        self.assertEqual(record["native_drc"]["parent"]["markers"], {"M4.2a": 2})
        self.assertEqual({k: v for k, v in record["added_mask_area_nm2"].items() if v},
                         {"Metal4": 2 * 2520 * 240})
        fingers = record["fingers"]
        self.assertEqual((fingers["count"], fingers["ring_contacts"], fingers["straps_covering_via2"],
                          fingers["cut_count"], fingers["failed"]), (108, 108, 108, 904, []))

    def test_probe_record_is_the_parents_on_the_repaired_mask(self):
        record = json.loads((CARRIER / "package-power.json").read_text())
        parent = json.loads((CARRIER.parent / "passive-routing/interfaces.json").read_text())
        probe = record["physical_interfaces"]
        self.assertEqual(probe["gds_sha256"], record["gds_sha256"])
        self.assertNotEqual(probe["gds_sha256"], parent["gds_sha256"])
        self.assertEqual({**probe, "gds_sha256": None}, {**parent, "gds_sha256": None})
        self.assertEqual(probe["signal_nets_physically_connected"],
                         json.loads(repair.PARENT.read_text())["total_fixed_nets"])

    def test_probe_refuses_the_nine_faults_of_the_parent_stage_on_this_mask(self):
        record = json.loads((CARRIER / "package-power.json").read_text())
        faults = json.loads((CARRIER / "package-power-fault-controls.json").read_text())
        parent = json.loads((CARRIER.parent / "passive-routing/fault-controls.json").read_text())
        self.assertEqual(faults["source_gds_sha256"], record["gds_sha256"])
        self.assertEqual(len(faults["faults"]), 9)
        self.assertEqual({name: fault["probe_refusal"] for name, fault in faults["faults"].items()},
                         {name: fault["probe_refusal"] for name, fault in parent["faults"].items()})
        digests = {fault["gds_sha256"] for fault in faults["faults"].values()}
        self.assertEqual(len(digests), 9)
        self.assertFalse(digests & {fault["gds_sha256"] for fault in parent["faults"].values()})

    def test_superseded_record_is_kept_whole(self):
        kept = json.loads((CARRIER / "package-power-superseded.json").read_text())
        record = json.loads((CARRIER / "package-power.json").read_text())
        self.assertEqual(kept["superseded"]["native_drc"]["parent"]["markers"],
                         {"M4.2a": 8, "V2.3b": 216, "V4.2b": 8})
        self.assertEqual(kept["superseded"]["gds_sha256"],
                         "bc8e4265265862e31b29af0dce12167b37d1a8858ed75d142de1462da807761d")
        self.assertEqual({key: record[key] for key in ("parent_def_sha256", "parent_gds_sha256",
                                                        "def_sha256", "gds_sha256")},
                         {key: kept["current"][key] for key in kept["current"] if key.endswith("sha256")})
        self.assertEqual(kept["superseded"]["fingers"]["narrow_landings"], record["fingers"]["narrow_landings"])


class CarrierStreamTests(unittest.TestCase):
    def test_writes_the_candidate_stream_with_the_repaired_mask(self):
        names = ("Metal2", "Metal4")

        def masks(path, tech, *, lefs):
            regions = {name: db.Region(db.Box(0, 0, 4000, 2000)) for name in names}
            if path.name == "candidate.def":
                regions["Metal4"] += db.Region(db.Box(6000, 0, 8000, 2000))
            return regions

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parent = db.Layout()
            parent.dbu = 0.001
            top = parent.create_cell("chip_top")
            top.insert(db.CellInstArray(parent.create_cell("pad").cell_index(), db.Trans()))
            for name in names:
                top.shapes(parent.layer(repair.STACK[name], 0)).insert(db.Box(0, 0, 2000, 1000))
            parent.write(str(root / "parent.gds"))
            (root / "parent.def").write_text("DESIGN chip_top ;\nCOMPONENTS 0 ;\nEND COMPONENTS\n")
            (root / "out").mkdir()
            pads = {"pad2": {"net": "VSS", "fingers": []}}
            with contextlib.ExitStack() as stack:
                stack.enter_context(mock.patch.object(repair, "repaired", return_value=("DESIGN chip_top ;\n", pads)))
                stack.enter_context(mock.patch.object(repair.carrier_repair, "route_masks", side_effect=masks))
                hashes = repair.stream_repair(root / "parent.def", root / "parent.gds", root, root / "tech.lyt",
                                              root / "out")
            saved = repair.stream(root / "out/candidate.gds")
            self.assertEqual(sorted(cell.name for cell in saved.each_cell()), ["chip_top", "pad"])
            for name, boxes in (("Metal2", [(0, 0, 2000, 1000)]),
                                ("Metal4", [(0, 0, 2000, 1000), (3000, 0, 4000, 1000)])):
                drawn = db.Region(saved.top_cell().shapes(saved.layer(repair.STACK[name], 0)))
                self.assertTrue((drawn ^ db.Region([db.Box(*box) for box in boxes])).is_empty(), name)
            self.assertEqual(json.loads((root / "out/pads.json").read_text()), pads)
            self.assertEqual(hashes["gds_sha256"], repair.digest(root / "out/candidate.gds"))
            self.assertEqual(hashes["added_mask_area_nm2"], {"Metal2": 0, "Metal4": 1_000_000})

if __name__ == "__main__":
    unittest.main()
