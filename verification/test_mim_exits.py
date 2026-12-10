"""Check how the installed carrier opens the two perimeter MIM specimens."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))
import array_trial  # noqa: E402
import mim_exits as exits  # noqa: E402
import trial_route  # noqa: E402
from assemble import digest  # noqa: E402
from place_specimens import blockages  # noqa: E402
from specimen_banks import drop_dummy  # noqa: E402
from verification.carrier_record_fixture import (  # noqa: E402
    ANTENNA_RULES, DUMMY_RULES, METAL_RULES, report)

FLOW = ROOT / "flow/shuttle-stream"
DEVICE = FLOW / "device-carrier"
RECORD = DEVICE / "mim-exits-carrier.json"
MANIFEST = DEVICE / "mim-exits.artifacts.json"
RULED = ("array-nnative", "array-nthick", "array-pthick")
OPENED = "mim_454_kelvin", "mim_455_kelvin"


def carrier():
    """A stand-in carrier: the two specimens beside each other, each with one
    dummy-metal cell holding Metal1, Metal2 and Metal3 dummy, and a wire of its own."""
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("chip_top")
    for name, at in (("mim_454", (0, 0)), ("mim_455", (1000, 10))):
        specimen = layout.create_cell(name)
        fill = layout.create_cell(name + exits.FILL)
        for n, boxes in ((34, [(10, 10, 990, 990), (10, 1020, 500, 1100)]),
                         (36, [(10, 10, 990, 500)]),
                         (42, [(10, 10, 990, 990)])):
            for box in boxes:
                fill.shapes(layout.layer(n, exits.DUMMY)).insert(db.Box(*box))
        specimen.insert(db.CellInstArray(fill.cell_index(), db.Trans()))
        specimen.shapes(layout.layer(42, 0)).insert(db.Box(0, 0, 5, 5))
        top.insert(db.CellInstArray(specimen.cell_index(), db.Trans(*at)))
    top.shapes(layout.layer(34, 0)).insert(db.Box(2000, 2000, 2100, 2100))
    return layout


# The specimens' outlines in the stand-in carrier, in nanometres.
FRAMES = {"mim_454": db.Box(0, 0, 990, 1100), "mim_455": db.Box(1000, 10, 1990, 1110)}


def definition(layout, extra=()):
    """A DEF whose BLOCKAGES section carries the keepouts the specimens' dummy casts
    and one more row per metal."""
    rows = "".join(
        exits.row(metal, box)
        for specimen in exits.cast_keepouts(layout, FRAMES).values()
        for metal, boxes in specimen.items()
        for box in boxes
    )
    rows += "".join(exits.row(metal, db.Box(a, b, c, d)) for metal, a, b, c, d in extra)
    return f"DESIGN chip_top ;\nUNITS DISTANCE MICRONS 2000 ;\nBLOCKAGES {rows.count('- LAYER')} ;\n{rows}END BLOCKAGES\n\nEND DESIGN\n"


def abstract():
    """Four Kelvin capacitor abstracts in the carrier's format, two of them the specimens."""
    text = ["VERSION 5.8 ;", "BUSBITCHARS \"[]\" ;", "DIVIDERCHAR \"/\" ;", ""]
    for code, (width, height) in (("452", (286.8, 130.0)), ("453", (286.8, 130.0)),
                                  ("454", (1277.0, 1036.2)), ("455", (1280.8, 1040.0))):
        obstructions = [(layer, width, height) for layer in ("Metal1", "Via1", "Metal2", "Via2")]
        obstructions += [("Metal3", width, 1.0), ("Via3", width, height), ("Metal4", width, height),
                         ("Via4", width, height), ("Metal5", width, 1.0)]
        text += [f"MACRO mim_{code}_kelvin", "  CLASS BLOCK ;", "  ORIGIN 0 0 ;",
                 f"  SIZE {width:.3f} BY {height:.3f} ;", "  SYMMETRY X Y ;",
                 "  PIN F2", "    DIRECTION INOUT ;", "    USE SIGNAL ;", "    PORT",
                 "      LAYER Metal3 ;", "      RECT 0.000 2.000 0.800 6.000 ;", "    END", "  END F2",
                 "  OBS"]
        text += [f"    LAYER {layer} ;\n    RECT 0.000 0.000 {w:.3f} {h:.3f} ;"
                 for layer, w, h in obstructions]
        text += ["  END", f"END mim_{code}_kelvin", ""]
    return "\n".join(text) + "\nEND LIBRARY\n"


