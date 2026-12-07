"""Check the jumpers, the drops and the run move of `decoder_antenna.py`, and the record of the repaired stream."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))
import carrier_record  # noqa: E402
import decoder_antenna as repair  # noqa: E402
from assemble import STACK, digest  # noqa: E402
from isofet_exits import changes  # noqa: E402
from isofet_windows import drop_lines  # noqa: E402
from prepare_carrier import section  # noqa: E402

CARRIER = ROOT / "flow/shuttle-stream/device-carrier"
RECORD = CARRIER / "decoder-antenna.json"
PARENT = json.loads((CARRIER / "decoder-routes-carrier.json").read_text())
NET, X, SOUTH, KEEP, SPLIT, NORTH = repair.RUN_MOVE
LAYERS = ("Metal1", "Via1", "Metal2", "Via2", "Metal3", "Via3", "Metal4", "Via4", "Metal5")
CHANGED = repair.CHANGED
REPORT = "<report-database><categories>{categories}</categories><items>{items}</items></report-database>"
METAL_RULES = [f"R{n}" for n in range(52)]
ANTENNA_RULES = [f"ANT.f{n}" for n in range(24)]
DUMMY_RULES = [f"DM.f{n}" for n in range(15)]
ITEM = ("<item><category>{rule}</category><values><value>polygon: (0,0;0,1;1,1;1,0)</value>"
        "<value>[#GATE_AREA] float: 0.4746</value><value>[#RATIO] float: 1.5</value></values></item>")
RULE = "ANT.16_i_ANT.4"


def report(path, rules, items=()):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(REPORT.format(
        categories="".join(f"<category><name>{rule}</name></category>" for rule in rules),
        items="".join(ITEM.format(rule=rule) for rule in items)))


def definition():
    """A NETS section standing in for the carrier: one wire per jumper, one trunk per table of drops,
    the run the stage moves, and a net the stage does not touch."""
    nets = {}
    for net, (x1, y, x2) in repair.JUMPERS.items():
        nets[net] = f"{net} ( ctrl {net} ) ( sw_bank ben ) + USE SIGNAL\n" \
                    f"      + FIXED Metal3 ( {x1 - 8000} {y} ) ( {x2 + 8000} * )"
    for net, ((west, y, east), _) in repair.RUNS.items():
        nets[net] = f"{net} ( ctrl {net} ) ( sw_bank ben ) + USE SIGNAL\n" \
                    f"      + FIXED Metal2 ( 10 10 ) ( 20 20 )\n" \
                    f"      NEW Metal5 ( {west} {y} ) ( {east} * )"
    nets[NET] += f"\n      NEW Metal4 ( {X} {SOUTH} ) ( * {NORTH} )"
    nets["member_enable[11]"] = "member_enable[11] ( a b ) + USE SIGNAL\n      + FIXED Metal3 ( 10 10 ) ( 20 20 )"
    return "NETS %d ;\n%sEND NETS\n" % (len(nets), "".join(f"    - {entry} ;\n" for entry in nets.values()))


def shapes(repaired):
    """The stage's route masks in DEF units of 0.5 nm, before or after the repair.

    A wire ends half its width beyond its last point and a landing is centred on its via,
    as the DEF draws them."""
    import klayout.db as db
    drawn = {layer: db.Region() for layer in LAYERS}
    # Keep the two via layers present in the parent GDS before the repair adds its vias.
    for layer in ("Via3", "Via4"):
        drawn[layer].insert(db.Box(0, 0, 520, 520))
    for x1, y, x2 in repair.JUMPERS.values():
        if repaired:
            drawn["Metal3"] += db.Box(x1 - 8000, y - 280, x1 + 380, y + 280)
            drawn["Metal3"] += db.Box(x2 - 380, y - 280, x2 + 8000, y + 280)
            drawn["Via3"] += db.Box(x1 - 260, y - 260, x1 + 260, y + 260)
            drawn["Via3"] += db.Box(x2 - 260, y - 260, x2 + 260, y + 260)
            drawn["Metal4"] += db.Box(x1 - 280, y - 380, x2 + 280, y + 380)
        else:
            drawn["Metal3"] += db.Box(x1 - 8000, y - 280, x2 + 8000, y + 280)
    for (west, y, east), drops in repair.RUNS.values():
        drawn["Metal5"] += db.Box(west - 440, y - 440, east + 440, y + 440) if not repaired else db.Region()
        if repaired:
            x = west
            for low, high in drops:
                drawn["Metal5"] += db.Box(x - 440, y - 440, low + 440, y + 440)
                drawn["Metal4"] += db.Box(low - 280, y - 280, high + 280, y + 280)
                for at in (low, high):
                    drawn["Metal4"] += db.Box(at - 280, y - 380, at + 280, y + 380)
                    drawn["Via4"] += db.Box(at - 260, y - 260, at + 260, y + 260)
                x = high
            drawn["Metal5"] += db.Box(x - 440, y - 440, east + 440, y + 440)
    if repaired:
        drawn["Metal4"] += db.Box(X - 280, SOUTH - 280, X + 280, KEEP + 380)
        drawn["Metal4"] += db.Box(X - 280, SPLIT - 380, X + 280, NORTH + 280)
        drawn["Metal3"] += db.Box(X - 280, KEEP - 280, X + 280, SPLIT + 280)
        for at in (KEEP, SPLIT):
            drawn["Metal3"] += db.Box(X - 380, at - 280, X + 380, at + 280)
            drawn["Via3"] += db.Box(X - 260, at - 260, X + 260, at + 260)
    else:
        drawn["Metal4"] += db.Box(X - 280, SOUTH - 280, X + 280, NORTH + 280)
    return drawn


def carrier(root, repaired):
    """A one-cell stand-in for the carrier holding the stage's route masks."""
    import klayout.db as db
    drawn = shapes(repaired)
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("chip_top")
    for layer, region in drawn.items():
        top.shapes(layout.layer(STACK[layer], 0)).insert(region.transformed(db.ICplxTrans(0.5)))
    path = root / f"carrier-{repaired}.gds"
    layout.write(str(path))
    return path, drawn


