"""Check how the installed carrier opens the isolated-FET bank."""

import gzip
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))
import decoder_first  # noqa: E402
import isofet_exits as exits  # noqa: E402
from assemble import digest  # noqa: E402
from layout.carrier import cells_match  # noqa: E402
from place_specimens import blockages  # noqa: E402
from specimen_banks import drop_dummy, write_views  # noqa: E402

FLOW = ROOT / "flow/shuttle-stream"
DEVICE = FLOW / "device-carrier"
RECORD = DEVICE / "isofet-exits-carrier.json"
MANIFEST = DEVICE / "isofet-exits.artifacts.json"
TRIAL = json.loads((DEVICE / "isofet-exits-order.json").read_text())["layers"][
    "metal2_and_metal3"
]

def report(names, items=()):
    """A native report with the given categories and one item per (rule, value)."""
    categories = "".join(f"<category><name>{n}</name></category>" for n in names)
    found = "".join(
        f"<item><category>'{rule}'</category><values><value>{value}</value></values></item>"
        for rule, value in items
    )
    return f"<report-database><categories>{categories}</categories><items>{found}</items></report-database>"


class OpenedBank(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.TemporaryDirectory()
        here = Path(cls.scratch.name)
        cls.committed_path = here / "views.gds"
        cls.committed = write_views(cls.committed_path, here / "lef")[exits.BANK]
        cls.exit_path = here / "exits.gds"
        cls.opened = write_views(
            cls.exit_path, here / "exit-lef", exits=True, layers=exits.LAYERS
        )[exits.BANK]
        cls.layout = db.Layout()
        cls.layout.read(str(cls.committed_path))

    @classmethod
    def tearDownClass(cls):
        cls.scratch.cleanup()

    def test_dropping_the_committed_view_s_dummy_is_the_exit_view(self):
        source = self.layout.cell(exits.SOURCE)
        view = db.Layout()
        view.read(str(self.exit_path))
        self.assertFalse(cells_match(source, view.cell(exits.SOURCE)))
        dropped = drop_dummy(source, exits.LAYERS)
        cut = self.committed["dummy_removed_at_pins_nm2"]
        self.assertEqual(
            dropped,
            {m: v - cut.get(m, 0) for m, v in self.opened["dummy_dropped_for_exits_nm2"].items()},
        )
        view = db.Layout()
        view.read(str(self.exit_path))
        self.assertTrue(cells_match(source, view.cell(exits.SOURCE)))
        for n in exits.LAYERS:
            self.assertTrue(db.Region(source.shapes(self.layout.layer(n, 4))).is_empty())

    def test_the_placement_loses_seven_keepouts_and_nothing_else(self):
        text = gzip.decompress((DEVICE / "input.def.gz").read_bytes()).decode()
        origin = json.loads((DEVICE / "placement.json").read_text())["placements_nm"][
            exits.BANK
        ][:2]
        opened, removed = exits.opened_definition(text, self.committed, self.opened, origin)
        self.assertEqual(removed, {"Metal2": 3, "Metal3": 4})
        self.assertEqual((blockages(text)[0], blockages(opened)[0]), (6262, 6255))
        self.assertEqual(exits.BLOCKAGES.sub("", opened), exits.BLOCKAGES.sub("", text))
        with self.assertRaisesRegex(ValueError, "exactly once"):
            exits.opened_definition(opened, self.committed, self.opened, origin)

    def test_readback_names_where_two_streams_differ(self):
        def design(fill=None, at=(10, 0)):
            layout = db.Layout()
            layout.dbu = 0.001
            top, bank, dummy = (layout.create_cell(n) for n in ("chip_top", exits.BANK, "fill"))
            bank.insert(db.CellInstArray(dummy.cell_index(), db.Trans()))
            top.insert(db.CellInstArray(bank.cell_index(), db.Trans(*at)))
            dummy.shapes(layout.layer(36, 4)).insert(db.Box(0, 0, 50, 50))
            if fill:
                dummy.shapes(layout.layer(42, 4)).insert(fill)
            else:
                dummy.shapes(layout.layer(42, 4))
            top.shapes(layout.layer(36, 0)).insert(db.Box(0, 0, 100, 100))
            top.shapes(layout.layer(36, 10)).insert(db.Text("F1_401", 5, 5))
            return layout

        parent, same = design(None), design(None)
        self.assertEqual(exits.changes(parent, same), [])
        opened = design(db.Box(0, 0, 50, 50))
        self.assertEqual(exits.changes(parent, opened), [("fill", "42/4")])
        drawn = design(None)
        drawn.top_cell().shapes(drawn.layer(36, 0)).insert(db.Box(200, 200, 220, 220))
        self.assertEqual(exits.changes(parent, drawn), [("chip_top", "36/0")])
        with self.assertRaisesRegex(ValueError, "changed an instance of chip_top"):
            exits.changes(parent, design(None, at=(11, 0)))
        labelled = design(None)
        labelled.top_cell().shapes(labelled.layer(36, 10)).clear()
        labelled.top_cell().shapes(labelled.layer(36, 10)).insert(db.Text("F1_402", 5, 5))
        with self.assertRaisesRegex(ValueError, "changed a label of chip_top on 36/10"):
            exits.changes(parent, labelled)
        extra = design(None)
        extra.create_cell("another")
        with self.assertRaisesRegex(ValueError, "does not hold the parent's cells"):
            exits.changes(parent, extra)
        layered = design(None)
        layered.layer(64, 0)
        with self.assertRaisesRegex(ValueError, "does not hold the parent's layer table"):
            exits.changes(parent, layered)

    def test_refuses_a_parent_other_than_the_committed_antenna_repair_stream(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "parent.def").write_text("DESIGN chip_top ;\n")
            (root / "parent.gds").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "Stale parent DEF: not the committed parent stage"):
                exits.open_carrier(root / "parent.def", root / "parent.gds", root, root / "out")
            self.assertFalse((root / "out").exists())
            record = root / "record.json"
            record.write_text(json.dumps({"def_sha256": digest(root / "parent.def"), "gds_sha256": "0" * 64}))
            with self.assertRaisesRegex(ValueError, "Stale parent GDS: not the committed parent stage"):
                exits.open_carrier(root / "parent.def", root / "parent.gds", root, root / "out",
                                   record=record)
            self.assertFalse((root / "out").exists())

    def test_record_refuses_another_stream_and_a_marker_on_the_decks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gds, definition = root / "exits.gds", root / "exits.def"
            gds.write_bytes(b"gds")
            definition.write_text("DEF")
            lefs = root / "lefs"
            lefs.mkdir()
            abstract = lefs / (exits.BANK + ".lef")
            abstract.write_text("MACRO dut_isofet_bank ;\n")
            built = {"gds_sha256": digest(gds), "def_sha256": digest(definition),
                     "exit_lef_sha256": digest(abstract)}
            (root / exits.BUILD).write_text(json.dumps(built))
            names = [f"rule{n}" for n in range(exits.CATEGORIES)]
            rule = names[-1]
            clean, marked = root / "clean.lyrdb", root / "marked.lyrdb"
            clean.write_text(report(names))
            marked.write_text(report(names, [(rule, "polygon: (0,0;1,1)")]))
            probe = root / "interfaces.json"
            args = dict(out=root, interfaces=probe, lefs=lefs, tech=root, klayout="KLayout 0",
                        pdk="gf180mcuD at 0")
            probe.write_text(json.dumps({"gds_sha256": "0" * 64}))
            with self.assertRaisesRegex(ValueError, "The probe describes another stream"):
                exits.record(**args, decks=clean)
            probe.write_text(json.dumps({"gds_sha256": built["gds_sha256"]}))
            with self.assertRaisesRegex(ValueError, f"report {{'{rule}': 1}}"):
                exits.record(**args, decks=marked)
            abstract.write_text("MACRO another_bank ;\n")
            with self.assertRaisesRegex(ValueError, "did not read the bank's abstract this record names"):
                exits.record(**args, decks=clean, trial=root / "trial")
            with self.assertRaisesRegex(ValueError, "does not hold the streams of its build record"):
                gds.write_bytes(b"another")
                exits.record(**args, decks=clean)