class OpenedSpecimens(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout = carrier()

    def test_the_dummy_casts_the_keepouts_the_placement_carries(self):
        cast = exits.cast_keepouts(self.layout, FRAMES)
        self.assertEqual(sorted(cast), ["mim_454", "mim_455"])
        self.assertEqual(sorted(cast["mim_454"]), ["Metal1", "Metal2"])
        self.assertEqual(len(cast["mim_454"]["Metal1"]), 2)
        self.assertEqual(len(cast["mim_454"]["Metal2"]), 1)
        self.assertEqual(cast["mim_454"]["Metal1"], [db.Box(-1990, -1990, 2990, 2990), db.Box(-1990, 2990, 2500, 3100)])
        self.assertEqual(cast["mim_455"]["Metal2"], [db.Box(-990, -1980, 3990, 2510)])
        self.assertEqual(cast["mim_455"]["Metal1"], [db.Box(-990, -1980, 3990, 3000), db.Box(-990, 3000, 3500, 3110)])
        cast_rows = sum(len(boxes) for specimen in cast.values() for boxes in specimen.values())
        self.assertEqual(cast_rows, 6)
        text = definition(self.layout, (("Metal3", 0, 0, 10, 10), ("Metal1", 5000, 5000, 5010, 5010)))
        self.assertEqual(blockages(text)[0], cast_rows + 2)
        opened, removed = exits.opened_definition(text, cast)
        self.assertEqual(removed, {"Metal1": 4, "Metal2": 2})
        self.assertEqual((blockages(text)[0], blockages(opened)[0]), (cast_rows + 2, 2))
        self.assertEqual(exits.BLOCKAGES.sub("", opened), exits.BLOCKAGES.sub("", text))
        self.assertEqual(sorted(blockages(opened)[1]), ["Metal1", "Metal3"])
        self.assertEqual(blockages(opened)[1]["Metal1"].bbox(), db.Box(10000, 10000, 10020, 10020))
        with self.assertRaisesRegex(ValueError, "exactly once"):
            exits.opened_definition(opened, cast)
        with self.assertRaisesRegex(ValueError, "Missing DEF section BLOCKAGES"):
            exits.opened_definition("DESIGN chip_top ;\n", cast)

    def test_opening_drops_the_dummy_of_the_two_layers_and_nothing_else(self):
        saved = carrier()
        dropped = {}
        for name in exits.SPECIMENS:
            dropped[name] = drop_dummy(saved.cell(name), exits.LAYERS)
        self.assertEqual(dropped, {
            "mim_454": {"Metal1": 960400 + 39200, "Metal2": 480200},
            "mim_455": {"Metal1": 960400 + 39200, "Metal2": 480200},
        })
        self.assertEqual(
            exits.changes(self.layout, saved),
            [(f"mim_45{n}{exits.FILL}", f"{layer}/{exits.DUMMY}")
             for n in (4, 5) for layer in (34, 36)],
        )
        self.assertTrue(db.Region(saved.cell("mim_454__density_fill").shapes(saved.layer(42, 4))).count())
        self.assertFalse(db.Region(saved.cell("mim_454__density_fill").shapes(saved.layer(34, 4))).count())

    def test_a_specimen_is_refused_whose_dummy_is_not_in_one_cell_inside_its_outline(self):
        spread = carrier()
        spread.cell("mim_454").shapes(spread.layer(34, 4)).insert(db.Box(0, 0, 10, 10))
        with self.assertRaisesRegex(ValueError, "one dummy-metal cell at the origin of mim_454"):
            exits.cast_keepouts(spread, FRAMES)
        outside = carrier()
        outside.cell("mim_455__density_fill").shapes(outside.layer(36, 4)).insert(db.Box(-20, -20, -10, -10))
        with self.assertRaisesRegex(ValueError, "drawing of mim_455 is not the outline of its abstract"):
            exits.cast_keepouts(outside, FRAMES)
        short = carrier()
        with self.assertRaisesRegex(ValueError, "drawing of mim_454 is not the outline of its abstract"):
            exits.cast_keepouts(short, {**FRAMES, "mim_454": db.Box(0, 0, 990, 1200)})
        turned = carrier()
        (instance,) = [i for i in turned.top_cell().each_inst() if i.cell.name == "mim_455"]
        instance.trans = db.Trans(db.Trans.R90, db.Vector(1000, 10))
        with self.assertRaisesRegex(ValueError, "placed once, unturned"):
            exits.placed(turned, "mim_455")
        twice = carrier()
        twice.top_cell().insert(db.CellInstArray(twice.cell("mim_454").cell_index(), db.Trans(0, 3000)))
        with self.assertRaisesRegex(ValueError, "placed once, unturned"):
            exits.placed(twice, "mim_454")

    def test_the_abstract_opens_the_two_specimens_and_leaves_the_other_two(self):
        committed = abstract()
        opened, removed = exits.opened_abstract(committed)
        self.assertEqual(sorted(removed), sorted(OPENED))
        self.assertEqual(removed["mim_454_kelvin"], {
            "Metal1": [0.0, 0.0, 1277.0, 1036.2], "Via1": [0.0, 0.0, 1277.0, 1036.2],
            "Metal2": [0.0, 0.0, 1277.0, 1036.2],
        })
        self.assertEqual(removed["mim_455_kelvin"]["Via1"], [0.0, 0.0, 1280.8, 1040.0])
        self.assertNotIn("    LAYER Metal1 ;\n    RECT 0.000 0.000 1277.000 1036.200 ;", opened)
        self.assertNotIn("    LAYER Metal2 ;\n    RECT 0.000 0.000 1280.800 1040.000 ;", opened)
        self.assertIn("    LAYER Metal1 ;\n    RECT 0.000 0.000 286.800 130.000 ;", opened)
        self.assertIn("    LAYER Via2 ;\n    RECT 0.000 0.000 1277.000 1036.200 ;", opened)
        self.assertEqual(len(opened.split("LAYER ")), len(committed.split("LAYER ")) - 6)
        self.assertEqual(
            [m[0] for m in exits.MACRO.finditer(opened) if m[2] not in OPENED],
            [m[0] for m in exits.MACRO.finditer(committed) if m[2] not in OPENED],
        )
        twice = committed.replace(
            "    LAYER Metal1 ;\n    RECT 0.000 0.000 1277.000 1036.200 ;",
            "    LAYER Metal1 ;\n    RECT 0.000 0.000 1277.000 1036.200 ;\n"
            "    RECT 0.000 0.000 10.000 10.000 ;",
        )
        with self.assertRaisesRegex(ValueError, "Expected one Metal1 obstruction in mim_454_kelvin"):
            exits.opened_abstract(twice)
        missing = committed.replace("    LAYER Via1 ;\n    RECT 0.000 0.000 1280.800 1040.000 ;\n", "")
        with self.assertRaisesRegex(ValueError, "does not obstruct"):
            exits.opened_abstract(missing)
        one = committed[: committed.index("MACRO mim_455_kelvin")] + "END LIBRARY\n"
        with self.assertRaisesRegex(ValueError, "does not hold both specimens"):
            exits.opened_abstract(one)

    def test_abstracts_opens_the_committed_abstract_in_place_and_refuses_another(self):
        committed = abstract()
        opened, _ = exits.opened_abstract(committed)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / exits.ABSTRACT).write_text(committed)
            record = root / "record.json"
            record.write_text(json.dumps({"mim_lef_sha256": "0" * 64}))
            with self.assertRaisesRegex(ValueError, "not the committed one"):
                exits.abstracts(root, record)
            with mock.patch.object(exits, "COMMITTED", hashlib.sha256(committed.encode()).hexdigest()):
                with self.assertRaisesRegex(ValueError, "not the one the record names"):
                    exits.abstracts(root, record)
                record.write_text(json.dumps({"mim_lef_sha256": hashlib.sha256(opened.encode()).hexdigest()}))
                self.assertEqual(exits.abstracts(root, record), digest(root / exits.ABSTRACT))
                self.assertEqual((root / exits.ABSTRACT).read_text(), opened)
                with self.assertRaisesRegex(ValueError, "not the committed one"):
                    exits.abstracts(root, record)


