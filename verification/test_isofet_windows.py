"""Check the windows in the isolated-FET bank's Metal4 dummy, the drops of `F2_403` and the record of the repaired stream."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))
import carrier_record  # noqa: E402
import isofet_windows as repair  # noqa: E402
from assemble import STACK, digest  # noqa: E402
from prepare_carrier import section  # noqa: E402

CARRIER = ROOT / "flow/shuttle-stream/device-carrier"
RECORD = CARRIER / "isofet-windows.json"
PARENT = json.loads((CARRIER / "isofet-antenna.json").read_text())
X1, Y, X2 = repair.JUMPERS["F2_403"]
NET, WEST, RUN_Y, EAST = repair.RUN
LOW, HIGH = repair.DROPS[0]
# A stand-in for the stage's one net that carries both repairs: a Metal2 riser,
# the long Metal3 run the jumper cuts inside the bank, the riser the run ends
# on, and the Metal5 run the drops cut.
WIRE = f"NEW Metal3 ( 2880640 {Y} ) ( 2956800 * )"
RUN_WIRE = f"NEW Metal5 ( {WEST} {RUN_Y} ) ( {EAST} * )"
ENTRY = (
    f"F2_403 ( sw_bank_25 F2_403 ) ( dut_isofet_bank F2_403 ) + USE SIGNAL\n"
    f"      + FIXED Metal2 ( 2880640 {Y} ) ( * 6689760 )\n"
    f"      {WIRE}\n"
    f"      NEW Metal2 ( 2956800 {Y} ) ( * 6686400 )\n"
    f"      {RUN_WIRE}\n"
    f"      NEW Metal2 ( 2956800 6686400 ) Via2_VH"
)
DROPPED = repair.drop_lines()
LAYERS = ("Metal1", "Via1", "Metal2", "Via2", "Metal3", "Via3", "Metal4", "Via4", "Metal5")
REPAIRED = ("Metal3", "Via3", "Metal4", "Via4", "Metal5")
REPORT = "<report-database><categories>{categories}</categories><items>{items}</items></report-database>"
# The metal and via decks declare one category per rule, 52 between them.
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


def totals():
    """What the repair adds to and removes from every layer it touches, in nm² of mask."""
    drops = repair.drop_change()
    return {layer: tuple(a + b for a, b in zip(
        (n * len(repair.JUMPERS) for n in repair.JUMPER.get(layer, (0, 0))), drops.get(layer, (0, 0))))
        for layer in REPAIRED}


def definition():
    """A NETS section standing in for the jumpered carrier: one wire per jumper, the run the
    drops cut on its net, and a net the stage does not touch."""
    nets = {}
    for net, (x1, y, x2) in repair.JUMPERS.items():
        nets[net] = f"{net} ( a b ) + USE SIGNAL\n      + FIXED Metal3 ( {x1 - 8000} {y} ) ( {x2 + 8000} * )"
        if net == repair.RUN[0]:
            nets[net] += f"\n      {RUN_WIRE}"
    nets["F2_416"] = "F2_416 ( a b ) + USE SIGNAL\n      + FIXED Metal3 ( 10 10 ) ( 20 20 )"
    return "NETS %d ;\n%sEND NETS\n" % (len(nets), "".join(f"    - {entry} ;\n" for entry in nets.values()))


def shapes(jumper, dropped):
    """The stage's route masks in DEF units of 0.5 nm, before or after the repair."""
    import klayout.db as db
    drawn = {layer: db.Region() for layer in LAYERS}
    # Keep the layers the repair adds to present in the parent GDS, as they are on the carrier.
    for layer in ("Via3", "Via4", "Metal4"):
        drawn[layer].insert(db.Box(0, 0, 520, 520))
    for x1, y, x2 in repair.JUMPERS.values():
        if jumper:
            drawn["Metal3"] += db.Box(x1 - 8000, y - 280, x1 + 380, y + 280)
            drawn["Metal3"] += db.Box(x2 - 380, y - 280, x2 + 8000, y + 280)
            drawn["Via3"] += db.Box(x1 - 260, y - 260, x1 + 260, y + 260)
            drawn["Via3"] += db.Box(x2 - 260, y - 260, x2 + 260, y + 260)
            drawn["Metal4"] += db.Box(x1 - 280, y - 380, x2 + 280, y + 380)
        else:
            drawn["Metal3"] += db.Box(x1 - 8000, y - 280, x2 + 8000, y + 280)
    # A wire ends half its width beyond its last point, as the DEF draws it.
    width = repair.WIDTH["Metal5"]
    if not dropped:
        drawn["Metal5"] += db.Box(WEST - width, RUN_Y - width, EAST + width, RUN_Y + width)
    else:
        x = WEST
        for low, high in repair.DROPS:
            drawn["Metal5"] += db.Box(x - width, RUN_Y - width, low + width, RUN_Y + width)
            w = repair.WIDTH["Metal4"]
            drawn["Metal4"] += db.Box(low - w, RUN_Y - w, high + w, RUN_Y + w)
            for at in (low, high):
                drawn["Metal4"] += db.Box(at - 280, RUN_Y - 380, at + 280, RUN_Y + 380)
                drawn["Via4"] += db.Box(at - 260, RUN_Y - 260, at + 260, RUN_Y + 260)
            x = high
        drawn["Metal5"] += db.Box(x - width, RUN_Y - width, EAST + width, RUN_Y + width)
    return drawn