class CommittedRecord(unittest.TestCase):
    def test_the_abstracts_the_routing_stage_reads_are_the_recorded_ones(self):
        with tempfile.TemporaryDirectory() as directory:
            lef = exits.abstracts(Path(directory))
            self.assertEqual(lef, TRIAL["lef_sha256"][exits.BANK + ".lef"])
            names = sorted(p.name for p in Path(directory).glob("*.lef"))
            self.assertEqual(len(names), 11)
            self.assertIn(exits.BANK + ".lef", names)
        self.assertEqual(set(exits.DECKS), set(json.loads(RECORD.read_text())["native_drc"]["decks"]))

    def test_the_record_binds_the_opened_carrier_to_its_parent_and_the_trial(self):
        record = json.loads(RECORD.read_text())
        parent = json.loads((exits.PARENT).read_text())
        self.assertEqual((record["parent_def_sha256"], record["parent_gds_sha256"]),
                         (parent["def_sha256"], parent["gds_sha256"]))
        self.assertEqual((record["exits"], record["schema"]), ([36, 42], exits.SCHEMA))
        self.assertEqual((record["fixed_nets"], record["signal_nets"]), (428, 1638))
        self.assertEqual(record["blockages"], {"before": 6262, "after": 6255})
        self.assertEqual(record["keepouts_removed"], TRIAL["keepouts_removed"])
        self.assertEqual(
            {m: v + record["dummy_cut_at_pins_in_parent_nm2"].get(m, 0)
             for m, v in record["dummy_dropped_nm2"].items()},
            TRIAL["dummy_dropped_for_exits_nm2"],
        )
        self.assertEqual(
            (record["exit_view_sha256"], record["exit_lef_sha256"]),
            (TRIAL["specimen_views_sha256"], TRIAL["lef_sha256"][exits.BANK + ".lef"]),
        )
        self.assertEqual(record["blockages"]["after"], TRIAL["blockages"])
        self.assertEqual(record["bank_origin_nm"], [1370000, 3310000])

    def test_open_on_the_recorded_parent(self):
        parent, lefs = os.environ.get("ISOFET_EXITS_PARENT"), os.environ.get("CARRIER_LEFS")
        if not parent or not lefs:
            self.skipTest("set ISOFET_EXITS_PARENT and CARRIER_LEFS to the antenna-repair stream")
        record = json.loads(RECORD.read_text())
        with tempfile.TemporaryDirectory() as directory:
            built = exits.open_carrier(
                Path(parent) / "candidate.def", Path(parent) / "candidate.gds", Path(lefs), Path(directory)
            )
        self.assertEqual(
            built, {k: v for k, v in record.items() if k not in ("native_drc", "physical_interfaces", "isolated_fets_trial")}
        )

    def test_the_trial_driver_closed_the_isolated_fets_on_the_opened_carrier(self):
        record = json.loads(RECORD.read_text())
        trial = record["isolated_fets_trial"]
        self.assertEqual(
            (trial["nets"], len(trial["routed"]), trial["left_open"], trial["router_drc_findings"]),
            (64, 64, [], 0),
        )
        self.assertEqual((trial["fixed_nets_before"], trial["through_corridor"]),
                         (record["fixed_nets"], []))
        self.assertEqual((trial["corridor_adjustment"], trial["keepout_um"]),
                         (1.0, json.loads((DEVICE / "isofet-exits-order.json").read_text())["keepout_um"]))
        self.assertEqual(trial["router_image"], decoder_first.IMAGE)
        here = ROOT / "flow/shuttle-stream"
        self.assertEqual(
            (trial["driver_sha256"], trial["route_script_sha256"], trial["order_driver_sha256"],
             trial["order_script_sha256"]),
            (digest(here / "trial_route.py"), digest(DEVICE / "trial-route.tcl"),
             digest(here / "decoder_first.py"), digest(decoder_first.SCRIPT)),
        )

    def test_the_broker_holds_the_opened_carrier_the_record_names(self):
        record = json.loads(RECORD.read_text())
        manifest = json.loads(MANIFEST.read_text())
        self.assertEqual(manifest["schema_version"], 1)
        entries = {entry["name"]: entry for entry in manifest["entries"]}
        self.assertEqual(sorted(entries), ["exits.def", "exits.gds"])
        for name, key in (("exits.gds", "gds_sha256"), ("exits.def", "def_sha256")):
            entry = entries[name]
            self.assertEqual(entry["sha256"], record[key])
            self.assertEqual((entry["kind"], entry["producer"]["tool"], entry["producer"]["version"]),
                             ("evidence", "KLayout", "0.30.14"))
            self.assertTrue(entry["uri"].endswith(entry["sha256"]))
            self.assertEqual(entry["producer"]["loom.repo"], "2AMLogic/gf180-cryo-char")
            self.assertRegex(entry["producer"]["commit"], r"^[0-9a-f]{40}$")

    def test_the_probe_and_the_native_decks_describe_the_opened_stream(self):
        record = json.loads(RECORD.read_text())
        native = record["native_drc"]
        self.assertEqual((native["variant"], native["mode"], native["decks"]), ("D", "deep", exits.DECKS))
        self.assertEqual((native["opened"]["categories"], native["opened"]["markers"]),
                         (exits.CATEGORIES, {}))
        self.assertEqual(native["opened"]["gds_sha256"], record["gds_sha256"])
        probe = record["physical_interfaces"]
        self.assertEqual(probe["gds_sha256"], record["gds_sha256"])
        parent = json.loads((exits.PARENT).read_text())["physical_interfaces"]
        self.assertEqual({k: v for k, v in probe.items() if k != "gds_sha256"},
                         {k: v for k, v in parent.items() if k != "gds_sha256"})


if __name__ == "__main__":
    unittest.main()