class Crossings(unittest.TestCase):
    def test_the_wire_a_route_draws_inside_a_specimen_is_read_by_metal(self):
        box = [0, 1000, 2000, 3000]
        route = (
            "F1_361 ( a b ) + USE SIGNAL\n      + ROUTED Metal2 ( -2000 0 ) ( 0 0 ) ( 0 4000 )\n"
            "      NEW Metal1 ( 0 4000 ) ( 2000 4000 ) ( * 2000 )\n      NEW Via1 via1 ( 0 4000 )\n"
        )
        self.assertEqual(exits.inside(route, box), {"Metal2": 1.0, "Metal1": 0.5})
        self.assertEqual(exits.inside("F1_361 ( a b ) + USE SIGNAL", box), {})
        crossing = exits.inside("F1_361 ( a b ) + USE SIGNAL\n      + ROUTED Metal2 ( 500 1500 ) ( 1500 2500 )\n", box)
        self.assertEqual(crossing, {})
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            other = "F1_362 ( a b ) + USE SIGNAL\n      + ROUTED Metal2 ( 3000 0 ) ( 3000 4000 )\n"
            (folder / "routed.def").write_text(
                f"NETS 2 ;\n    - {route};\n    - {other};\nEND NETS\n"
            )
            self.assertEqual(
                exits.crossings(folder, ["F1_361", "F1_362"], {"spec_454": box, "spec_455": [4000, 0, 6000, 4000]}),
                {
                    "spec_454": {"nets": {"Metal1": 1, "Metal2": 1}, "wire_um": {"Metal1": 0.5, "Metal2": 1.0}},
                    "spec_455": {"nets": {}, "wire_um": {}},
                },
            )


