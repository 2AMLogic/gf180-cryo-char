"""Check the shared-master dummy trim of `trim_carrier_dummy.py`, the two `landing` functions it
extends, and the record of the carrier that ships: the head of the committed chain."""

import json
import os
from pathlib import Path
from shutil import copyfile
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))
import trim_carrier_dummy as trim  # noqa: E402
from assemble import digest  # noqa: E402
from layout.gds import write_gds  # noqa: E402
from layout.selection import landing  # noqa: E402

import klayout.db as db  # noqa: E402

CARRIER = ROOT / "flow/shuttle-stream/device-carrier"
RECORD = CARRIER / "trim-carrier-dummy.json"
DELIVERED = json.loads((CARRIER / "mim-exits-carrier.json").read_text())
FILL = "sw_bank_00__density_fill"
GAP = round(landing.DUMMY_SPACE_UM / 0.001)
MET1, MET1_DUMMY, MET2, MET2_DUMMY = (34, 0), (34, 4), (36, 0), (36, 4)
RULES = [f"DM{n}.{rule}" for n in range(1, 6) for rule in ("2b", "3", "8")]
REPORT = "<report-database><categories>{categories}</categories><items>{items}</items></report-database>"
ITEM = "<item><category>{rule}</category><values><value>polygon: (0,0;0,1;1,1;1,0)</value></values></item>"


def report(path, rules=RULES, items=()):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(REPORT.format(
        categories="".join(f"<category><name>{rule}</name></category>" for rule in rules),
        items="".join(ITEM.format(rule=rule) for rule in items)))


def carrier(path, wiring=True):
    """A stand-in carrier: one fill master of sixteen 3 µm tiles at a 5 µm pitch and a Metal2
    dummy slab, placed as a turned two-element array and once mirrored, with a label and a via
    in the top. With `wiring`, drawn Metal1 lies 0.5 µm from tile (0,0) of the array's first
    element and 1 µm from tile (3,3) of its second, and drawn Metal2 0.5 µm from the slab at the
    first: each wire fouls the dummy of two tiles, as a wire between tiles a pitch apart does."""
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("chip_top")
    fill = layout.create_cell(FILL)
    for i in range(4):
        for j in range(4):
            fill.shapes(layout.layer(*MET1_DUMMY)).insert(
                db.Box(i * 5000, j * 5000, i * 5000 + 3000, j * 5000 + 3000))
    fill.shapes(layout.layer(*MET2_DUMMY)).insert(db.Box(0, 0, 18000, 18000))
    top.insert(db.CellInstArray(fill.cell_index(), db.Trans(1, False, 20000, 0),
                                db.Vector(30000, 0), db.Vector(0, 0), 2, 1))
    top.insert(db.CellInstArray(fill.cell_index(), db.Trans(0, True, 0, 60000)))
    top.shapes(layout.layer(*MET2)).insert(db.Box(100000, 0, 101000, 3000))
    top.shapes(layout.layer(35, 0)).insert(db.Box(100200, 1000, 100800, 1600))
    top.shapes(layout.layer(36, 10)).insert(db.Text("F2_403", 100000, 5000))
    if wiring:
        top.shapes(layout.layer(*MET1)).insert(db.Box(15500, 0, 16500, 3000))
        top.shapes(layout.layer(*MET1)).insert(db.Box(36000, 15000, 37000, 18000))
        top.shapes(layout.layer(*MET2)).insert(db.Box(500, 5000, 1500, 8000))
    write_gds(layout, path, cell=top)
    return path


def reopened(path):
    layout = db.Layout()
    layout.read(str(path))
    return layout, layout.top_cell()


def findings(top, dummy, drawn):
    """What the deck's DM.n.3 measures under `top`: edge pairs of dummy and drawn metal
    less than `DUMMY_SPACE_UM` apart on one layer."""
    layout = top.layout()
    return db.Region(top.begin_shapes_rec(layout.layer(*dummy))).separation_check(
        db.Region(top.begin_shapes_rec(layout.layer(*drawn))), GAP).count()


def tiles(top):
    """The 3 µm dummy tiles under `top`, at every placement of the master."""
    return sum(1 for s in db.Region(top.begin_shapes_rec(top.layout().layer(*MET1_DUMMY))).each()
               if s.bbox().width() == 3000 and s.bbox().height() == 3000)


