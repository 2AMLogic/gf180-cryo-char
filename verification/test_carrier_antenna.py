"""Check the Metal4 jumper on F1_424 and that its antenna record describes the repaired stream."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))
import repair_carrier_antenna as repair  # noqa: E402

CARRIER = ROOT / "flow/shuttle-stream/device-carrier"
RULE = "ANT.16_i_ANT.4"
ENTRY = """F1_424 ( sw_bank_26 F1_424 ) ( dut_moscap_bank F1_424 ) + USE SIGNAL
      + FIXED Metal3 ( 6412200 6125280 ) ( 6433280 * )
      NEW Metal2 ( 6433280 6125280 ) ( * 6819680 )
      NEW Metal3 ( 5090400 6819680 ) ( 6433280 * )
      NEW Metal2 ( 6433280 6125280 ) Via2_VH
      NEW Metal2 ( 6433280 6819680 ) Via2_VH"""
REPORT = """<report-database><categories>{categories}</categories><items>{items}</items></report-database>"""
ITEM = ("<item><category>'ANT.16_i_ANT.4'</category><values><value>polygon: (0,0;0,1;1,1;1,0)</value>"
        "<value>[#GATE_AREA] float: 1.368</value><value>[#RATIO] float: 609.576315789</value></values></item>")


def report(path, rules, items=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(REPORT.format(
        categories="".join(f"<category><name>{rule}</name></category>" for rule in rules), items=ITEM * items))


def replay(root):
    """A replay directory whose every result names its two small stand-in streams."""
    out = root / "out"
    (out / "router").mkdir(parents=True)
    (out / "candidate.gds").write_bytes(b"repaired")
    (root / "parent.gds").write_bytes(b"parent")
    new, old = repair.digest(out / "candidate.gds"), repair.digest(root / "parent.gds")
    rules = {RULE: {"oxide": "thin", "largest": [{"ratio": 1.0}], "gates_in_box": [{"ratio": 1.0}]}}
    files = {
        "build.json": {"parent_gds_sha256": old, "gds_sha256": new},
        "antenna-parent.json": {"gds_sha256": old, "categories": 1, "markers": {RULE: 2}},
        "antenna.json": {"gds_sha256": new, "categories": 1, "markers": {}},
        "ratios-parent.json": {"gds_sha256": old, "limit": 400, "rules": rules},
        "ratios.json": {"gds_sha256": new, "limit": 400, "rules": rules},
        "interfaces.json": {"gds_sha256": new},
        "fault-controls.json": {"source_gds_sha256": new, "faults": {}},
    }
    for name, content in files.items():
        (out / name).write_text(json.dumps(content))
    report(out / "parent/antenna.lyrdb", [RULE], 2)
    report(out / "antenna.lyrdb", [RULE])
    report(out / "metal-via.lyrdb", ["M4.2a"])
    for name in ("parent", "repaired"):
        (out / f"router/{name}.drc").write_text("")
    (out / "router/landing-two-tracks-higher.drc").write_text(
        "violation type: Short\n\tsrcs: net:A net:B\n\tbbox = (0, 0) - (1, 1) on Layer Metal3\n")
    return out, files


class JumperTests(unittest.TestCase):
    def test_moves_the_last_three_tracks_of_the_riser_to_metal4(self):
        lines = [line.strip() for line in repair.jumper(ENTRY).splitlines()]
        self.assertEqual(lines[2], "NEW Metal2 ( 6433280 6125280 ) ( * 6816320 )")
        self.assertEqual(lines[5:], ["NEW Metal2 ( 6433280 6816320 ) Via2_VH",
                                     "NEW Metal3 ( 6433280 6816320 ) Via3_HV",
                                     "NEW Metal4 ( 6433280 6816320 ) ( * 6819680 )",
                                     "NEW Metal3 ( 6433280 6819680 ) Via3_HV",
                                     "NEW Metal3 ( 6433280 6816320 ) RECT ( 0 -280 660 280 )"])
        self.assertEqual(lines[:2] + lines[3:5], [line.strip() for line in ENTRY.splitlines()][:2]
                         + [line.strip() for line in ENTRY.splitlines()][3:5])
        self.assertNotIn("( 6433280 6819680 ) Via2_VH", repair.jumper(ENTRY))

    def test_refuses_a_route_without_the_riser_or_already_repaired(self):
        with self.assertRaisesRegex(ValueError, "already ends on a Metal4 jumper"):
            repair.jumper(repair.jumper(ENTRY))
        for missing in ("NEW Metal2 ( 6433280 6125280 ) ( * 6819680 )", "NEW Metal2 ( 6433280 6819680 ) Via2_VH"):
            with self.assertRaisesRegex(ValueError, "Missing the Metal2 riser to 3216.64 µm, 3409.84 µm"):
                repair.jumper(ENTRY.replace(missing, "NEW Metal1 ( 0 0 ) ( 1120 * )"))
        # A riser shorter than the jumper would leave nothing of it.
        with self.assertRaisesRegex(ValueError, "Missing the Metal2 riser"):
            repair.jumper(ENTRY.replace("( 6433280 6125280 ) ( * 6819680 )", "( 6433280 6817440 ) ( * 6819680 )"))

    def test_edits_only_the_fixed_route_of_its_net(self):
        other = "F1_425 ( a b ) + USE SIGNAL\n      + FIXED Metal3 ( 0 0 ) ( 1120 * )"
        text = f"NETS 2 ;\n    - {other} ;\n    - {ENTRY} ;\nEND NETS\n"
        nets = repair.section(repair.repaired(text), "NETS")
        self.assertEqual(nets["F1_425"], other)
        self.assertIn("NEW Metal4 ( 6433280 6816320 ) ( * 6819680 )", nets["F1_424"])
        with self.assertRaisesRegex(ValueError, "No fixed route on F1_424"):
            repair.repaired(text.replace("+ FIXED Metal3 ( 6412200", "+ ROUTED Metal3 ( 6412200"))
        with self.assertRaisesRegex(ValueError, "No fixed route on F1_424"):
            repair.repaired(f"NETS 1 ;\n    - {other} ;\nEND NETS\n")

    def test_refuses_a_mask_change_other_than_the_jumper(self):
        import klayout.db as db
        box = repair.window()
        old = db.Region(db.Box(box.left, box.bottom, box.left + 280, box.bottom + 1680))
        self.assertEqual(repair.changed("Metal2", old, db.Region()), (0, 470400))
        self.assertEqual(repair.changed("Metal5", old, old), (0, 0))
        with self.assertRaisesRegex(ValueError, r"Unexpected change of Metal1: \+0 -470400 nm²"):
            repair.changed("Metal1", old, db.Region())
        with self.assertRaisesRegex(ValueError, r"Unexpected change of Metal2: \+470400 -0 nm²"):
            repair.changed("Metal2", db.Region(), old)
        # The right area on the right layer, but 1 nm outside the window around the riser.
        with self.assertRaisesRegex(ValueError, "The repair changed Metal2 away from the riser"):
            repair.changed("Metal2", old.moved(-1, 0), db.Region())

    def test_refuses_a_parent_other_than_the_committed_power_stream(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "parent.def").write_text("DESIGN chip_top ;\n")
            (root / "parent.gds").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "Stale parent DEF: not the committed parent stage"):
                repair.build(root / "parent.def", root / "parent.gds", root, root / "tech.lyt", root / "out")
            self.assertFalse((root / "out").exists())
            record = root / "record.json"
            record.write_text(json.dumps({"def_sha256": repair.digest(root / "parent.def"), "gds_sha256": "0" * 64}))
            with self.assertRaisesRegex(ValueError, "Stale parent GDS: not the committed parent stage"):
                repair.build(root / "parent.def", root / "parent.gds", root, root / "tech.lyt", root / "out",
                             record=record)
            self.assertFalse((root / "out").exists())


def carrier(root, jumper=False):
    """A one-cell stand-in for the carrier: the top of the riser, before or with the jumper.

    Returns the stream and its route masks in DEF units of 0.5 nm."""
    import klayout.db as db
    x, top, low = repair.RISER[0] // 2, repair.RISER[1] // 2, (repair.RISER[1] - repair.DROP) // 2

    def cut(y):
        return db.Box(x - 130, y - 130, x + 130, y + 130)

    drawn = {layer: db.Region() for layer in ("Metal1", "Via1", "Metal2", "Via2", "Metal3", "Via3",
                                             "Metal4", "Via4", "Metal5")}
    drawn["Metal1"].insert(db.Box(0, 0, 5000, 230))
    drawn["Metal3"].insert(db.Box(x - 5000, top - 140, x + 190, top + 140))
    drawn["Metal2"].insert(db.Box(x - 140, low - 5000, x + 140, low))
    if jumper:
        drawn["Via2"].insert(cut(low))
        drawn["Metal3"].insert(db.Box(x - 190, low - 140, x + 330, low + 140))
        drawn["Via3"].insert(cut(low))
        drawn["Via3"].insert(cut(top))
        drawn["Metal4"].insert(db.Box(x - 140, low - 190, x + 140, top + 190))
    else:
        drawn["Metal2"].insert(db.Box(x - 140, low, x + 140, top))
        drawn["Via2"].insert(cut(top))
    layout = db.Layout()
    layout.dbu = 0.001
    cell = layout.create_cell("chip_top")
    for layer, region in drawn.items():
        cell.shapes(layout.layer(repair.STACK[layer], 0)).insert(region)
    path = root / ("jumper.gds" if jumper else "parent.gds")
    layout.write(str(path))
    return path, {layer: region.transformed(db.ICplxTrans(2.0)) for layer, region in drawn.items()}


class StreamTests(unittest.TestCase):
    def test_writes_the_jumper_into_the_stream_and_reads_it_back(self):
        import klayout.db as db
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parent, before = carrier(root)
            _, after = carrier(root, jumper=True)
            added, removed = repair.install(repair.stream(parent), before, after, root / "out.gds")
            self.assertEqual({layer: (added[layer], removed[layer]) for layer in added
                              if added[layer] or removed[layer]}, repair.CHANGE)
            saved = repair.stream(root / "out.gds")
            for layer, mask in after.items():
                shapes = saved.top_cell().shapes(saved.layer(repair.STACK[layer], 0))
                self.assertTrue((db.Region(shapes) ^ mask.transformed(db.ICplxTrans(0.5))).is_empty(), layer)
            # The same inputs give the same bytes: the writer keeps no timestamp.
            repair.install(repair.stream(parent), before, after, root / "again.gds")
            self.assertEqual(repair.digest(root / "out.gds"), repair.digest(root / "again.gds"))

    def test_refuses_a_stream_which_is_not_the_parent_of_the_masks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, before = carrier(root)
            repaired, after = carrier(root, jumper=True)
            with self.assertRaisesRegex(ValueError, "Parent DEF and GDS disagree on Metal2"):
                repair.install(repair.stream(repaired), before, after, root / "out.gds")
            self.assertFalse((root / "out.gds").exists())
            with self.assertRaisesRegex(ValueError, "Repaired DEF changed the foundry layer stack"):
                repair.install(repair.stream(repaired), before, {**after, "Via5": after["Via4"]}, root / "out.gds")

    @unittest.skipUnless(os.environ.get("CARRIER_ANTENNA_PARENT"),
                         "set CARRIER_ANTENNA_PARENT, CARRIER_LEFS and PDK_ROOT to rebuild the recorded stream")
    def test_build_reproduces_the_recorded_stream(self):
        parent = Path(os.environ["CARRIER_ANTENNA_PARENT"])
        tech = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
        record = json.loads((CARRIER / "antenna-repair.json").read_text())
        with tempfile.TemporaryDirectory() as directory:
            built = repair.build(parent / "candidate.def", parent / "candidate.gds",
                                 Path(os.environ["CARRIER_LEFS"]), tech, Path(directory) / "out")
            self.assertEqual(repair.digest(Path(directory) / "out/candidate.gds"), record["gds_sha256"])
        self.assertEqual(built, {key: record[key] for key in built})


class ReportTests(unittest.TestCase):
    def test_counts_markers_and_keeps_what_the_deck_measured(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.gds").write_bytes(b"a")
            report(root / "a.lyrdb", [RULE, "ANT.1"], 2)
            found = repair.native_report(root / "a.lyrdb", root / "a.gds", "ANT.")
            self.assertEqual((found["categories"], found["markers"]), (2, {RULE: 2}))
            self.assertEqual(found["measured"], {RULE: [{"gate_area": 1.368, "ratio": 609.576315789}]})
            report(root / "b.lyrdb", [RULE, "M4.2a"])
            self.assertEqual(repair.native_report(root / "b.lyrdb", root / "a.gds")["markers"], {})
            with self.assertRaisesRegex(ValueError, r"holds rules other than ANT\.\*"):
                repair.native_report(root / "b.lyrdb", root / "a.gds", "ANT.")

    def test_record_refuses_a_result_measured_on_another_stream(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            out, files = replay(root)
            made = repair.record(out, root / "parent.gds", "KLayout", "pdk", "image")
            self.assertEqual(made["native_drc"]["antenna"]["repaired"]["markers"], {})
            self.assertEqual(made["native_drc"]["antenna"]["parent"]["markers"], {RULE: 2})
            self.assertEqual(made["router_check"]["findings"]["landing-two-tracks-higher"],
                             ["Short srcs: net:A net:B bbox = (0, 0) - (1, 1) on Layer Metal3"])
            old = files["build.json"]["parent_gds_sha256"]
            for name, key, message in (
                    ("antenna.json", "gds_sha256", "The antenna reader result describes another stream"),
                    ("antenna-parent.json", "gds_sha256", "The parent antenna reader result describes another stream"),
                    ("ratios.json", "gds_sha256", "The ratio survey result describes another stream"),
                    ("interfaces.json", "gds_sha256", "The probe result describes another stream"),
                    ("fault-controls.json", "source_gds_sha256", "the fault controls describe another stream")):
                wrong = old if files[name][key] != old else "0" * 64
                (out / name).write_text(json.dumps({**files[name], key: wrong}))
                with self.assertRaisesRegex(ValueError, message):
                    repair.record(out, root / "parent.gds", "KLayout", "pdk", "image")
                (out / name).write_text(json.dumps(files[name]))
            # The reader's output for the parent offered as the repaired stream's.
            (out / "antenna.json").write_text(json.dumps({**files["antenna.json"], "markers": {RULE: 2}}))
            with self.assertRaisesRegex(ValueError, "The reader and the deck's report disagree on the repaired stream"):
                repair.record(out, root / "parent.gds", "KLayout", "pdk", "image")
            (out / "antenna.json").write_text(json.dumps(files["antenna.json"]))
            (out / "candidate.gds").write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "does not hold the streams of its build record"):
                repair.record(out, root / "parent.gds", "KLayout", "pdk", "image")


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.record = json.loads((CARRIER / "antenna-repair.json").read_text())
        self.parent = json.loads(repair.PARENT.read_text())

    def test_record_names_the_committed_parent_and_its_own_stream(self):
        record = self.record
        self.assertEqual((record["parent_def_sha256"], record["parent_gds_sha256"]),
                         (self.parent["def_sha256"], self.parent["gds_sha256"]))
        self.assertNotEqual(record["gds_sha256"], record["parent_gds_sha256"])
        self.assertEqual({layer: (record["added_mask_area_nm2"][layer], record["removed_mask_area_nm2"][layer])
                          for layer in record["added_mask_area_nm2"]
                          if record["added_mask_area_nm2"][layer] or record["removed_mask_area_nm2"][layer]},
                         repair.CHANGE)
        self.assertEqual(record["net"], repair.NET)

    def test_antenna_deck_is_clean_on_the_repaired_stream_and_fails_on_the_parent(self):
        found = self.record["native_drc"]["antenna"]
        self.assertEqual(found["repaired"], {
            "gds_sha256": self.record["gds_sha256"], "def_sha256": self.record["def_sha256"],
            "categories": 24, "status": "pass", "markers": {}, "locations": []})
        parent = found["parent"]
        self.assertEqual((parent["gds_sha256"], parent["def_sha256"], parent["categories"], parent["status"]),
                         (self.parent["gds_sha256"], self.parent["def_sha256"], 24, "fail"))
        self.assertEqual(parent["markers"], {RULE: 13})
        self.assertEqual({net for marker in parent["locations"] for net in marker["nets"]}, {repair.NET})
        (deck,) = parent["measured"][RULE]
        self.assertGreater(deck["ratio"], 400)
        self.assertEqual((deck["gate_area"], deck["diodes_area"]), (1.368, 0.0))

    def test_survey_equals_the_deck_on_the_failing_net_and_is_below_the_limit_after(self):
        survey = self.record["ratio_survey"]
        bank = survey["gates_in_moscap_bank"]
        (deck,) = self.record["native_drc"]["antenna"]["parent"]["measured"][RULE]
        # Sixteen built codes: four on thin oxide and twelve on thick.
        for stage in ("parent", "repaired"):
            self.assertEqual((len(bank[stage][RULE]), len(bank[stage]["ANT.16_ii_ANT.4"])), (4, 12))
        failing = [row for rule in bank["parent"].values() for row in rule if row["ratio"] >= 400]
        self.assertEqual(failing, [bank["parent"][RULE][0]])
        (before,) = failing
        self.assertEqual(before["gate_area_um2"], deck["gate_area"])
        self.assertEqual(before["diode_area_um2"], deck["diodes_area"])
        self.assertAlmostEqual(before["metal_perimeter_um"] * 0.54, deck["ant_perimeter"], places=6)
        self.assertEqual(before["ratio"], round(deck["ratio"], 3))
        (after,) = [row for row in bank["repaired"][RULE] if row["gate_area_um2"] == before["gate_area_um2"]]
        self.assertLess(after["ratio"], 20)
        self.assertLess(after["metal_perimeter_um"], 50)
        # The repair leaves every other gate net of the bank as it was, on every metal.
        for rule, rows in bank["repaired"].items():
            self.assertLess(max((row["ratio"] for row in rows), default=0), 30, rule)
            if not rule.startswith("ANT.16_i_"):
                self.assertEqual(rows, bank["parent"][rule], rule)
        self.assertEqual(sorted(bank["repaired"]), sorted(
            f"ANT.16_{kind}_ANT.{metal}" for kind in ("i", "ii") for metal in (3, 4, 5, 6)))
        self.assertEqual(survey["limit"], 400)
        self.assertEqual(len(survey["largest_on_repaired_stream"]), 10)
        for rule, worst in survey["largest_on_repaired_stream"].items():
            self.assertLess(worst["ratio"], 400, rule)

    def test_metal_and_via_decks_are_clean_on_the_repaired_stream(self):
        checked = self.record["native_drc"]["metal_and_via"]
        self.assertEqual(checked["decks"], self.parent["native_drc"]["decks"])
        self.assertEqual(checked["repaired"],
                         {"gds_sha256": self.record["gds_sha256"], "categories": 52, "markers": {}})

    def test_router_checker_accepts_the_jumper_and_refuses_a_landing_on_a_used_track(self):
        findings = self.record["router_check"]["findings"]
        self.assertEqual((findings["parent"], findings["repaired"]), ([], []))
        (short,) = findings["landing-two-tracks-higher"]
        self.assertRegex(short, r"^Short srcs: net:F2_446 net:F1_424 bbox = .* on Layer Metal3$")

    def test_probe_record_is_the_parents_on_the_repaired_mask(self):
        probe, parent = self.record["physical_interfaces"], self.parent["physical_interfaces"]
        self.assertEqual(probe["gds_sha256"], self.record["gds_sha256"])
        self.assertEqual({**probe, "gds_sha256": None}, {**parent, "gds_sha256": None})
        self.assertEqual((probe["signal_nets_physically_connected"], probe["signal_nets"]), (428, 1638))

    def test_probe_refuses_the_nine_faults_of_the_parent_stage_on_this_mask(self):
        faults = json.loads((CARRIER / "antenna-repair-fault-controls.json").read_text())
        parent = json.loads((CARRIER / "package-power-fault-controls.json").read_text())
        self.assertEqual(faults["source_gds_sha256"], self.record["gds_sha256"])
        self.assertEqual(len(faults["faults"]), 9)
        self.assertEqual({name: fault["probe_refusal"] for name, fault in faults["faults"].items()},
                         {name: fault["probe_refusal"] for name, fault in parent["faults"].items()})
        digests = {fault["gds_sha256"] for fault in faults["faults"].values()}
        self.assertEqual(len(digests), 9)
        self.assertFalse(digests & {fault["gds_sha256"] for fault in parent["faults"].values()})


if __name__ == "__main__":
    unittest.main()