class Record(unittest.TestCase):
    def fixture(self, root):
        gds, definition = root / "candidate.gds", root / "candidate.def"
        gds.write_bytes(b"gds")
        nets = "NETS 582 ;\n" + "".join(
            f"    - n{n} ( a p ) + USE SIGNAL\n      + FIXED Metal2 ( 0 0 ) ( 100 0 ) ;\n"
            for n in range(exits.FIXED)
        ) + "END NETS\n"
        definition.write_text(nets)
        lefs = root / "lefs"
        lefs.mkdir()
        (lefs / exits.BANK).write_text("bank-a")
        abstract = lefs / exits.ABSTRACT
        abstract.write_text("opened")
        built = {"gds_sha256": digest(gds), "def_sha256": digest(definition),
                 "parent_gds_sha256": digest(root / "parent.gds"), "mim_lef_sha256": digest(abstract)}
        (root / exits.BUILD).write_text(json.dumps(built))
        clean, marked = root / "clean.lyrdb", root / "marked.lyrdb"
        report(clean, METAL_RULES)
        report(marked, METAL_RULES, [METAL_RULES[-1]])
        antenna, parent_antenna = root / "antenna.lyrdb", root / "parent-antenna.lyrdb"
        report(antenna, ANTENNA_RULES)
        report(parent_antenna, ANTENNA_RULES)
        dummy, parent_dummy = root / "dummy.lyrdb", root / "parent-dummy.lyrdb"
        report(dummy, DUMMY_RULES)
        report(parent_dummy, DUMMY_RULES)
        work = root / "work"
        work.mkdir()
        return dict(
            out=root, interfaces=root / "interfaces.json", decks=clean, antenna=antenna,
            parent_gds=root / "parent.gds", parent_antenna=parent_antenna, dummy=dummy,
            parent_dummy=parent_dummy, lefs=lefs, tech=root, work=work, klayout="KLayout 0",
            pdk="gf180mcuD at 0", stages=(),
        )

    def test_record_refuses_another_stream_a_marker_on_the_decks_and_a_run_that_is_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "parent.gds").write_bytes(b"parent")
            args = self.fixture(root)
            probe = args["interfaces"]
            probe.write_text(json.dumps({"gds_sha256": "0" * 64}))
            with self.assertRaisesRegex(ValueError, "The probe describes another stream"):
                exits.record(**args)
            probe.write_text(json.dumps({"gds_sha256": digest(root / "candidate.gds"),
                                         "signal_nets_physically_connected": exits.FIXED - 1}))
            with self.assertRaisesRegex(ValueError, "connects 581 of the 582 fixed nets"):
                exits.record(**args)
            probe.write_text(json.dumps({"gds_sha256": digest(root / "candidate.gds"),
                                         "signal_nets_physically_connected": exits.FIXED}))
            with self.assertRaisesRegex(ValueError, f"report {{'{METAL_RULES[-1]}': 1}}"):
                exits.record(**{**args, "decks": root / "marked.lyrdb"})
            report(args["antenna"], ANTENNA_RULES, [ANTENNA_RULES[0]])
            with self.assertRaisesRegex(ValueError, f"reports {{'{ANTENNA_RULES[0]}': 1}} on the repaired carrier"):
                exits.record(**args)
            report(args["antenna"], ANTENNA_RULES)
            report(args["dummy"], DUMMY_RULES, [DUMMY_RULES[0]])
            with self.assertRaisesRegex(ValueError, f"reports {{'{DUMMY_RULES[0]}': 1}} on the repaired carrier"):
                exits.record(**args)
            report(args["dummy"], DUMMY_RULES)
            (args["lefs"] / exits.ABSTRACT).write_text("another")
            with self.assertRaisesRegex(ValueError, "did not read the specimens' abstract"):
                exits.record(**args)
            (args["lefs"] / exits.ABSTRACT).write_text("opened")
            with self.assertRaisesRegex(ValueError, "No run of the stage under the work directory"):
                exits.record(**{**args, "stages": ("array-nnative",)})

    def test_record_refuses_a_parent_deck_read_on_another_stream_and_another_rule_count(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "parent.gds").write_bytes(b"parent")
            args = self.fixture(root)
            (root / "interfaces.json").write_text(json.dumps(
                {"gds_sha256": digest(root / "candidate.gds"), "signal_nets_physically_connected": exits.FIXED}))
            (root / "another.gds").write_bytes(b"another stream")
            with self.assertRaisesRegex(ValueError, "The parent's antenna report was not read on the repaired carrier"):
                exits.record(**{**args, "parent_gds": root / "another.gds"})
            report(args["parent_antenna"], ANTENNA_RULES[:23])
            with self.assertRaisesRegex(ValueError, "Expected the 24-rule antenna deck on both streams"):
                exits.record(**args)
            report(args["parent_antenna"], ANTENNA_RULES)
            report(args["dummy"], DUMMY_RULES[:14])
            with self.assertRaisesRegex(ValueError, "Expected the 15-rule dummy metal deck on both streams"):
                exits.record(**args)

    def test_refuses_a_parent_other_than_the_committed_repaired_stream(self):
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
            record.write_text(json.dumps({"def_sha256": digest(root / "parent.def"),
                                          "gds_sha256": digest(root / "parent.gds")}))
            (root / "mim.lef").write_text(abstract())
            with self.assertRaisesRegex(ValueError, "The carrier's abstract is not the committed one"):
                exits.open_carrier(root / "parent.def", root / "parent.gds", root, root / "out",
                                   record=record)
            self.assertFalse((root / "out").exists())


    def trial_fixture(self, root):
        (root / "parent.gds").write_bytes(b"parent")
        args = self.fixture(root)
        args["stages"] = (RULED[0],)
        state = root / "candidate.def"
        text = state.read_text()
        nets = exits.section(text, "NETS")
        for name in ("one", "two"):
            nets[name] = f"{name} ( dut_array_nnative p ) ( sw_bank_00 p ) + USE SIGNAL"
        state.write_text(exits.write_section(text, "NETS", nets) + "BLOCKAGES 0 ;\nEND BLOCKAGES\n")
        built = root / exits.BUILD
        built.write_text(json.dumps({**json.loads(built.read_text()), "def_sha256": digest(state)}))
        args["interfaces"].write_text(json.dumps({
            "gds_sha256": digest(root / "candidate.gds"),
            "signal_nets_physically_connected": exits.FIXED,
        }))
        self.bank = args["lefs"] / exits.BANK
        self.bank.write_text("bank-a")
        self.shared_abstract = args["lefs"] / exits.ABSTRACT
        self.replace_abstract = False
        self.router_abstracts = []
        self.enterContext(mock.patch.object(trial_route, "fixed_metal", return_value={}))
        plan = json.loads(array_trial.RECORD.read_text())["floorplan_um"]
        self.enterContext(mock.patch.object(array_trial, "floorplan", return_value=plan))
        macro = {"pins": {"p": [("Metal1", "RECT", (0, 0, 100, 100))]}}
        self.enterContext(mock.patch.object(array_trial, "parse_macro", return_value=macro))
        self.router = self.enterContext(mock.patch.object(exits.subprocess, "run", side_effect=self.fake_route))
        return args

    def stage(self, args, suffix="", **options):
        stage = args["stages"][0]
        return exits.trial_stage(
            args["out"] / "candidate.def", stage, args["work"] / f"{stage}{suffix}",
            args["lefs"], args["tech"], args["out"] / exits.BUILD, **options,
        )

    def fake_route(self, command, *, stdout, stderr, check):
        env = dict(command[i + 1].split("=", 1) for i, arg in enumerate(command) if arg == "-e")
        snapshot = Path(env["CARRIER_LEFS"])
        if self.replace_abstract:
            self.shared_abstract.write_text("closed")
        self.router_abstracts.append((snapshot / exits.ABSTRACT).read_text())
        out = Path(env["CARRIER_OUTPUT"])
        stdout.write("OpenROAD build-A\nFinal congestion report:\n")
        for metal in range(1, 6):
            stdout.write(f"Metal{metal} 10 0 0.0% 0 / 0 / 0\n")
        if env.get("TRIAL_GLOBAL_ONLY"):
            (out / "route.guide").touch()
            stdout.write(exits.FINISHED[array_trial.GLOBAL] + "\n")
        else:
            text = (out / "input.def").read_text()
            nets = exits.section(text, "NETS")
            if "+ FIXED " not in nets["one"]:
                nets["one"] += "\n      + ROUTED Metal2 ( 0 0 ) ( 100 0 )"
            (out / "routed.def").write_text(exits.write_section(text, "NETS", nets))
            (out / "detail.drc").touch()
            stdout.write(exits.FINISHED[array_trial.DETAILED] + "\n")
        return subprocess.CompletedProcess(command, 0)

    def test_record_refuses_a_rejected_route_after_the_shared_abstract_is_restored(self):
        for suffix in ("", "-global", "-again"):
            with self.subTest(suffix=suffix), tempfile.TemporaryDirectory() as directory:
                args = self.trial_fixture(Path(directory))
                stage = args["stages"][0]
                options = {"global_only": suffix == "-global"}
                if suffix == "-again":
                    self.stage(args)
                    options["again"] = args["work"] / stage
                self.replace_abstract = True
                with self.assertRaisesRegex(ValueError, "The abstract changed while the router ran"):
                    self.stage(args, suffix, **options)
                self.shared_abstract.write_text("opened")
                with self.assertRaisesRegex(ValueError, "run left no run.json"):
                    exits.record(**args)
                self.assertEqual(self.router_abstracts[-1], "opened")
                folder = args["work"] / f"{stage}{suffix}"
                self.assertFalse((folder / "run.json").exists())

    def test_record_refuses_runs_that_read_different_bank_abstracts(self):
        with tempfile.TemporaryDirectory() as directory:
            args = self.trial_fixture(Path(directory))
            stage = args["stages"][0]
            self.stage(args, "-global", global_only=True)
            self.bank.write_text("bank-b")
            self.stage(args)
            self.stage(args, "-again", again=args["work"] / stage)
            with self.assertRaisesRegex(ValueError, "did not read the bank abstract"):
                exits.record(**args)
            self.bank.write_text("bank-a")
            with self.assertRaisesRegex(ValueError, "did not read the bank abstract"):
                exits.record(**args)

    def test_record_refuses_a_bank_abstract_replaced_after_the_runs(self):
        with tempfile.TemporaryDirectory() as directory:
            args = self.trial_fixture(Path(directory))
            self.stage(args)
            self.assertIn(
                digest(self.bank),
                json.loads((args["work"] / args["stages"][0] / "run.json").read_text()).values(),
            )
            self.bank.write_text("bank-b")
            with self.assertRaisesRegex(ValueError, "did not read the bank abstract"):
                exits.record(**args)

    def test_record_refuses_a_run_whose_router_output_failed_readback(self):
        with tempfile.TemporaryDirectory() as directory:
            args = self.trial_fixture(Path(directory))
            with mock.patch.object(array_trial, "read_run", side_effect=ValueError("unreadable output")):
                with self.assertRaisesRegex(ValueError, "unreadable output"):
                    self.stage(args)
            with self.assertRaisesRegex(ValueError, "does not record its abstract and its exit status"):
                exits.record(**args)

    def test_retry_rejects_global_modes_before_writing_state_or_launching_router(self):
        with tempfile.TemporaryDirectory() as directory:
            args = self.trial_fixture(Path(directory))
            stage = args["stages"][0]
            work = args["work"]
            self.stage(args, "-global", global_only=True)
            self.stage(args)
            self.router.reset_mock()
            with self.assertRaisesRegex(ValueError, "not a detailed route"):
                self.stage(args, "-again", again=work / f"{stage}-global")
            with self.assertRaisesRegex(ValueError, "second pass requires a detailed route"):
                self.stage(args, "-again", again=work / stage, global_only=True)
            self.router.assert_not_called()
            self.assertFalse((work / f"{stage}-after.def").exists())
            self.assertFalse((work / f"{stage}-again").exists())

    def test_record_refuses_a_global_run_on_the_detailed_routes_retry_state(self):
        with tempfile.TemporaryDirectory() as directory:
            args = self.trial_fixture(Path(directory))
            stage = args["stages"][0]
            self.stage(args)
            self.stage(args, "-again", again=args["work"] / stage)
            row = exits.record(**args)["array_trial"]["second_passes"][stage]
            self.assertEqual(row["left_open"], ["two"])

            retry = args["work"] / f"{stage}-again"
            metadata = retry / "run.json"
            metadata.write_text(json.dumps({**json.loads(metadata.read_text()), "global_only": True}))
            log = retry / "route.log"
            log.write_text(log.read_text().replace(
                exits.FINISHED[array_trial.DETAILED], exits.FINISHED[array_trial.GLOBAL],
            ))
            (retry / "routed.def").unlink()
            (retry / "route.guide").touch()
            with self.assertRaisesRegex(ValueError, "not a detailed route"):
                exits.record(**args)


