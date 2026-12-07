"""Check the Metal4 jumpers on the isolated-FET gate nets and that their record describes the repaired stream."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))
import carrier_record  # noqa: E402
import isofet_antenna as repair  # noqa: E402
from assemble import STACK, digest  # noqa: E402
from verification.carrier_record_fixture import (  # noqa: E402
    ANTENNA_RULES, METAL_RULES, StageRecordTests, report, stand_ins, write_results)
from prepare_carrier import section  # noqa: E402

CARRIER = ROOT / "flow/shuttle-stream/device-carrier"
RECORD = CARRIER / "isofet-antenna.json"
PARENT = json.loads((CARRIER / "isofet-routes-carrier.json").read_text())
RULE = "ANT.16_i_ANT.4"
X1, Y, X2 = repair.JUMPERS["F2_401"]
# A stand-in for one of the stage's nets: the pinned Metal2 riser, the long
# Metal3 run the jumper cuts, and the riser the run ends on.
WIRE = f"NEW Metal3 ( 1144640 {Y} ) ( 2814560 * )"
ENTRY = (
    f"F2_401 ( sw_bank_25 F2_401 ) ( dut_isofet_bank F2_401 ) + USE SIGNAL\n"
    f"      + FIXED Metal2 ( 1144640 {Y} ) ( * 6659520 )\n"
    f"      {WIRE}\n"
    f"      NEW Metal2 ( 2814560 {Y} ) ( * 6648320 )\n"
    f"      NEW Metal2 ( 2814560 6648320 ) Via2_VH"
)
JUMPED = [
    f"+ FIXED Metal2 ( 1144640 {Y} ) ( * 6659520 )",
    f"NEW Metal3 ( 1144640 {Y} ) ( {X1} * )",
    f"NEW Metal3 ( {X1} {Y} ) Via3_HV",
    f"NEW Metal4 ( {X1} {Y} ) RECT ( -280 -380 2280 380 )",
    f"NEW Metal3 ( {X2} {Y} ) Via3_HV",
    f"NEW Metal3 ( {X2} {Y} ) ( 2814560 * )",
    f"NEW Metal2 ( 2814560 {Y} ) ( * 6648320 )",
    "NEW Metal2 ( 2814560 6648320 ) Via2_VH",
]


def carrier(root, jumper):
    """A one-cell stand-in for the carrier: every cut wire, before or with its jumper.

    Returns the stream and its route masks in DEF units of 0.5 nm."""
    import klayout.db as db
    drawn = {layer: db.Region() for layer in (*repair.CHANGE, "Metal1", "Via2")}
    for x1, y, x2 in repair.JUMPERS.values():
        if jumper:
            drawn["Metal3"] += db.Box(x1 - 8000, y - 280, x1 + 380, y + 280)
            drawn["Metal3"] += db.Box(x2 - 380, y - 280, x2 + 8000, y + 280)
            drawn["Via3"] += db.Box(x1 - 260, y - 260, x1 + 260, y + 260)
            drawn["Via3"] += db.Box(x2 - 260, y - 260, x2 + 260, y + 260)
            drawn["Metal4"] += db.Box(x1 - 280, y - 380, x2 + 280, y + 380)
        else:
            drawn["Metal3"] += db.Box(x1 - 8000, y - 280, x2 + 8000, y + 280)
    layout = db.Layout()
    layout.dbu = 0.001
    cell = layout.create_cell("chip_top")
    for layer, region in drawn.items():
        cell.shapes(layout.layer(STACK[layer], 0)).insert(region.transformed(db.ICplxTrans(0.5)))
    path = root / ("jumper.gds" if jumper else "parent.gds")
    layout.write(str(path))
    return path, drawn


def replay(root):
    """A replay directory whose every result names its two small stand-in streams."""
    out, built = stand_ins(root, {}, {net: list(wire) for net, wire in repair.JUMPERS.items()})
    new, old = built["gds_sha256"], built["parent_gds_sha256"]
    marked = {rule: n for rule, n in PARENT["native_drc"]["antenna"]["routed"]["markers"].items()}
    antenna_rules = [*marked, *[f"ANT.f{n}" for n in range(carrier_record.ANTENNA - len(marked))]]
    files = {
        "build": built,
        "interfaces": {"gds_sha256": new, "signal_nets_physically_connected": 492},
        "antenna-read": {"gds_sha256": new, "markers": {RULE: 2},
                         "locations": [{"rule": RULE, "nets": ["F2_403"]},
                                       {"rule": RULE, "nets": ["F2_404", "F1_401"]}]},
        "ratios": {"gds_sha256": new, "limit": 400, "rules": {RULE: {"gates_in_box": [{"ratio": 1.0}]}}},
        "ratios-parent": {"gds_sha256": old, "limit": 400,
                          "rules": {RULE: {"gates_in_box": [{"ratio": 2.0}]}}},
    }
    write_results(out, files)
    report(out / "parent/antenna.lyrdb", antenna_rules, [rule for rule, n in marked.items() for _ in range(n)])
    report(out / "antenna.lyrdb", antenna_rules, [RULE, RULE])
    report(out / "metal-via.lyrdb", METAL_RULES)
    return out, files


class JumperTests(unittest.TestCase):
    def test_cuts_the_run_and_carries_it_over_on_metal4(self):
        lines = [line.strip() for line in repair.jumper(ENTRY, (X1, Y, X2)).splitlines()]
        self.assertEqual(lines[1:], JUMPED)
        self.assertEqual(lines[0], ENTRY.splitlines()[0].strip())
        # The first wire of a net keeps its FIXED kind.
        fixed = ENTRY.replace(f"      + FIXED Metal2 ( 1144640 {Y} ) ( * 6659520 )\n", "").replace(
            WIRE, WIRE.replace("NEW", "+ FIXED"))
        self.assertEqual(repair.jumper(fixed, (X1, Y, X2)).splitlines()[1].strip(), JUMPED[1].replace("NEW", "+ FIXED"))

    def test_refuses_a_route_without_the_run_or_already_repaired(self):
        wire = (X1, Y, X2)
        with self.assertRaisesRegex(ValueError, "already carries a jumper"):
            repair.jumper(repair.jumper(ENTRY, wire), wire)
        with self.assertRaisesRegex(ValueError, "Missing the horizontal Metal3 wire at y = 3302.88 µm"):
            repair.jumper(ENTRY.replace(WIRE, "NEW Metal3 ( 1144640 6605760 ) ( * 6648320 )"), wire)
        # A run that ends under the second landing.
        with self.assertRaisesRegex(ValueError, "does not span the cut"):
            repair.jumper(ENTRY.replace("( 2814560 * )", "( 2698000 * )"), wire)
        # A via of the same net inside the cut.
        with self.assertRaisesRegex(ValueError, "Another shape of the net lies within the cut"):
            repair.jumper(ENTRY.replace(WIRE, WIRE + f"\n      NEW Metal2 ( 2697000 {Y} ) Via2_VH"), wire)

    def test_edits_only_the_fixed_routes_of_its_nets(self):
        nets = {net: f"{net} ( a b ) + USE SIGNAL\n      + FIXED Metal3 ( {x1 - 8000} {y} ) ( {x2 + 8000} * )"
                for net, (x1, y, x2) in repair.JUMPERS.items()}
        nets["F2_416"] = "F2_416 ( a b ) + USE SIGNAL\n      + FIXED Metal3 ( 10 10 ) ( 20 20 )"
        text = "NETS %d ;\n%sEND NETS\n" % (len(nets), "".join(f"    - {entry} ;\n" for entry in nets.values()))
        repaired = section(repair.repaired(text), "NETS")
        self.assertEqual(repaired["F2_416"], nets["F2_416"])
        for net, (x1, y, x2) in repair.JUMPERS.items():
            self.assertIn(f"NEW Metal4 ( {x1} {y} ) RECT ( -280 -380 2280 380 )", repaired[net])
        with self.assertRaisesRegex(ValueError, "No fixed route on F2_401"):
            repair.repaired(text.replace(nets["F2_401"], nets["F2_401"].replace("+ FIXED", "+ ROUTED")))

    def test_refuses_a_mask_change_other_than_the_jumpers(self):
        import klayout.db as db
        total = {layer: tuple(n * len(repair.JUMPERS) for n in area) for layer, area in repair.CHANGE.items()}
        cuts = db.Region()
        bridges, vias = db.Region(), db.Region()
        for x1, y, x2 in repair.JUMPERS.values():
            cuts += db.Box(x1 // 2 + 190, y // 2 - 140, x2 // 2 - 190, y // 2 + 140)
            bridges += db.Box(x1 // 2 - 140, y // 2 - 190, x2 // 2 + 140, y // 2 + 190)
            vias += db.Box(x1 // 2 - 130, y // 2 - 130, x1 // 2 + 130, y // 2 + 130)
            vias += db.Box(x2 // 2 - 130, y // 2 - 130, x2 // 2 + 130, y // 2 + 130)
        self.assertEqual(repair.changed("Metal3", cuts, db.Region()), total["Metal3"])
        self.assertEqual(repair.changed("Metal4", db.Region(), bridges), total["Metal4"])
        self.assertEqual(repair.changed("Via3", db.Region(), vias), total["Via3"])
        self.assertEqual(repair.changed("Metal2", db.Region(), db.Region()), (0, 0))
        with self.assertRaisesRegex(ValueError, r"Unexpected change of Metal4: \+0 -100 nm²"):
            repair.changed("Metal4", db.Region(db.Box(0, 0, 10, 10)), db.Region())
        with self.assertRaisesRegex(ValueError, "The repair changed Metal3 away from the jumpers"):
            repair.changed("Metal3", cuts.moved(6000, 0), db.Region())


class StreamTests(unittest.TestCase):
    def test_writes_the_jumpers_into_the_stream_and_reads_it_back(self):
        import klayout.db as db
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parent, before = carrier(root, jumper=False)
            _, after = carrier(root, jumper=True)
            added, removed = repair.install(repair.stream(parent), before, after, root / "out.gds")
            for layer in after:
                self.assertEqual((added[layer], removed[layer]),
                                 tuple(n * len(repair.JUMPERS) for n in repair.CHANGE.get(layer, (0, 0))), layer)
            saved = repair.stream(root / "out.gds")
            for layer, mask in after.items():
                shapes = saved.top_cell().shapes(saved.layer(STACK[layer], 0))
                self.assertTrue((db.Region(shapes) ^ mask.transformed(db.ICplxTrans(0.5))).is_empty(), layer)
            # The same inputs give the same bytes: the writer keeps no timestamp.
            repair.install(repair.stream(parent), before, after, root / "again.gds")
            self.assertEqual(digest(root / "out.gds"), digest(root / "again.gds"))

    def test_refuses_a_stream_which_is_not_the_parent_of_the_masks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, before = carrier(root, jumper=False)
            repaired, after = carrier(root, jumper=True)
            with self.assertRaisesRegex(ValueError, "Parent DEF and GDS disagree on Metal3"):
                repair.install(repair.stream(repaired), before, after, root / "out.gds")
            self.assertFalse((root / "out.gds").exists())
            with self.assertRaisesRegex(ValueError, "Repaired DEF changed the foundry layer stack"):
                repair.install(repair.stream(repaired), before, {**after, "Via5": after["Metal1"]},
                               root / "out.gds")


class RecordTests(StageRecordTests, unittest.TestCase):
    repair = repair
    DUMMY = False
    PARENT_CARRIER = "routed"
    REBUILD_VARIABLE = "ISOFET_ANTENNA_PARENT"

    def test_keeps_the_nets_under_each_rule_and_both_surveys(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            found, out = self.record(root)
            self.assertEqual(found["schema"], repair.SCHEMA)
            self.assertEqual(found["jumpers"], {net: list(wire) for net, wire in repair.JUMPERS.items()})
            self.assertEqual(found["native_drc"]["antenna"]["routed"]["markers"], {RULE: 2})
            self.assertEqual(found["native_drc"]["antenna"]["routed"]["nets"], {RULE: ["F1_401", "F2_403", "F2_404"]})
            self.assertEqual(found["native_drc"]["antenna"]["parent"]["markers"],
                             PARENT["native_drc"]["antenna"]["routed"]["markers"])
            self.assertEqual(found["native_drc"]["metal_and_via"]["markers"], {})
            self.assertEqual(found["ratio_survey"]["parent"], {RULE: [{"ratio": 2.0}]})
            self.assertEqual(found["ratio_survey"]["repaired"], {RULE: [{"ratio": 1.0}]})
            self.assertEqual(found["physical_interfaces"]["signal_nets_physically_connected"], 492)

    def test_refuses_a_result_which_describes_another_stream_or_a_dirty_deck(self):
        read = {"gds_sha256": "0" * 64, "markers": {RULE: 2}, "locations": []}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            out, _ = replay(root)
            with self.assertRaisesRegex(ValueError, "The antenna reader describes another stream or report"):
                repair.with_nets({"markers": {RULE: 2}}, read, out / "candidate.gds")
            self.assertEqual(repair.with_nets({"markers": {}}, {"gds_sha256": digest(out / "candidate.gds"),
                                                                "markers": {}, "locations": []},
                                              out / "candidate.gds")["nets"], {})
            with self.assertRaisesRegex(ValueError, "The stage directory does not hold the streams of its build record"):
                self.record(root, lambda out: (out / "candidate.gds").write_bytes(b"another stream"))
            def few(out):
                (out / "interfaces.json").write_text(json.dumps(
                    {"gds_sha256": digest(out / "candidate.gds"), "signal_nets_physically_connected": 491}))
            with self.assertRaisesRegex(ValueError, "The probe connects 491 of the 492 fixed nets"):
                self.record(root, few)
            with self.assertRaisesRegex(ValueError, "The ratio survey describes another stream"):
                self.record(root, ratios={"gds_sha256": "0" * 64, "limit": 400, "rules": {}})
            with self.assertRaisesRegex(ValueError, "The parent's antenna deck no longer reports"):
                self.record(root, lambda out: report(out / "parent/antenna.lyrdb", ANTENNA_RULES, [RULE]))

    def test_refuses_a_marker_on_the_metal_and_via_decks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, r"The native metal and via decks report \{'M4.2a': 1\}"):
                self.record(root, lambda out: report(out / "metal-via.lyrdb", METAL_RULES, ["M4.2a"]))

    def test_the_committed_record_names_the_stream_it_was_read_on(self):
        record = json.loads(RECORD.read_text())
        self.assert_record_bound_to_its_parent(record, {net: list(wire) for net, wire in repair.JUMPERS.items()})
        for layer, area in repair.CHANGE.items():
            self.assertEqual(record["added_mask_area_nm2"][layer], area[0] * len(repair.JUMPERS))
            self.assertEqual(record["removed_mask_area_nm2"][layer], area[1] * len(repair.JUMPERS))
        self.assertEqual(record["native_drc"]["metal_and_via"]["markers"], {})
        self.assertEqual(record["native_drc"]["antenna"]["parent"]["markers"],
                         PARENT["native_drc"]["antenna"]["routed"]["markers"])
        jumped = set(repair.JUMPERS)
        for rule, nets in record["native_drc"]["antenna"]["routed"]["nets"].items():
            self.assertFalse(jumped & set(nets), rule)


if __name__ == "__main__":
    unittest.main()