class RepairTests(unittest.TestCase):
    def test_changes_the_twelve_nets_and_nothing_else(self):
        text = definition()
        before, after = section(text, "NETS"), section(repair.repaired(text), "NETS")
        self.assertEqual({name for name in before if before[name] != after[name]},
                         set(repair.JUMPERS) | set(repair.RUNS))
        self.assertEqual(len(repair.JUMPERS) + len(repair.RUNS), 12)
        self.assertNotIn(NET, repair.JUMPERS)
        self.assertIn(NET, repair.RUNS)

    def test_cuts_each_run_where_the_route_is_one_wire(self):
        net, (x1, y, x2) = next(iter(repair.JUMPERS.items()))
        lines = [line.strip() for line in section(repair.repaired(definition()), "NETS")[net].splitlines()]
        self.assertEqual(lines[1:6], [
            f"+ FIXED Metal3 ( {x1 - 8000} {y} ) ( {x1} * )",
            f"NEW Metal3 ( {x1} {y} ) Via3_HV",
            f"NEW Metal4 ( {x1} {y} ) RECT ( -280 -380 2280 380 )",
            f"NEW Metal3 ( {x2} {y} ) Via3_HV",
            f"NEW Metal3 ( {x2} {y} ) ( {x2 + 8000} * )",
        ])
        # Every jumper is 1 µm from cut to cut.
        for x1, y, x2 in repair.JUMPERS.values():
            self.assertEqual(x2 - x1, 2000)

    def test_carries_each_trunk_on_metal4_and_moves_the_run(self):
        text = definition()
        after = section(repair.repaired(text), "NETS")
        for net, ((west, y, east), drops) in repair.RUNS.items():
            lines = [line.strip() for line in after[net].splitlines()]
            self.assertEqual(lines[2:2 + 4 * len(drops) + 1], drop_lines((net, west, y, east), drops))
        lines = [line.strip() for line in after[NET].splitlines()]
        self.assertEqual(lines[-5:], [
            f"NEW Metal4 ( {X} {SOUTH} ) ( * {KEEP} )",
            f"NEW Metal3 ( {X} {KEEP} ) Via3_HV",
            f"NEW Metal3 ( {X} {KEEP} ) ( * {SPLIT} )",
            f"NEW Metal3 ( {X} {SPLIT} ) Via3_HV",
            f"NEW Metal4 ( {X} {SPLIT} ) ( * {NORTH} )",
        ])
        # The drops of a trunk are in order, apart from one another and inside it.
        for (west, y, east), drops in repair.RUNS.values():
            self.assertTrue(all(west < low < high < east for low, high in drops))
            self.assertTrue(all(a[1] < b[0] for a, b in zip(drops, drops[1:])))
        # The moved part lies between the run's ends, and the Metal4 that stays above it reads under
        # the limit on a 4 µm² gate without a diode.
        self.assertTrue(SOUTH < KEEP < SPLIT < NORTH)
        self.assertLess((NORTH - SPLIT) / 2000 * 2 * 0.54 / 4.0, 400)

    def test_refuses_a_route_without_its_wire_or_already_repaired(self):
        text = definition()
        nets = section(text, "NETS")
        net, (x1, y, x2) = next(iter(repair.JUMPERS.items()))
        with self.assertRaisesRegex(ValueError, "already carries a jumper"):
            repair.repaired(repair.repaired(text))
        missing = text.replace(f"+ FIXED Metal3 ( {x1 - 8000} {y} ) ( {x2 + 8000} * )",
                               "+ FIXED Metal3 ( 10 10 ) ( 20 20 )")
        with self.assertRaisesRegex(ValueError, "Missing the horizontal Metal3 wire"):
            repair.repaired(missing)
        run_net, ((west, y, east), _) = next(iter(repair.RUNS.items()))
        no_run = text.replace(f"NEW Metal5 ( {west} {y} ) ( {east} * )", "NEW Metal5 ( 10 10 ) ( 20 20 )")
        with self.assertRaisesRegex(ValueError, f"Missing the Metal5 run of {re.escape(run_net)}"):
            repair.repaired(no_run)
        moved = text.replace(f"NEW Metal4 ( {X} {SOUTH} ) ( * {NORTH} )",
                             f"NEW Metal4 ( {X} {SOUTH} ) ( * {NORTH - 10} )")
        with self.assertRaisesRegex(ValueError, "Missing the Metal4 run of"):
            repair.repaired(moved)
        self.assertIn(f"+ FIXED Metal3 ( 10 10 ) ( 20 20 )",
                      section(repair.repaired(text), "NETS")["member_enable[11]"])
        run_net, ((west, y, east), drops) = next(iter(repair.RUNS.items()))
        entry = f"{run_net} ( a b ) + USE SIGNAL\n      + FIXED Metal2 ( 10 10 ) ( 20 20 )\n" \
                f"      NEW Metal5 ( {west} {y} ) ( {east} * )"
        with self.assertRaisesRegex(ValueError, "A drop overlaps another or leaves the run"):
            repair.dropped_run(entry, (run_net, west, y, east), [drops[0], drops[0], *drops[2:]])
        low = drops[0][0]
        with self.assertRaisesRegex(ValueError, "already drops to Metal4 at x"):
            repair.dropped_run(entry + f"\n      NEW Metal4 ( {low} {y} ) Via4_VH", (run_net, west, y, east), drops)