class ReadBack(unittest.TestCase):
    """What `read_back` demands of a saved run before it counts as a measurement."""

    def row(self, **changes):
        return {"mode": array_trial.DETAILED, "openroad": "build-A", "exit_status": 0,
                "mim_lef_sha256": "opened", "bank_lef_sha256": "bank", **changes}

    def read(self, folder, row, abstract="opened", bank="bank"):
        with mock.patch.object(array_trial, "read_run", return_value=(row, {})):
            return exits.read_back("", "array-nnative", folder, folder, folder, abstract, bank)

    def folder(self, root, mode=array_trial.DETAILED, log=None):
        done = exits.FINISHED[mode] if log is None else log
        (root / "route.log").write_text(f"Final congestion report:\n{done}\n")
        (root / ("route.guide" if mode == array_trial.GLOBAL else "routed.def")).write_text("")
        return root

    def test_a_completed_run_is_read_without_the_evidence_in_its_row(self):
        with tempfile.TemporaryDirectory() as directory:
            for mode in (array_trial.DETAILED, array_trial.GLOBAL):
                row, _ = self.read(self.folder(Path(directory), mode), self.row(mode=mode))
                self.assertEqual(row, {"mode": mode, "openroad": "build-A"})

    def test_a_run_that_read_another_abstract_or_recorded_none_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = self.folder(Path(directory))
            with self.assertRaisesRegex(ValueError, "did not read the opened abstract"):
                self.read(folder, self.row(mim_lef_sha256="closed"))
            with self.assertRaisesRegex(ValueError, "did not read the bank abstract"):
                self.read(folder, self.row(bank_lef_sha256="other"))
            for key in ("mim_lef_sha256", "bank_lef_sha256"):
                row = self.row()
                del row[key]
                with self.assertRaisesRegex(ValueError, "does not record its abstract"):
                    self.read(folder, row)

    def test_a_failed_router_or_a_run_without_its_completion_evidence_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = self.folder(Path(directory))
            with self.assertRaisesRegex(ValueError, "exited with status 1"):
                self.read(folder, self.row(exit_status=1))
            (folder / "routed.def").unlink()
            with self.assertRaisesRegex(ValueError, "did not finish its detailed route"):
                self.read(folder, self.row())
            guided = self.folder(Path(directory), array_trial.GLOBAL, log="partial")
            with self.assertRaisesRegex(ValueError, "did not finish its global route"):
                self.read(guided, self.row(mode=array_trial.GLOBAL))
            self.folder(Path(directory), array_trial.GLOBAL)
            (Path(directory) / "route.guide").unlink()
            with self.assertRaisesRegex(ValueError, "did not finish its global route"):
                self.read(Path(directory), self.row(mode=array_trial.GLOBAL))


    def test_a_second_pass_on_another_build_is_refused_and_the_launch_checks_the_abstract(self):
        runs = {"array-nnative": {array_trial.DETAILED: self.row()}}
        self.assertEqual(exits.one_build(runs, {"array-nnative": self.row()}), "build-A")
        with self.assertRaisesRegex(ValueError, "more than one OpenROAD build"):
            exits.one_build(runs, {"array-nnative": self.row(openroad="build-B")})
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / exits.ABSTRACT).write_text("closed")
            with mock.patch.object(exits, "check_parent", return_value={"mim_lef_sha256": "0" * 64}), \
                    self.assertRaisesRegex(ValueError, "not the opened one"):
                exits.trial_stage(root / "state.def", "array-nnative", root / "out", root, root, root)


class CommittedRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads(RECORD.read_text())
        cls.parent = json.loads((exits.PARENT).read_text())
        cls.trial = json.loads((DEVICE / "array-trial.json").read_text())

    def test_the_record_binds_the_opened_carrier_to_its_parent(self):
        record = self.record
        self.assertEqual(
            (record["schema"], record["parent_def_sha256"], record["parent_gds_sha256"]),
            (exits.SCHEMA, self.parent["def_sha256"], self.parent["gds_sha256"]),
        )
        self.assertEqual(record["exits"], [34, 36])
        self.assertEqual((record["fixed_nets"], record["signal_nets"]), (582, 1638))
        self.assertEqual(record["committed_mim_lef_sha256"], exits.COMMITTED)
        self.assertEqual(
            self.trial["lef_sha256"], {"mim.lef": exits.COMMITTED,
                                       "dut_isofet_bank.lef": self.record["array_trial"]["lef_sha256"]["dut_isofet_bank.lef"]},
        )

    def test_the_two_specimens_give_up_their_dummy_and_its_keepouts(self):
        record = self.record
        self.assertEqual(sorted(record["specimens"]), sorted(exits.SPECIMENS))
        self.assertEqual(record["keepouts_removed"], {"Metal1": 64, "Metal2": 61})
        self.assertEqual(record["blockages"], {"before": self.trial["blockages"], "after": 6130})
        for name, specimen in record["specimens"].items():
            with self.subTest(specimen=name):
                self.assertEqual(specimen["abstract"], name + "_kelvin")
                self.assertEqual(specimen["outline_nm"], [1000 * v for v in self.trial["floorplan_um"]["mim"]["spec_" + name[-3:]]])
                self.assertEqual(sorted(specimen["dummy_dropped_nm2"]), ["Metal1", "Metal2"])
                self.assertEqual(specimen["keepouts_removed"], {"Metal1": 32, "Metal2": 29 if name == "mim_454" else 32})
                left, bottom, right, top = specimen["outline_nm"]
                self.assertEqual(
                    record["obstructions_dropped_um"][specimen["abstract"]],
                    {layer: [0.0, 0.0, (right - left) / 1000, (top - bottom) / 1000] for layer in exits.OBSTRUCTED},
                )
        self.assertEqual(
            record["dummy_dropped_nm2"],
            {metal: sum(s["dummy_dropped_nm2"][metal] for s in record["specimens"].values())
             for metal in ("Metal1", "Metal2")},
        )
        self.assertGreater(record["dummy_dropped_nm2"]["Metal1"], 1_000_000_000_000)

    def test_the_decks_report_nothing_on_the_opened_carrier_and_on_its_parent(self):
        native = self.record["native_drc"]
        self.assertEqual((native["version"], native["variant"], native["mode"]), ("KLayout 0.30.12", "D", "deep"))
        self.assertEqual(native["decks"], [*exits.DECKS, "antenna", *exits.DUMMY_DECKS])
        self.assertEqual((native["metal_and_via"]["categories"], native["metal_and_via"]["markers"]), (52, {}))
        self.assertEqual(native["metal_and_via"]["gds_sha256"], self.record["gds_sha256"])
        self.assertNotIn("antenna", self.parent["native_drc"])
        for deck, categories in (("antenna", 24), ("dummy_metal", 15)):
            with self.subTest(deck=deck):
                self.assertEqual(native[deck]["parent"]["markers"], {})
                self.assertEqual(native[deck]["parent"]["categories"], categories)
                self.assertEqual(native[deck]["parent"]["gds_sha256"], self.parent["gds_sha256"])
                self.assertEqual(native[deck]["opened"]["markers"], {})
                self.assertEqual(native[deck]["opened"]["categories"], categories)
                self.assertEqual(native[deck]["opened"]["gds_sha256"], self.record["gds_sha256"])
        probe, kept = self.record["physical_interfaces"], self.parent["physical_interfaces"]
        self.assertEqual((probe["signal_nets"], probe["signal_nets_physically_connected"]), (1638, 582))
        self.assertEqual(probe["gds_sha256"], self.record["gds_sha256"])
        self.assertEqual({k: v for k, v in probe.items() if k != "gds_sha256"},
                         {k: v for k, v in kept.items() if k != "gds_sha256"})

    def test_the_trials_ran_on_the_opened_carrier_with_the_committed_driver(self):
        trial = self.record["array_trial"]
        self.assertEqual(trial["stage_order"], list(RULED))
        self.assertEqual((trial["router_image"], trial["openroad"]), (self.trial["router_image"], self.trial["openroad"]))
        self.assertEqual(
            (trial["driver_sha256"], trial["route_script_sha256"], trial["trial_driver_sha256"]),
            (digest(FLOW / "trial_route.py"), digest(DEVICE / "trial-route.tcl"), digest(FLOW / "array_trial.py")),
        )
        self.assertEqual(trial["lef_sha256"]["mim.lef"], self.record["mim_lef_sha256"])
        self.assertEqual((trial["floorplan_um"], trial["regions_um"]),
                         (self.trial["floorplan_um"], self.trial["regions_um"]))
        for stage in RULED:
            runs = trial["stages"][stage]
            with self.subTest(stage=stage):
                self.assertIn(array_trial.GLOBAL, runs)
                self.assertEqual(tuple(runs), tuple(m for m in (array_trial.DETAILED, array_trial.GLOBAL) if m in runs))
                for mode, run in runs.items():
                    self.assertEqual((run["stage"], run["mode"], run["openroad"], run["threads"],
                                      run["iteration_limit"], run["fixed_nets_before"]),
                                     (stage, mode, self.trial["openroad"], 2, 64, 582))
                    self.assertEqual(run["nets"], self.trial["stages"][stage][array_trial.GLOBAL]["nets"])
                    self.assertEqual(run["ends"], self.trial["stages"][stage][array_trial.GLOBAL]["ends"])
                    self.assertEqual(run["router_input_sha256"], runs[array_trial.GLOBAL]["router_input_sha256"])
                self.assertNotEqual(runs[array_trial.GLOBAL]["router_input_sha256"],
                                    self.trial["stages"][stage][array_trial.GLOBAL]["router_input_sha256"])

    def test_no_ruled_stage_closes_on_the_opened_carrier_and_the_routes_use_the_exits(self):
        runs = self.record["array_trial"]["stages"]
        self.assertEqual(list(runs), list(RULED))
        for stage in RULED:
            self.assertIn(array_trial.DETAILED, runs[stage])
        measured = {
            "array-nnative": (105, 15, {"sw_bank_23": 8, "sw_bank_24": 7}, 22,
                             {"Metal Spacing Metal3": 1, "Short Metal2": 21}, {"selector banks": 22},
                             [7, 3, 2079], 64, {"mim_454": (14, 12943.68), "mim_455": (95, 94243.68)}),
            "array-nthick": (157, 11, {"sw_bank_16": 2, "sw_bank_17": 6, "sw_bank_18": 3}, 24,
                            {"Metal Spacing Metal2": 3, "Short Metal2": 20, "Short Metal3": 1},
                            {"selector banks": 20, "south of the MIM band": 4}, [13, 3, 914], 64,
                            {"mim_454": (123, 103015.32), "mim_455": (27, 24147.68)}),
            "array-pthick": (214, 10, {"sw_bank_19": 9, "sw_bank_21": 1}, 26,
                            {"Metal Spacing Metal2": 7, "Short Metal1": 1, "Short Metal2": 14, "Short Metal3": 3,
                             "Short Metal4": 1}, {"north of spec_452, to spec_455": 26}, [19, 1, 1816], 64,
                            {"mim_454": (66, 55686.4), "mim_455": (155, 132970.0)}),
        }
        for stage in RULED:
            run = runs[stage][array_trial.DETAILED]
            routed, open_, by_bank, findings, kinds, regions, overflow, iterations, crossings = measured[stage]
            with self.subTest(stage=stage):
                self.assertEqual(len(run["routed"]), routed)
                self.assertEqual(len(run["left_open"]), open_)
                self.assertEqual(len(run["routed"]) + len(run["left_open"]), run["nets"])
                self.assertEqual(run["router_drc_findings"], findings)
                self.assertEqual(run["findings_by_type_and_layer"], kinds)
                self.assertEqual(sum(kinds.values()), findings)
                self.assertEqual(run["left_open_by_bank"], by_bank)
                self.assertEqual(sum(by_bank.values()), open_)
                self.assertEqual({name: row["findings"] for name, row in run["detail_findings_by_region"].items()}, regions)
                self.assertEqual(sum(regions.values()), findings)
                self.assertEqual((run["global_route_overflow_h_v_total"], run["detailed_route_iterations"]), (overflow, iterations))
                for specimen in exits.SPECIMENS:
                    self.assertGreater(run["under_specimens"][specimen]["nets"]["Metal2"], 0)
                    self.assertGreater(run["under_specimens"][specimen]["wire_um"]["Metal2"], 0)
                    self.assertGreater(run["under_specimens"][specimen]["nets"]["Metal1"], 0)
                self.assertEqual(
                    {name: (row["nets"]["Metal2"], row["wire_um"]["Metal2"]) for name, row in run["under_specimens"].items()},
                    crossings,
                )
                self.assertNotIn("west of spec_454", run["detail_findings_by_region"])
                self.assertNotIn("channel between spec_453 and spec_455", run["detail_findings_by_region"])
        native = runs["array-nnative"][array_trial.DETAILED]
        self.assertEqual(native["under_specimens"]["mim_455"]["nets"]["Metal1"], 68)
        self.assertEqual(native["under_specimens"]["mim_455"]["wire_um"]["Metal1"], 11278.92)
        control = self.trial["stages"]["array-nnative"]["detailed"]
        self.assertEqual((len(control["routed"]), len(control["left_open"]), control["router_drc_findings"]), (80, 40, 267))
        self.assertIn("west of spec_454", control["detail_findings_by_region"])
        self.assertIn("channel between spec_453 and spec_455", control["detail_findings_by_region"])

    def test_a_second_pass_leaves_the_open_nets_of_a_stage_open(self):
        trial = self.record["array_trial"]
        again = trial["second_passes"]
        self.assertEqual(list(again), list(RULED))
        measured = {
            "array-nnative": (29, {"Short Metal2": 29}, [2, 0, 155], 62),
            "array-nthick": (24, {"Metal Spacing Metal2": 3, "Short Metal2": 20, "Short Metal3": 1}, [0, 0, 0], 63),
            "array-pthick": (48, {"Metal Spacing Metal2": 11, "Metal Spacing Metal3": 2, "Metal Spacing Metal5": 3,
                                  "Short Metal1": 8, "Short Metal2": 16, "Short Metal3": 8}, [0, 0, 0], 64),
        }
        for stage in RULED:
            row, first = again[stage], trial["stages"][stage][array_trial.DETAILED]
            findings, kinds, overflow, iterations = measured[stage]
            with self.subTest(stage=stage):
                self.assertEqual((row["stage"], row["mode"], row["iteration_limit"], row["threads"]),
                                 (stage, array_trial.DETAILED, 64, 2))
                self.assertEqual(row["nets"], len(first["left_open"]))
                self.assertEqual(row["fixed_nets_before"], exits.FIXED + len(first["routed"]))
                self.assertEqual((row["routed"], row["left_open"]), ([], first["left_open"]))
                self.assertEqual((row["router_drc_findings"], row["findings_by_type_and_layer"]), (findings, kinds))
                self.assertEqual(sum(kinds.values()), findings)
                self.assertEqual(row["left_open_by_bank"], first["left_open_by_bank"])
                self.assertEqual((row["global_route_overflow_h_v_total"], row["detailed_route_iterations"]),
                                 (overflow, iterations))
                self.assertEqual(row["under_specimens"], {name: {"nets": {}, "wire_um": {}} for name in exits.SPECIMENS})
                self.assertNotEqual(row["state_def_sha256"], self.record["def_sha256"])
        self.assertEqual(len({row["state_def_sha256"] for row in again.values()}), len(RULED))

    def test_the_manifest_names_the_opened_streams(self):
        entries = {e["name"]: e for e in json.loads(MANIFEST.read_text())["entries"]}
        self.assertEqual(sorted(entries), ["candidate.def", "candidate.gds"])
        self.assertEqual(entries["candidate.gds"]["sha256"], self.record["gds_sha256"])
        self.assertEqual(entries["candidate.def"]["sha256"], self.record["def_sha256"])