class SharedMasterTrim(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.out = Path(self.work.name)
        self.parent = carrier(self.out / "parent.gds")
        (self.out / "parent.json").write_text(json.dumps({"gds_sha256": digest(self.parent)}))

    def build(self, wiring=True):
        parent = self.parent if wiring is True else carrier(self.out / "clean.gds", wiring=False)
        (self.out / "clean.json").write_text(json.dumps({"gds_sha256": digest(parent)}))
        record = "parent.json" if wiring is True else "clean.json"
        return trim.build(parent, self.out / "out", self.out / record), parent

    def test_finds_every_placement_of_the_shared_master(self):
        layout, top = reopened(self.parent)
        found = landing.placements(layout, [layout.cell(FILL)], top)
        self.assertEqual(sorted(t.to_s() for t in found[layout.cell(FILL).cell_index()]),
                         ["m0 0,60000", "r90 20000,0", "r90 50000,0"])
        self.assertEqual(found.get(top.cell_index()), None)

    def test_clears_the_wiring_at_every_placement_and_keeps_the_rest(self):
        layout, top = reopened(self.parent)
        self.assertGreater(findings(top, MET1_DUMMY, MET1), 0)
        self.assertGreater(findings(top, MET2_DUMMY, MET2), 0)
        before = tiles(top)
        built, _ = self.build()
        self.assertEqual(built["changed_fill_cells"][FILL], {"34/4": 18000000, "36/4": 10500000})
        self.assertEqual(built["dummy_removed_nm2"], {"34/4": 18000000, "36/4": 10500000})
        self.assertEqual(built["trimmed"], True)
        self.assertEqual(built["placements"], {FILL: 3})
        self.assertEqual(built["turned_or_mirrored_placements"], 3)
        saved, st = reopened(self.out / "out" / trim.OUTPUT)
        self.assertEqual(findings(st, MET1_DUMMY, MET1), 0)
        self.assertEqual(findings(st, MET2_DUMMY, MET2), 0)
        self.assertEqual((before, tiles(st)), (48, 36))
        self.assertEqual(trim.changes(layout, saved), [(FILL, "34/4"), (FILL, "36/4")])
        self.assertEqual(next(s for s in st.shapes(saved.layer(36, 10)).each() if s.is_text()).text.string,
                         "F2_403")
        self.assertEqual(db.Region(st.shapes(saved.layer(35, 0))).count(), 1)

    def test_a_cut_for_one_placement_alone_fouls_the_wiring_at_another(self):
        layout, top = reopened(self.parent)
        cell = layout.cell(FILL)
        found = landing.placements(layout, [cell], top)[cell.cell_index()]
        second = [t for t in found if t.to_s() == "r90 50000,0"]
        self.assertEqual(landing.trim_shared(layout, cell, second, top), {"34/4": 9000000})
        self.assertGreater(findings(top, MET1_DUMMY, MET1), 0)
        self.assertGreater(findings(top, MET2_DUMMY, MET2), 0)
        self.assertEqual(landing.trim_shared(layout, cell, found, top),
                         {"34/4": 9000000, "36/4": 10500000})
        self.assertEqual((findings(top, MET1_DUMMY, MET1), findings(top, MET2_DUMMY, MET2)), (0, 0))

    def test_a_clean_parent_keeps_its_own_bytes(self):
        built, parent = self.build(wiring=False)
        self.assertEqual((built["trimmed"], built["changed_fill_cells"], built["dummy_removed_nm2"]),
                         (False, {}, {}))
        self.assertEqual((built["gds_sha256"], built["parent_gds_sha256"]),
                         (digest(parent), digest(parent)))
        self.assertEqual((self.out / "out" / trim.OUTPUT).read_bytes(), parent.read_bytes())

    def test_refuses_a_parent_other_than_the_committed_one(self):
        with self.assertRaisesRegex(ValueError, "Stale parent GDS"):
            trim.build(carrier(self.out / "other.gds", wiring=False), self.out / "out", self.out / "parent.json")
        (self.out / "in").mkdir()
        copyfile(self.parent, self.out / "in" / trim.OUTPUT)
        with self.assertRaisesRegex(ValueError, "separate from the parent"):
            trim.build(self.out / "in" / trim.OUTPUT, self.out / "in", self.out / "parent.json")

    def test_refuses_a_labelled_dummy_or_an_instance_at_another_angle(self):
        layout, top = reopened(self.parent)
        cell = layout.cell(FILL)
        tile = next(s for s in cell.shapes(layout.layer(*MET1_DUMMY)).each()
                    if s.bbox() == db.Box(5000, 5000, 8000, 8000))
        tile.prop_id = layout.properties_id({"name": "fill"})
        found = landing.placements(layout, [cell], top)[cell.cell_index()]
        with self.assertRaisesRegex(ValueError, "labelled or no polygon"):
            landing.trim_shared(layout, cell, found, top)
        top.insert(db.CellInstArray(cell.cell_index(),
                                    db.ICplxTrans(1.0, 45.0, False, 100000.0, 100000.0)))
        with self.assertRaisesRegex(ValueError, "another angle"):
            landing.placements(layout, [cell], top)

    def test_refuses_a_saved_stream_that_differs_beyond_the_recorded_dummy(self):
        built, _ = self.build()
        parent, saved = reopened(self.parent)[0], reopened(self.out / "out" / trim.OUTPUT)[0]
        trim.readback(parent, saved, built["changed_fill_cells"])
        moved = reopened(self.out / "out" / trim.OUTPUT)[0]
        next(moved.top_cell().each_inst()).trans = db.Trans(10, 0)
        with self.assertRaisesRegex(ValueError, "changed an instance"):
            trim.readback(parent, moved, built["changed_fill_cells"])
        drawn = reopened(self.out / "out" / trim.OUTPUT)[0]
        drawn.top_cell().shapes(drawn.layer(*MET1)).insert(db.Box(0, 0, 1000, 1000))
        with self.assertRaisesRegex(ValueError, "differs from its parent beyond"):
            trim.readback(parent, drawn, built["changed_fill_cells"])
        extra = reopened(self.out / "out" / trim.OUTPUT)[0]
        shapes = extra.cell(FILL).shapes(extra.layer(*MET1_DUMMY))
        shapes.erase(next(s for s in shapes.each() if s.bbox() == db.Box(5000, 5000, 8000, 8000)))
        with self.assertRaisesRegex(ValueError, "changed on readback at " + FILL + " 34/4"):
            trim.readback(parent, extra, built["changed_fill_cells"])

    def test_refuses_a_readback_that_moves_resizes_or_rescales_a_placement_or_label(self):
        built, _ = self.build()
        parent = reopened(self.parent)[0]
        path = self.out / "out" / trim.OUTPUT

        def edited(change):
            layout = reopened(path)[0]
            change(layout)
            write_gds(layout, self.out / "edited.gds", cell=layout.top_cell())
            return reopened(self.out / "edited.gds")[0]

        def array(layout):
            return next(i for i in layout.top_cell().each_inst() if i.is_regular_array())

        def moved(layout):
            i = array(layout)
            i.cell_inst = db.CellInstArray(i.cell_index, i.cplx_trans, db.Vector(31000, 1000),
                                           db.Vector(0, 0), 2, 1)

        def grown(layout):
            i = array(layout)
            i.cell_inst = db.CellInstArray(i.cell_index, i.cplx_trans, i.a, i.b, 3, 1)

        def turned(layout):
            top = layout.top_cell()
            index = layout.layer(36, 10)
            text = next(s for s in top.shapes(index).each() if s.is_text())
            top.shapes(index).erase(text)
            top.shapes(index).insert(db.Text("F2_403", db.Trans(1, False, 100000, 5000)))

        def rescaled(layout):
            layout.dbu = 0.002

        for change, message in ((moved, "instance placement"), (grown, "instance placement"),
                                (turned, "label"), (rescaled, "database unit")):
            with self.subTest(change.__name__), self.assertRaisesRegex(ValueError, message):
                trim.readback(parent, edited(change), built["changed_fill_cells"])

    def test_dummy_the_top_cell_owns_is_cut_at_the_identity_transform(self):
        layout = db.Layout()
        layout.dbu = 0.001
        top = layout.create_cell("chip_top")
        top.shapes(layout.layer(*MET1_DUMMY)).insert(db.Box(0, 0, 3000, 3000))
        top.shapes(layout.layer(*MET1_DUMMY)).insert(db.Box(20000, 0, 23000, 3000))
        top.shapes(layout.layer(*MET1)).insert(db.Box(3500, 0, 4500, 3000))
        built = trim.trim(layout)
        self.assertEqual(built["fill_masters"], ["chip_top"])
        self.assertEqual(built["changed_fill_cells"], {"chip_top": {"34/4": 4500000}})
        self.assertEqual(findings(top, MET1_DUMMY, MET1), 0)

    def runner(self, markers=None, rules=RULES, seen=None):
        """A native deck stand-in: its report is a function of the stream it is given."""
        def run(gds, path):
            if seen is not None:
                seen.append(digest(gds))
            report(path, rules=rules, items=(markers or {}).get(digest(gds), ()))
        return run

    def test_the_record_runs_the_decks_on_verified_copies_apart_from_the_precheck(self):
        built, _ = self.build()
        out = self.out / "out"
        (out / trim.BUILD).write_text(json.dumps(built))
        kwargs = {"klayout": "KLayout 0.30.12", "pdk": "gf180mcuD at f6eeac7"}
        seen = []
        run = self.runner({built["parent_gds_sha256"]: ["DM1.3", "DM1.3", "DM3.3"]}, seen=seen)
        record = trim.record(out, self.parent, run, **kwargs)
        self.assertEqual(seen, [built["parent_gds_sha256"], built["gds_sha256"]])
        deck = record["foundry_deck"]
        self.assertEqual(deck["parent"]["dummy_to_drawn_spacing"],
                         {"Metal1": 2, "Metal2": 0, "Metal3": 1, "Metal4": 0, "Metal5": 0})
        self.assertEqual(deck["parent"]["per_layer"]["Metal1"], {"DM1.2b": 0, "DM1.3": 2, "DM1.8": 0})
        self.assertEqual((deck["parent"]["categories"], deck["parent"]["markers"]),
                         (15, {"DM1.3": 2, "DM3.3": 1}))
        self.assertEqual((deck["parent"]["gds_sha256"], deck["trimmed"]["gds_sha256"]),
                         (built["parent_gds_sha256"], built["gds_sha256"]))
        self.assertEqual((deck["trimmed"]["categories"], deck["trimmed"]["markers"]), (15, {}))
        self.assertEqual(deck["trimmed"]["dummy_to_drawn_spacing"], {metal: 0 for metal in landing.METALS})
        self.assertEqual((record["gds_sha256"], record["trimmed"]), (built["gds_sha256"], True))
        self.assertEqual((record["foundry_deck"]["klayout"], record["foundry_deck"]["pdk"]),
                         ("KLayout 0.30.12", "gf180mcuD at f6eeac7"))
        self.assertEqual(record["wafer_space_precheck"], {"status": "not run",
                         "kept_by": "the shared die of gf180-ws-run3, apart from this record"})

    def test_the_record_refuses_a_dirty_stream_whatever_report_is_lying_about(self):
        built, _ = self.build()
        out = self.out / "out"
        (out / trim.BUILD).write_text(json.dumps(built))
        kwargs = {"klayout": "KLayout 0.30.12", "pdk": "gf180mcuD at f6eeac7"}
        # a stale clean report left beside the stage must not stand for a dirty stream
        report(out / "dummy.lyrdb")
        dirty = self.runner({built["gds_sha256"]: ["DM4.3"]})
        with self.assertRaisesRegex(ValueError, "reports {'DM4.3': 1} on the trimmed carrier"):
            trim.record(out, self.parent, dirty, **kwargs)
        with self.assertRaisesRegex(ValueError, "15-rule dummy metal deck"):
            trim.record(out, self.parent, self.runner(rules=RULES[:14]), **kwargs)
        other = reopened(self.parent)[0]
        other.top_cell().shapes(other.layer(*MET1)).insert(db.Box(0, 0, 1000, 1000))
        write_gds(other, self.out / "another.gds", cell=other.top_cell())
        saved = (out / trim.OUTPUT).read_bytes()
        (out / trim.OUTPUT).write_bytes((self.out / "another.gds").read_bytes())
        with self.assertRaisesRegex(ValueError, "does not hold the streams of its build record"):
            trim.record(out, self.parent, self.runner(), **kwargs)
        (out / trim.OUTPUT).write_bytes(saved)
        with self.assertRaisesRegex(ValueError, "does not hold the streams of its build record"):
            trim.record(out, self.out / "another.gds", self.runner(), **kwargs)

    def test_the_record_refuses_a_deck_that_leaves_no_report_or_alters_its_input(self):
        built, _ = self.build()
        out = self.out / "out"
        (out / trim.BUILD).write_text(json.dumps(built))
        kwargs = {"klayout": "KLayout 0.30.12", "pdk": "gf180mcuD at f6eeac7"}
        with self.assertRaises(FileNotFoundError):
            trim.record(out, self.parent, lambda gds, path: None, **kwargs)

        def alters(gds, path):
            Path(gds).write_bytes(b"x")
            report(path)
        with self.assertRaisesRegex(ValueError, "changed the stream it read"):
            trim.record(out, self.parent, alters, **kwargs)

    def test_the_committed_record_names_the_delivered_stream_and_a_clean_census(self):
        record = json.loads(RECORD.read_text())
        self.assertEqual((record["schema"], record["trimmed"]), (trim.SCHEMA, False))
        self.assertEqual((record["parent_gds_sha256"], record["gds_sha256"]),
                         (DELIVERED["gds_sha256"], DELIVERED["gds_sha256"]))
        self.assertEqual((record["changed_fill_cells"], record["dummy_removed_nm2"]), ({}, {}))
        self.assertEqual(len(record["fill_masters"]), 39)
        self.assertEqual(record["placements"], {name: 1 for name in record["fill_masters"]})
        self.assertEqual(record["clearance_um"], landing.DUMMY_SPACE_UM)
        deck = record["foundry_deck"]
        self.assertEqual((deck["decks"], deck["variant"], deck["mode"]), (trim.DUMMY_DECKS, "D", "deep"))
        for side in ("parent", "trimmed"):
            self.assertEqual(deck[side]["gds_sha256"], DELIVERED["gds_sha256"])
            self.assertEqual(deck[side]["categories"], trim.DUMMY_CATEGORIES)
            self.assertEqual(deck[side]["markers"], {})
            self.assertEqual(deck[side]["dummy_to_drawn_spacing"],
                             {metal: 0 for metal in landing.METALS})
            self.assertEqual(deck[side]["per_layer"],
                             {f"Metal{n}": {f"DM{n}.{rule}": 0 for rule in ("2b", "3", "8")}
                              for n in range(1, 6)})
        self.assertEqual(record["wafer_space_precheck"]["status"], "not run")

    def test_the_pinned_stream_is_the_head_of_the_committed_chain(self):
        """No record under `flow/` may take the pin as its parent and make a newer stream of it.

        This reads every committed record rather than the pin, so it fails when a later stage
        lands and the pin goes stale. A record that consumes the pin and makes no stream (the
        array members) or keeps its bytes (this one) leaves it the head."""
        head = DELIVERED["gds_sha256"]
        consumers = []
        for path in sorted((ROOT / "flow").rglob("*.json")):
            try:
                found = json.loads(path.read_text())
            except ValueError:
                continue
            if isinstance(found, dict) and found.get("parent_gds_sha256") == head:
                consumers.append(path)
                self.assertIn(found.get("gds_sha256", head), (head,),
                              f"{path.name} makes a stream from the pin: re-pin the stage to it")
        self.assertIn(RECORD, consumers)

    @unittest.skipUnless(os.environ.get("TRIM_DUMMY_PARENT"),
                         "needs the repaired carrier as candidate.gds under TRIM_DUMMY_PARENT")
    def test_build_reproduces_the_recorded_stream(self):
        parent = Path(os.environ["TRIM_DUMMY_PARENT"]) / "candidate.gds"
        with tempfile.TemporaryDirectory() as directory:
            built = trim.build(parent, Path(directory) / "out")
        record = json.loads(RECORD.read_text())
        self.assertEqual({key: built[key] for key in record if key != "foundry_deck"
                          and key != "wafer_space_precheck"},
                         {key: record[key] for key in built})


if __name__ == "__main__":
    unittest.main()