def carrier(root, jumper, dropped, dummy):
    """A one-cell stand-in for the carrier under the bank's hierarchy of cells.

    Returns the stream and its route masks in DEF units of 0.5 nm. The bank's
    fill cell covers the jumpers with dummy Metal4 when `dummy` is set."""
    import klayout.db as db
    drawn = shapes(jumper, dropped)
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("chip_top")
    for layer, region in drawn.items():
        top.shapes(layout.layer(STACK[layer], 0)).insert(region.transformed(db.ICplxTrans(0.5)))
    bank = layout.create_cell(repair.BANK)
    source = layout.create_cell(repair.SOURCE)
    fill = layout.create_cell(repair.FILL)
    if dummy:
        fill.shapes(layout.layer(46, 4)).insert(db.Box(-13800, -13800, 106800, 65709))
    source.insert(db.CellInstArray(fill.cell_index(), db.Trans(0, 0)))
    bank.insert(db.CellInstArray(source.cell_index(), db.Trans(13800, 13800)))
    top.insert(db.CellInstArray(bank.cell_index(), db.Trans(1370000, 3310000)))
    path = root / f"carrier-{jumper}-{dropped}-{dummy}.gds"
    layout.write(str(path))
    return path, drawn


class RepairTests(unittest.TestCase):
    def test_cuts_the_run_inside_the_bank_and_carries_it_over_on_metal4(self):
        lines = [line.strip() for line in repair.jumper(ENTRY, (X1, Y, X2)).splitlines()]
        self.assertEqual(lines[2:7], [
            f"NEW Metal3 ( 2880640 {Y} ) ( {X1} * )",
            f"NEW Metal3 ( {X1} {Y} ) Via3_HV",
            f"NEW Metal4 ( {X1} {Y} ) RECT ( -280 -380 2280 380 )",
            f"NEW Metal3 ( {X2} {Y} ) Via3_HV",
            f"NEW Metal3 ( {X2} {Y} ) ( 2956800 * )",
        ])
        # Every jumper lies inside the bank.
        for net, (x1, y, x2) in repair.JUMPERS.items():
            self.assertTrue(1370.0 < x1 / 2000 < x2 / 2000 < 1491.8 and 3310.0 < y / 2000 < 3400.89, net)

    def test_drops_the_run_to_metal4_between_its_vias(self):
        lines = [line.strip() for line in repair.detoured(ENTRY).splitlines()]
        self.assertEqual(lines[4:4 + len(DROPPED)], DROPPED)
        self.assertEqual(lines[1:4] + lines[4 + len(DROPPED):],
                         [line.strip() for line in ENTRY.splitlines()[1:4] + ENTRY.splitlines()[5:]])
        # Each drop lies within the run, apart from its neighbours and west of the bank.
        self.assertEqual(len(repair.DROPS), 4)
        self.assertTrue(all(WEST < low < high < EAST for low, high in repair.DROPS))
        self.assertTrue(all(a[1] < b[0] for a, b in zip(repair.DROPS, repair.DROPS[1:])))
        self.assertLess(repair.DROPS[-1][1] / 2000, 1370.0)

    def test_empty_drop_table_keeps_the_wire_and_all_mask_areas(self):
        self.assertEqual(repair.drop_lines(drops=[]), [RUN_WIRE])
        self.assertEqual(repair.detoured(ENTRY, drops=[]), ENTRY)
        self.assertEqual(repair.drop_change([]), {"Metal4": (0, 0), "Via4": (0, 0), "Metal5": (0, 0)})

    def test_refuses_a_route_without_the_run_or_already_repaired(self):
        wire = (X1, Y, X2)
        with self.assertRaisesRegex(ValueError, "already carries a jumper"):
            repair.jumper(repair.jumper(ENTRY, wire), wire)
        with self.assertRaisesRegex(ValueError, "Missing the Metal5 run of F2_403 at y = 3302.1 µm"):
            repair.detoured(ENTRY.replace(RUN_WIRE, "NEW Metal5 ( 1179360 6604200 ) ( * 6656160 )"))
        with self.assertRaisesRegex(ValueError, "already drops to Metal4 at x = 840.36 µm"):
            repair.detoured(ENTRY + f"\n      NEW Metal4 ( {LOW} {RUN_Y} ) Via4_VH")
        with self.assertRaisesRegex(ValueError, "Missing the horizontal Metal3 wire at y = 3343.2 µm"):
            repair.jumper(ENTRY.replace(WIRE, "NEW Metal3 ( 2880640 6686400 ) ( * 6689760 )"), wire)
        # A run that ends under the second landing.
        with self.assertRaisesRegex(ValueError, "does not span the cut"):
            repair.jumper(ENTRY.replace("( 2956800 * )", "( 2885300 * )"), wire)
        with mock.patch.object(repair, "DROPS", [repair.DROPS[0], repair.DROPS[0], *repair.DROPS[2:]]):
            with self.assertRaisesRegex(ValueError, "A drop overlaps another or leaves the run"):
                repair.drop_lines()

    def test_edits_only_the_fixed_routes_of_its_nets(self):
        text = definition()
        nets = section(text, "NETS")
        repaired = section(repair.repaired(text), "NETS")
        self.assertEqual(repaired["F2_416"], nets["F2_416"])
        for net, (x1, y, x2) in repair.JUMPERS.items():
            self.assertIn(f"NEW Metal4 ( {x1} {y} ) RECT ( -280 -380 2280 380 )", repaired[net])
        self.assertIn(f"NEW Metal4 ( {LOW} {RUN_Y} ) ( {HIGH} * )", repaired[repair.RUN[0]])
        with self.assertRaisesRegex(ValueError, "No fixed route on F2_403"):
            repair.repaired(text.replace(nets["F2_403"], nets["F2_403"].replace("+ FIXED", "+ ROUTED")))
        with self.assertRaisesRegex(ValueError, "Missing the Metal5 run of F2_403"):
            repair.repaired(text.replace(f"\n      {RUN_WIRE}", ""))

    def test_refuses_a_mask_change_other_than_the_jumpers_and_the_drops(self):
        import klayout.db as db
        old = {layer: region.transformed(db.ICplxTrans(0.5)) for layer, region in shapes(False, False).items()}
        new = {layer: region.transformed(db.ICplxTrans(0.5)) for layer, region in shapes(True, True).items()}
        for layer in REPAIRED:
            self.assertEqual(repair.changed(layer, old[layer], new[layer]), totals()[layer], layer)
        self.assertEqual(repair.changed("Metal2", db.Region(), db.Region()), (0, 0))
        with self.assertRaisesRegex(ValueError, r"Unexpected change of Metal4: \+0 -100 nm²"):
            repair.changed("Metal4", db.Region(db.Box(0, 0, 10, 10)), db.Region())
        # The right area of Metal3 lost, but away from the jumpers.
        away = sum((db.Region(db.Box(400000 + n * 2000, 4000000, 400620 + n * 2000, 4000280))
                    for n in range(4)), db.Region())
        with self.assertRaisesRegex(ValueError, "The repair changed Metal3 away from the jumpers and the drops"):
            repair.changed("Metal3", away, db.Region())
        # A drop drawn within one wire spacing of the supply strap under the run.
        strap = db.Region(db.Box(LOW // 2 - 500, RUN_Y // 2 - 400, LOW // 2 - 300, RUN_Y // 2 + 400))
        with self.assertRaisesRegex(ValueError, "The repair drew Metal4 within one wire spacing of the metal"):
            repair.changed("Metal4", old["Metal4"] + strap, new["Metal4"] + strap)

    def test_refuses_a_parent_other_than_the_jumpered_carrier(self):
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
    def test_cuts_the_windows_into_the_dummy_and_reads_the_stream_back(self):
        import klayout.db as db
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parent, before = carrier(root, jumper=False, dropped=False, dummy=True)
            _, after = carrier(root, jumper=True, dropped=True, dummy=False)
            layout = repair.stream(parent)
            old, new, to_fill = repair.cut_windows(layout)
            # A window is the bridge and 2 µm around it, and nothing else leaves the dummy.
            self.assertEqual(int((old - new).area()), 4 * 5560 * 4760)
            self.assertTrue((old - new - sum((repair.keepout(wire).transformed(to_fill.inverted())
                                              for wire in repair.JUMPERS.values()), db.Region())).is_empty())
            added, removed = repair.install(layout, before, after, root / "out.gds")
            for layer in REPAIRED:
                self.assertEqual((added[layer], removed[layer]), totals()[layer], layer)
            saved = repair.stream(root / "out.gds")
            for layer, mask in after.items():
                self.assertTrue((db.Region(saved.top_cell().shapes(saved.layer(STACK[layer], 0)))
                                 ^ mask.transformed(db.ICplxTrans(0.5))).is_empty(), layer)
            self.assertTrue((db.Region(saved.cell(repair.FILL).shapes(saved.layer(46, 4))) ^ new).is_empty())
            # The dummy that remains keeps 2 µm from every bridge, on the stream's own grid.
            # `to_fill` takes fill-cell coordinates to the stream's, where the bridges are.
            for wire in repair.JUMPERS.values():
                self.assertFalse((old.transformed(to_fill).sized(2000)
                                  & db.Region(repair.bridge(wire))).is_empty())
                self.assertTrue((new.transformed(to_fill).sized(2000)
                                 & db.Region(repair.bridge(wire))).is_empty())
            # The same inputs give the same bytes: the writer keeps no timestamp.
            again = repair.stream(parent)
            repair.cut_windows(again)
            repair.install(again, before, after, root / "again.gds")
            self.assertEqual(digest(root / "out.gds"), digest(root / "again.gds"))

    def test_refuses_a_stream_which_is_not_the_parent_of_the_masks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, before = carrier(root, jumper=False, dropped=False, dummy=False)
            repaired, after = carrier(root, jumper=True, dropped=True, dummy=False)
            with self.assertRaisesRegex(ValueError, "Parent DEF and GDS disagree on Metal3"):
                repair.install(repair.stream(repaired), before, after, root / "out.gds")
            self.assertFalse((root / "out.gds").exists())

    def test_parses_the_saved_stream_once_and_hands_it_to_the_hierarchy_check(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parent, before = carrier(root, jumper=False, dropped=False, dummy=True)
            _, after = carrier(root, jumper=True, dropped=True, dummy=False)
            parent_def = root / "parent.def"
            parent_def.write_text(definition())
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
            # The record names the streams on disk, the same bytes the cut and the two-value
            # installer write on a stream read afresh.
            self.assertEqual((built["gds_sha256"], built["def_sha256"]),
                             (digest(root / "candidate.gds"), digest(root / "candidate.def")))
            again = read(parent)
            repair.cut_windows(again)
            repair.install(again, before, after, root / "again.gds")
            self.assertEqual(digest(root / "again.gds"), built["gds_sha256"])
            # Both streams leave their empty route layers out, and the readback kept them out of
            # the saved one: the hierarchy check found the parent's table.
            self.assertIsNone(read(root / "candidate.gds").find_layer(STACK["Metal1"], 0))


def replay(root):
    """A replay directory whose every result names its two small stand-in streams."""
    out = root / "out"
    out.mkdir(exist_ok=True)
    (out / "candidate.gds").write_bytes(b"repaired")
    (out / "candidate.def").write_bytes(b"repaired def")
    (root / "parent.gds").write_bytes(b"parent")
    new, old = digest(out / "candidate.gds"), digest(root / "parent.gds")
    marked = dict(PARENT["native_drc"]["antenna"]["routed"]["markers"])
    antenna_rules = [*marked, *[f"ANT.f{n}" for n in range(carrier_record.ANTENNA - len(marked))]]
    files = {
        "build.json": {"parent_gds_sha256": old, "gds_sha256": new, "parent_def_sha256": "1" * 64,
                       "def_sha256": digest(out / "candidate.def"),
                       "jumpers": {net: list(wire) for net, wire in repair.JUMPERS.items()}},
        "interfaces.json": {"gds_sha256": new, "signal_nets_physically_connected": 492},
        "antenna-read.json": {"gds_sha256": new, "markers": {}, "locations": []},
        "ratios.json": {"gds_sha256": new, "limit": 400, "rules": {RULE: {"gates_in_box": [{"ratio": 1.0}]}}},
        "ratios-parent.json": {"gds_sha256": old, "limit": 400,
                               "rules": {RULE: {"gates_in_box": [{"ratio": 2.0}]}}},
    }
    for name, content in files.items():
        (out / name).write_text(json.dumps(content))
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
        for name, value in changes.items():
            files[name] = value
            (out / f"{name}.json").write_text(json.dumps(value))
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
            self.assertEqual(found["native_drc"]["antenna"]["repaired"]["markers"], {})
            self.assertEqual(found["native_drc"]["antenna"]["parent"]["markers"],
                             PARENT["native_drc"]["antenna"]["routed"]["markers"])
            self.assertEqual(found["native_drc"]["metal_and_via"]["markers"], {})
            self.assertEqual(found["native_drc"]["dummy_metal"]["repaired"]["categories"], 15)
            self.assertEqual(found["native_drc"]["dummy_metal"]["repaired"]["markers"], {})
            self.assertEqual(found["ratio_survey"]["parent"], {RULE: [{"ratio": 2.0}]})
            self.assertEqual(found["ratio_survey"]["repaired"], {RULE: [{"ratio": 1.0}]})
            self.assertEqual(found["physical_interfaces"]["signal_nets_physically_connected"], 492)

    def test_refuses_a_result_which_describes_another_stream_or_a_dirty_deck(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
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

    def test_refuses_a_marker_on_the_metal_via_antenna_or_dummy_decks(self):
        for name, rules, marker, message in (
            ("metal-via", METAL_RULES, "M4.2a", r"The native metal and via decks report \{'M4.2a': 1\}"),
            ("antenna", ANTENNA_RULES, RULE, r"The native antenna deck reports \{'ANT.16_i_ANT.4': 1\}"),
            ("dummy", DUMMY_RULES, "DM4.3", r"The native dummy metal deck reports \{'DM4.3': 1\}"),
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
            with self.assertRaisesRegex(ValueError, "The parent's antenna report was not read on the jumpered carrier"):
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
        self.assertEqual(record["drops"]["via4_um"], [[v / 2000 for v in drop] for drop in repair.DROPS])
        for layer, area in totals().items():
            self.assertEqual((record["added_mask_area_nm2"][layer], record["removed_mask_area_nm2"][layer]),
                             area, layer)
        self.assertEqual(record["native_drc"]["metal_and_via"]["markers"], {})
        self.assertEqual(record["native_drc"]["antenna"]["repaired"]["markers"], {})
        self.assertEqual(record["native_drc"]["antenna"]["parent"]["markers"],
                         PARENT["native_drc"]["antenna"]["routed"]["markers"])
        self.assertEqual(record["native_drc"]["dummy_metal"]["repaired"]["markers"], {})
        # Every gate of the bank reads below the limit of 400 under every rule of the
        # repaired stream. On the jumpered carrier four gates read above it at Metal3
        # and `F2_403` again at Metal5.
        limit = record["ratio_survey"]["limit"]
        above = [row for rule, rows in record["ratio_survey"]["parent"].items() for row in rows
                 if row["ratio"] >= limit]
        self.assertEqual(len(above), 5)
        for rule, rows in record["ratio_survey"]["repaired"].items():
            self.assertTrue(all(row["ratio"] < limit for row in rows), rule)

    @unittest.skipUnless(os.environ.get("ISOFET_WINDOWS_PARENT"),
                         "set ISOFET_WINDOWS_PARENT, CARRIER_LEFS and PDK_ROOT to rebuild the recorded stream")
    def test_build_reproduces_the_recorded_stream(self):
        parent = Path(os.environ["ISOFET_WINDOWS_PARENT"])
        tech = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
        record = json.loads(RECORD.read_text())
        with tempfile.TemporaryDirectory() as directory:
            built = repair.build(parent / "candidate.def", parent / "candidate.gds",
                                 Path(os.environ["CARRIER_LEFS"]), tech, Path(directory) / "out")
            self.assertEqual(digest(Path(directory) / "out/candidate.gds"), record["gds_sha256"])
            self.assertEqual(digest(Path(directory) / "out/candidate.def"), record["def_sha256"])
        self.assertEqual(built["gds_sha256"], record["gds_sha256"])


if __name__ == "__main__":
    unittest.main()