# Each runs in a process of its own: once a process has read the carrier's stream, KLayout
# returns the blockages in another order and the router input's digest changes, so the inputs
# are prepared in a process that read no stream.
ON_THE_PARENT = """
import json, shutil, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, sys.argv[2])
import mim_exits as exits
parent, lefs, out = (Path(p) for p in sys.argv[3:6])
built = exits.open_carrier(parent / "candidate.def", parent / "candidate.gds", lefs, out)
(out / exits.BUILD).write_text(json.dumps(built))
copied = out.with_name("lefs")
copied.mkdir()
for path in lefs.glob("*.lef"):
    shutil.copy(path, copied / path.name)
print(json.dumps({"gds": built["gds_sha256"], "def": built["def_sha256"],
                  "abstract": exits.abstracts(copied, out / exits.BUILD)}))
"""
ON_THE_OPENED = """
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, sys.argv[2])
from trial_route import router_input
text, lefs, tech = Path(sys.argv[3]).read_text(), Path(sys.argv[4]), Path(sys.argv[5])
inputs = {stage: router_input(text, stage, lefs, tech) for stage in sys.argv[6:]}
print(json.dumps({"inputs": {stage: hashlib.sha256(subset.encode()).hexdigest() for stage, (subset, _) in inputs.items()},
                  "open": {stage: sorted(new) for stage, (_, new) in inputs.items()}}))
"""