class MaskTests(unittest.TestCase):
    def test_refuses_a_mask_change_other_than_the_tables(self):
        import klayout.db as db
        old = {layer: region.transformed(db.ICplxTrans(0.5)) for layer, region in shapes(False).items()}
        new = {layer: region.transformed(db.ICplxTrans(0.5)) for layer, region in shapes(True).items()}
        for layer in CHANGED:
            self.assertEqual(repair.changed(layer, old[layer], new[layer]), repair.totals()[layer], layer)
        self.assertEqual(repair.changed("Metal2", db.Region(), db.Region()), (0, 0))
        # Seven jumpers: 0.62 µm of 0.28 µm wire lost under each, two 0.26 µm cuts and a 1.28 × 0.38 µm bridge.
        self.assertEqual(repair.totals()["Via3"], (7 * 135200 + 135200, 0))
        self.assertEqual(repair.totals()["Metal3"], (370798400, 7 * 173600))
        with self.assertRaisesRegex(ValueError, r"Unexpected change of Metal4: \+0 -100 nm²"):
            repair.changed("Metal4", db.Region(db.Box(0, 0, 10, 10)), db.Region())
        # The right area of Metal4 gained, but one bridge lies away from its jumper.
        x1, y, x2 = next(iter(repair.JUMPERS.values()))
        bridge = db.Region(db.Box(x1 // 2 - 140, y // 2 - 190, x2 // 2 + 140, y // 2 + 190))
        away = db.Region(db.Box(400000, 4000000, 401600, 4000304))
        self.assertEqual(bridge.area(), away.area())
        with self.assertRaisesRegex(ValueError, "away from the jumpers, the drops and the run move"):
            repair.changed("Metal4", old["Metal4"], new["Metal4"] - bridge + away)
        # A drop drawn within one wire spacing of a Metal4 strap under the trunk.
        strap = db.Region(db.Box(1080440 // 2 - 500, 3787200 // 2 - 400, 1080440 // 2 - 300, 3787200 // 2 + 400))
        with self.assertRaisesRegex(ValueError, "The repair drew Metal4 within one wire spacing of the metal"):
            repair.changed("Metal4", old["Metal4"] + strap, new["Metal4"] + strap)
        cut = db.Region(db.Box(1080440 // 2 + 300, 3787200 // 2 - 20, 1080440 // 2 + 320, 3787200 // 2 + 20))
        with self.assertRaisesRegex(ValueError, "The repair drew Via4 within one wire spacing"):
            repair.changed("Via4", old["Via4"] + cut, new["Via4"] + cut)

    def test_refuses_a_parent_other_than_the_decoder_routed_carrier(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "parent.def").write_text("DESIGN chip_top ;\n")
            (root / "parent.gds").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "Stale parent DEF: not the committed parent stage"):
                repair.build(root / "parent.def", root / "parent.gds", root, root / "tech.lyt", root / "out")
            self.assertFalse((root / "out").exists())
            record = root / "record.json"
            record.write_text(json.dumps({"def_sha256": digest(root / "parent.def"), "gds_sha256": "0" * 64}))
            with self.assertRaisesRegex(ValueError, "Stale parent GDS: not the committed parent stage"):
                repair.build(root / "parent.def", root / "parent.gds", root, root / "tech.lyt", root / "out",
                             record=record)
            self.assertFalse((root / "out").exists())


class StreamTests(unittest.TestCase):
    def test_puts_the_repaired_masks_into_the_stream_and_reads_it_back(self):
        import klayout.db as db
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parent, before = carrier(root, repaired=False)
            _, after = carrier(root, repaired=True)
            layout = repair.stream(parent)
            added, removed = repair.install(layout, before, after, root / "out.gds")
            for layer in CHANGED:
                self.assertEqual((added[layer], removed[layer]), repair.totals()[layer], layer)
            saved = repair.stream(root / "out.gds")
            for layer, mask in after.items():
                self.assertTrue((db.Region(saved.top_cell().shapes(saved.layer(STACK[layer], 0)))
                                 ^ mask.transformed(db.ICplxTrans(0.5))).is_empty(), layer)
            # The same inputs give the same bytes: the writer keeps no timestamp.
            again = repair.stream(parent)
            repair.install(again, before, after, root / "again.gds")
            self.assertEqual(digest(root / "out.gds"), digest(root / "again.gds"))

    def test_refuses_a_stream_which_is_not_the_parent_of_the_masks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, before = carrier(root, repaired=False)
            repaired, after = carrier(root, repaired=True)
            with self.assertRaisesRegex(ValueError, "Parent DEF and GDS disagree on Metal3"):
                repair.install(repair.stream(repaired), before, after, root / "out.gds")
            self.assertFalse((root / "out.gds").exists())

    def test_refuses_a_new_jumper_inside_a_metal4_blockage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parent, before = carrier(root, repaired=False)
            x, y, _ = repair.JUMPERS["bank_enable[17]"]
            parent_def = root / "parent.def"
            # The blockage covers 1,000 by 400 DEF units of the new bridge.
            parent_def.write_text(f"BLOCKAGES 1 ;\n- LAYER Metal4\n"
                                  f"  RECT ( {x} {y - 200} ) ( {x + 1000} {y + 200} ) ;\n"
                                  "END BLOCKAGES\n" + definition())
            with mock.patch.object(repair.carrier_repair, "route_masks", side_effect=[before, shapes(True)]):
                with self.assertRaisesRegex(ValueError, r"inside a routing blockage: .*'Metal4': 400000\b"):
                    repair.stream_repair(parent_def, parent, root, root / "tech.lyt", root)

    def test_parses_the_saved_stream_once_and_hands_it_to_the_hierarchy_check(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parent, before = carrier(root, repaired=False)
            after = shapes(True)
            parent_def = root / "parent.def"
            # The stage reads the DEF's routing blockages: none, so no added metal lies in one.
            parent_def.write_text("BLOCKAGES 0 ;\nEND BLOCKAGES\n" + definition())
            read = repair.stream
            reads = []

            def reader(path):
                reads.append(Path(path).name)
                return read(path)

            with mock.patch.object(repair, "stream", side_effect=reader), \
                    mock.patch.object(repair.carrier_repair, "stream", side_effect=reader), \
                    mock.patch.object(repair.carrier_repair, "route_masks", side_effect=[before, after]):
                built = repair.stream_repair(parent_def, parent, root, root / "tech.lyt", root)
            self.assertEqual(reads.count("candidate.gds"), 1)
            # The record names the streams on disk, the same bytes the two-value installer writes.
            self.assertEqual((built["gds_sha256"], built["def_sha256"]),
                             (digest(root / "candidate.gds"), digest(root / "candidate.def")))
            repair.install(read(parent), before, after, root / "again.gds")
            self.assertEqual(digest(root / "again.gds"), built["gds_sha256"])
            # The fixture leaves its empty route layers out of both streams. The readback kept them
            # out, so the hierarchy check found the parent's table where a lookup that creates
            # the layer does not.
            saved = read(root / "candidate.gds")
            self.assertIsNone(saved.find_layer(STACK["Metal1"], 0))
            pristine = read(parent)
            self.assertEqual(changes(pristine, saved),
                             sorted({("chip_top", layer) for layer in repair.MASKS}))
            saved.layer(STACK["Metal1"], 0)
            with self.assertRaisesRegex(ValueError, "The saved stream does not hold the parent's layer table"):
                changes(pristine, saved)


def replay(root, worst=12):
    """A replay directory whose every result names its two small stand-in streams."""
    out = root / "out"
    out.mkdir(exist_ok=True)
    (out / "candidate.gds").write_bytes(b"repaired")
    (out / "candidate.def").write_bytes(b"repaired def")
    (root / "parent.gds").write_bytes(b"parent")
    new, old = digest(out / "candidate.gds"), digest(root / "parent.gds")
    marked = dict(PARENT["native_drc"]["antenna"]["routed"]["markers"])
    antenna_rules = [*marked, *[f"ANT.f{n}" for n in range(carrier_record.ANTENNA - len(marked))]]
    rules = [f"ANT.16_{kind}_ANT.{level}" for kind in ("i", "ii") for level in range(2, 7)]
    files = {
        "build.json": {"parent_gds_sha256": old, "gds_sha256": new, "parent_def_sha256": "1" * 64,
                       "def_sha256": digest(out / "candidate.def"),
                       "jumpers": {net: list(wire) for net, wire in repair.JUMPERS.items()},
                       "drops": {net: "stand-in" for net in repair.RUNS}, "run_move": "stand-in"},
        "interfaces.json": {"gds_sha256": new, "signal_nets_physically_connected": repair.FIXED},
        "antenna-read.json": {"gds_sha256": new, "markers": {}, "locations": []},
        "ratios.json": {"gds_sha256": new, "limit": 400,
                        "rules": {rule: {"largest": [{"ratio": 300.0 + n} for n in range(worst)]} for rule in rules}},
        "ratios-parent.json": {"gds_sha256": old, "limit": 400,
                               "rules": {rule: {"largest": [{"ratio": 300.0 + n} for n in range(worst)]}
                                         for rule in rules}},
    }
    for name, content in files.items():
        (out / {"ratios_parent": "ratios-parent.json", "antenna_read": "antenna-read.json"}.get(name, name)).write_text(
            json.dumps(content))
    report(out / "parent/antenna.lyrdb", antenna_rules, [rule for rule, n in marked.items() for _ in range(n)])
    report(out / "parent/dummy.lyrdb", DUMMY_RULES)
    report(out / "antenna.lyrdb", antenna_rules)
    report(out / "dummy.lyrdb", DUMMY_RULES)
    report(out / "metal-via.lyrdb", METAL_RULES)
    return out, files


class RecordTests(unittest.TestCase):
    def record(self, root, tune=None, **changes):
        out, files = replay(root)
        if tune is not None:
            tune(out)
        names = {"ratios": "ratios.json", "ratios_parent": "ratios-parent.json", "antenna_read": "antenna-read.json"}
        for name, value in changes.items():
            files[name] = value
            (out / names[name]).write_text(json.dumps(value))
        return repair.record(
            out, out / "interfaces.json", out / "metal-via.lyrdb", out / "antenna.lyrdb",
            out / "antenna-read.json", root / "parent.gds", out / "parent/antenna.lyrdb",
            out / "dummy.lyrdb", out / "parent/dummy.lyrdb", out / "ratios.json",
            out / "ratios-parent.json", "KLayout 0.30.12", "gf180mcuD"), out

    def test_keeps_the_decks_and_both_surveys(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            found, _ = self.record(root)
            self.assertEqual(found["schema"], repair.SCHEMA)
            self.assertEqual(found["jumpers"], {net: list(wire) for net, wire in repair.JUMPERS.items()})
            self.assertEqual(sorted(found["drops"]), sorted(repair.RUNS))
            self.assertEqual(found["native_drc"]["antenna"]["repaired"]["markers"], {})
            self.assertEqual(found["native_drc"]["antenna"]["parent"]["markers"],
                             PARENT["native_drc"]["antenna"]["routed"]["markers"])
            self.assertEqual(found["native_drc"]["antenna"]["parent"]["nets"],
                             PARENT["native_drc"]["antenna"]["routed"]["nets"])
            self.assertEqual(found["native_drc"]["metal_and_via"]["markers"], {})
            self.assertEqual(found["native_drc"]["dummy_metal"]["repaired"]["categories"], 15)
            self.assertEqual(found["native_drc"]["dummy_metal"]["repaired"]["markers"], {})
            self.assertEqual(found["ratio_survey"]["largest_per_rule"], 12)
            twelve = [{"ratio": 300.0 + n} for n in range(12)]
            self.assertEqual(found["ratio_survey"]["parent"]["ANT.16_i_ANT.4"], twelve)
            self.assertEqual(found["ratio_survey"]["repaired"]["ANT.16_ii_ANT.6"], twelve)
            self.assertEqual(found["physical_interfaces"]["signal_nets_physically_connected"], repair.FIXED)

    def test_refuses_a_result_which_describes_another_stream_or_a_dirty_deck(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError,
                                       "The stage directory does not hold the streams of its build record"):
                self.record(root, lambda out: (out / "candidate.gds").write_bytes(b"another stream"))
            def few(out):
                (out / "interfaces.json").write_text(json.dumps(
                    {"gds_sha256": digest(out / "candidate.gds"),
                     "signal_nets_physically_connected": repair.FIXED - 1}))
            with self.assertRaisesRegex(
                    ValueError, f"The probe connects {repair.FIXED - 1} of the {repair.FIXED} fixed nets"):
                self.record(root, few)
            with self.assertRaisesRegex(ValueError, "The ratio survey describes another stream or limit"):
                self.record(root, ratios={"gds_sha256": "0" * 64, "limit": 400, "rules": {}})
            rules = [f"ANT.16_{kind}_ANT.{level}" for kind in ("i", "ii") for level in range(2, 7)]
            short = {"gds_sha256": digest(root / "parent.gds"), "limit": 400,
                     "rules": {rule: {"largest": [{"ratio": 300.0 + n} for n in range(12)]} for rule in rules}}
            short["rules"][rules[0]]["largest"] = short["rules"][rules[0]]["largest"][:11]
            with self.assertRaisesRegex(ValueError, "The survey keeps 12 ratios under each of its ten rules"):
                self.record(root, ratios_parent=short)
            with self.assertRaisesRegex(ValueError, "Expected the ten metal perimeter rules"):
                self.record(root, ratios_parent={**short, "rules": {}})
            with self.assertRaisesRegex(ValueError, "The parent's antenna deck no longer reports"):
                self.record(root, lambda out: report(out / "parent/antenna.lyrdb", ANTENNA_RULES, [RULE]))
            with self.assertRaisesRegex(ValueError, "The antenna reader describes another stream or report"):
                self.record(root, antenna_read={"gds_sha256": "0" * 64, "markers": {}, "locations": []})

    def test_refuses_a_marker_on_the_metal_via_antenna_or_dummy_decks(self):
        for name, rules, marker, message in (
            ("metal-via", METAL_RULES, "M4.2a", r"The native metal and via decks report \{'M4.2a': 1\}"),
            ("antenna", ANTENNA_RULES, RULE, r"The native antenna deck reports \{'ANT.16_i_ANT.4': 1\}"),
            ("dummy", DUMMY_RULES, "DM4.3", r"The native dummy metal deck reports \{'DM4.3': 1\}"),
            ("parent/dummy", DUMMY_RULES, "DM4.3", "The parent's dummy metal deck no longer reports"),
        ):
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                with self.assertRaisesRegex(ValueError, message):
                    self.record(root, lambda out, name=name, rules=rules, marker=marker: report(
                        out / f"{name}.lyrdb", rules, [marker]))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "Expected the 15-rule dummy metal deck on both streams"):
                self.record(root, lambda out: report(out / "parent/dummy.lyrdb", DUMMY_RULES[:14]))

    def test_refuses_a_parent_deck_read_on_another_stream(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            out, _ = replay(root)
            (root / "another.gds").write_bytes(b"another stream")
            with self.assertRaisesRegex(ValueError,
                                        "The parent's antenna report was not read on the decoder-routed carrier"):
                repair.record(out, out / "interfaces.json", out / "metal-via.lyrdb", out / "antenna.lyrdb",
                              out / "antenna-read.json", root / "another.gds", out / "parent/antenna.lyrdb",
                              out / "dummy.lyrdb", out / "parent/dummy.lyrdb", out / "ratios.json",
                              out / "ratios-parent.json", "KLayout 0.30.12", "gf180mcuD")

    def test_the_committed_record_names_the_stream_it_was_read_on(self):
        record = json.loads(RECORD.read_text())
        self.assertEqual(record["schema"], repair.SCHEMA)
        self.assertEqual(record["parent_gds_sha256"], PARENT["gds_sha256"])
        self.assertEqual(record["parent_def_sha256"], PARENT["def_sha256"])
        self.assertEqual(record["jumpers"], {net: list(wire) for net, wire in repair.JUMPERS.items()})
        for net, ((west, y, east), drops) in repair.RUNS.items():
            self.assertEqual(record["drops"][net], {"run_um": [west / 2000, y / 2000, east / 2000],
                                                    "via4_um": [[low / 2000, high / 2000] for low, high in drops]})
        self.assertEqual(record["run_move"], {"net": NET, "x_um": X / 2000, "metal4_kept_to_um": KEEP / 2000,
                                              "metal3_from_um": KEEP / 2000, "metal3_to_um": SPLIT / 2000,
                                              "metal4_resumed_um": SPLIT / 2000})
        for layer, area in repair.totals().items():
            self.assertEqual((record["added_mask_area_nm2"][layer], record["removed_mask_area_nm2"][layer]),
                             area, layer)
        self.assertEqual(record["native_drc"]["metal_and_via"]["markers"], {})
        self.assertEqual(record["native_drc"]["antenna"]["repaired"]["markers"], {})
        self.assertEqual(record["native_drc"]["antenna"]["parent"]["markers"],
                         PARENT["native_drc"]["antenna"]["routed"]["markers"])
        self.assertEqual(record["native_drc"]["dummy_metal"]["repaired"]["markers"], {})
        # The deck measured thirteen nets of the twelve at or over 400 on the decoder-routed
        # carrier; the survey of the repaired stream finds no gate at or over it.
        limit = record["ratio_survey"]["limit"]
        above = [row for rule, rows in record["ratio_survey"]["parent"].items() for row in rows
                 if row["ratio"] >= limit]
        self.assertEqual(len(above), 13)
        for rule, rows in record["ratio_survey"]["repaired"].items():
            self.assertTrue(all(row["ratio"] < limit for row in rows), rule)


class StreamRebuildTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("DECODER_ANTENNA_PARENT"),
                         "set DECODER_ANTENNA_PARENT, CARRIER_LEFS and PDK_ROOT to rebuild the recorded stream")
    def test_build_reproduces_the_recorded_stream(self):
        parent = Path(os.environ["DECODER_ANTENNA_PARENT"])
        tech = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
        record = json.loads(RECORD.read_text())
        with tempfile.TemporaryDirectory() as directory:
            built = repair.build(parent / "candidate.def", parent / "candidate.gds",
                                 Path(os.environ["CARRIER_LEFS"]), tech, Path(directory) / "out")
            self.assertEqual(digest(Path(directory) / "out/candidate.gds"), record["gds_sha256"])
            self.assertEqual(digest(Path(directory) / "out/candidate.def"), record["def_sha256"])
        self.assertEqual(built["gds_sha256"], record["gds_sha256"])
        self.assertEqual(built["blockages"], record["blockages"])
        self.assertEqual(built["added_metal_inside_blockages"], record["added_metal_inside_blockages"])

    @unittest.skipUnless(os.environ.get("DECODER_ANTENNA_STREAM"),
                         "set DECODER_ANTENNA_STREAM and CARRIER_LEFS to probe the recorded stream")
    def test_probe_reads_the_stream_once_and_reports_the_recorded_interfaces(self):
        carrier = Path(os.environ["DECODER_ANTENNA_STREAM"])
        gds, routed = carrier / "candidate.gds", carrier / "candidate.def"
        record = json.loads(RECORD.read_text())
        env = {**os.environ, "PYTHONPATH": f"{ROOT}{os.pathsep}{ROOT / 'flow/shuttle-stream'}",
               "CRYO_EARLIER_SELECTION": "1"}
        with tempfile.TemporaryDirectory() as directory:
            here = Path(directory)
            probed = subprocess.run(
                [
                    sys.executable, str(ROOT / "verification/stream_reads.py"), str(here / "reads.json"),
                    str(ROOT / "flow/shuttle-stream/probe_carrier.py"), str(gds), str(routed),
                    os.environ["CARRIER_LEFS"], str(here / "interfaces.json"), "--placement-preview",
                ],
                capture_output=True, text=True, env=env, cwd=ROOT,
            )
            self.assertEqual(probed.returncode, 0, probed.stderr)
            self.assertEqual(json.loads((here / "reads.json").read_text()).count(str(gds)), 1)
            self.assertEqual(json.loads((here / "interfaces.json").read_text()),
                             record["physical_interfaces"])


if __name__ == "__main__":
    unittest.main()