@unittest.skipUnless(
    os.environ.get("MIM_EXITS_PARENT") and os.environ.get("CARRIER_LEFS") and os.environ.get("PDK_ROOT"),
    "needs the repaired carrier, the carrier LEFs and the PDK",
)
class OpenedSpecimensOnTheCarrier(unittest.TestCase):
    def test_opening_the_committed_parent_gives_the_recorded_streams_abstract_and_inputs(self):
        parent = Path(os.environ["MIM_EXITS_PARENT"])
        lefs = Path(os.environ["CARRIER_LEFS"])
        tech = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
        record = json.loads(RECORD.read_text())
        flow = str(ROOT / "flow/shuttle-stream")
        with tempfile.TemporaryDirectory() as scratch:
            out = Path(scratch) / "opened"
            # The first reads the carrier's 110 MB stream; the second reads none.
            opened = subprocess.run(
                [sys.executable, "-c", ON_THE_PARENT, str(ROOT), flow, str(parent), str(lefs), str(out)],
                capture_output=True, text=True, check=True,
            )
            prepared = subprocess.run(
                [sys.executable, "-c", ON_THE_OPENED, str(ROOT), flow, str(out / "candidate.def"),
                 str(out.with_name("lefs")), str(tech), *RULED],
                capture_output=True, text=True, check=True,
            )
            found, inputs = json.loads(opened.stdout), json.loads(prepared.stdout)
        self.assertEqual((found["gds"], found["def"]), (record["gds_sha256"], record["def_sha256"]))
        self.assertEqual(found["abstract"], record["mim_lef_sha256"])
        for stage in RULED:
            runs = record["array_trial"]["stages"][stage]
            with self.subTest(stage=stage):
                self.assertEqual(inputs["inputs"][stage], runs[array_trial.GLOBAL]["router_input_sha256"])
                self.assertEqual(inputs["inputs"][stage], runs[array_trial.DETAILED]["router_input_sha256"])
                self.assertEqual(sorted(inputs["open"][stage]),
                                 sorted(runs[array_trial.DETAILED]["routed"] + runs[array_trial.DETAILED]["left_open"]))


if __name__ == "__main__":
    unittest.main()
