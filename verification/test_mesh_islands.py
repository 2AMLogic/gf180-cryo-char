"""Check the fragment guards, the DEF and stream repair and the record of `mesh_islands.py`."""

import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))
import mesh_islands as repair  # noqa: E402
from assemble import STACK, digest  # noqa: E402
from layout.selection import landing  # noqa: E402

CARRIER = ROOT / "flow/shuttle-stream/device-carrier"
RECORD = CARRIER / "mesh-islands.json"
MANIFEST = CARRIER / "mesh-islands.artifacts.json"
PARENT = json.loads((CARRIER / "decoder-antenna.json").read_text())
INTERFACES = {key: value for key, value in PARENT["physical_interfaces"].items() if key != "gds_sha256"}
LAYERS = ("Metal1", "Via1", "Metal2", "Via2", "Metal3", "Via3", "Metal4", "Via4", "Metal5")
# The six stripes of the installed carrier, in DEF units of 0.5 nm, and legal ones beside them.
VDD = ["NEW Metal5 10000 + SHAPE STRIPE ( 3567920 %d ) ( 3568000 %d )" % (y, y) for y in (6464220, 6614220, 6764220)]
VSS = ["NEW Metal5 10000 + SHAPE STRIPE ( 3567920 %d ) ( 3568000 %d )" % (y, y) for y in (6476220, 6626220, 6776220)]
LEGAL = ["NEW Metal5 10000 + SHAPE STRIPE ( %d %d ) ( %d %d )" % ends for ends in (
    (2336000, 6464220, 3288000, 6464220), (3841080, 6464220, 3848000, 6464220), (4152800, 6476220, 4168000, 6476220))]
STRAP = "NEW Metal4 0 + SHAPE STRIPE ( 3615120 4216700 ) via4_5_10000_10000_4_4_1240_1240"
F1 = "+ ROUTED Metal5 10000 + SHAPE STRIPE ( 822800 6464220 ) ( 968000 6464220 )"
RECT = "+ RECT Metal3 ( 4183500 6843600 ) ( 4193600 6851600 )"
REPORT = "<report-database><categories>{categories}</categories><items>{items}</items></report-database>"
ITEM = "<item><category>{rule}</category><values><value>{value}</value></values></item>"
METAL_RULES = [f"M{n}" for n in range(repair.CATEGORIES)]
SLIVER = "NEW Metal5 10000 + SHAPE STRIPE ( 20000 12000 ) ( 20080 12000 )"


def definition(promote=False):
    """A SPECIALNETS section standing in for the carrier's: VDD and VSS with their fragments and
    legal stripes, and an analog bus the stage leaves alone. With `promote`, VSS opens on a fragment."""
    rails = {
        "VDD": [LEGAL[0], *VDD, LEGAL[1], STRAP],
        "VSS": [VSS[0].replace("NEW ", "+ ROUTED ", 1), *VSS[1:], LEGAL[2], RECT] if promote
        else [LEGAL[2], *VSS, RECT],
        "F1": [F1],
    }
    return "SPECIALNETS %d ;\n%sEND SPECIALNETS\n" % (len(rails), "".join(
        f"    - {rail} ( * {rail} ) + USE POWER\n      " + "\n      ".join(lines) + " ;\n"
        for rail, lines in rails.items()))


def stripe(line):
    """The box of one stripe line in DEF units of 0.5 nm, 5 µm across."""
    x, y, xx, yy = map(int, re.findall(r"\d+", line)[2:])
    return (min(x, xx), min(y, yy) - 5000, max(x, xx), max(y, yy) + 5000)


def boxes(lines):
    """The stream-nanometre boxes of the stripe lines, sorted."""
    return sorted([b.left, b.bottom, b.right, b.top] for b in map(repair.island_box, lines))


def masks(repaired):
    """The stage's route masks in DEF units of 0.5 nm, before or after the repair."""
    import klayout.db as db
    # A mark on every route layer, as the carrier's stream holds them all, and the rest far from it.
    drawn = {layer: db.Region(db.Box(9000000, 9000000, 9002000, 9002000)) for layer in LAYERS}
    drawn["Metal4"] += db.Box(3615120 - 620, 4216700 - 620, 3615120 + 620, 4216700 + 620)
    drawn["Metal3"] += db.Box(4183500, 6843600, 4193600, 6851600)
    for line in (*LEGAL, F1):
        drawn["Metal5"] += db.Box(*stripe(line))
    if not repaired:
        for line in (*VDD, *VSS):
            drawn["Metal5"] += db.Box(*stripe(line))
    return drawn


def carrier(root, repaired=False):
    """A one-cell stand-in for the carrier holding the stage's route masks."""
    import klayout.db as db
    drawn = masks(repaired)
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("chip_top")
    for layer, region in drawn.items():
        top.shapes(layout.layer(STACK[layer], 0)).insert(region.transformed(db.ICplxTrans(0.5)))
    path = root / f"carrier-{repaired}.gds"
    layout.write(str(path))
    return path, drawn


class FragmentTests(unittest.TestCase):
    def setUp(self):
        import klayout.db as db
        self.db = db
        self.layout = db.Layout()
        self.cell = self.layout.create_cell("chip_top")
        self.box = repair.island_box(SLIVER)
        self.metal = self.cell.shapes(self.layout.layer(*repair.METAL))
        self.metal.insert(self.box).set_property(1, "VSS")

    def test_removes_only_a_floating_fragment(self):
        db = self.db
        neighbor = db.Box(500, 100, 2000, 400)
        self.metal.insert(neighbor)
        repair.remove_floating(self.cell, self.box, "VSS")
        self.assertEqual([s.box for s in self.metal.each()], [neighbor])
        legal = "NEW Metal5 10000 + SHAPE STRIPE ( 20000 12000 ) ( 20880 12000 )"
        self.assertIsNone(repair.island_box(legal))
        self.assertIsNone(repair.island_box(legal.replace("Metal5", "Metal4")))

    def test_refuses_a_via_in_a_child_cell(self):
        db = self.db
        lower = self.layout.create_cell("child")
        lower.shapes(self.layout.layer(*repair.VIA4)).insert(db.Box(0, 0, 200, 200))
        self.cell.insert(db.CellInstArray(lower, db.Trans(self.box.left, self.box.bottom)))
        with self.assertRaisesRegex(ValueError, "touches"):
            repair.remove_floating(self.cell, self.box, "VSS")
        self.assertEqual(self.metal.size(), 1)

    def test_refuses_neighboring_metal_and_mislabelled_rails(self):
        db = self.db
        with self.assertRaisesRegex(ValueError, "different supply"):
            repair.remove_floating(self.cell, self.box, "VDD")
        self.metal.insert(db.Box(self.box.right, self.box.bottom, self.box.right + 400, self.box.top))
        with self.assertRaisesRegex(ValueError, "touches other drawn metal"):
            repair.remove_floating(self.cell, self.box, "VSS")
        self.assertEqual(self.metal.size(), 2)

    def test_refuses_a_label_or_dummy_metal_through_any_cell(self):
        db = self.db
        self.cell.shapes(self.layout.layer(*repair.LABEL)).insert(
            db.Text("VSS", self.box.left + 20, self.box.bottom + 20))
        with self.assertRaisesRegex(ValueError, "carries a label"):
            repair.remove_floating(self.cell, self.box, "VSS")
        for text in self.cell.shapes(self.layout.layer(*repair.LABEL)).each():
            text.delete()
        child = self.layout.create_cell("fill")
        child.shapes(self.layout.layer(*repair.DUMMY)).insert(db.Box(-100, 0, 200, 200))
        self.cell.insert(db.CellInstArray(child, db.Trans(self.box.left, self.box.bottom)))
        with self.assertRaisesRegex(ValueError, r"touches \(81, 4\)"):
            repair.remove_floating(self.cell, self.box, "VSS")
        self.assertEqual(self.metal.size(), 1)

    def test_refuses_a_stripe_without_one_matching_rectangle(self):
        db = self.db
        for n, copies in enumerate((0, 2)):
            cell = self.layout.create_cell(f"chip{n}")
            for _ in range(copies):
                cell.shapes(self.layout.layer(*repair.METAL)).insert(self.box)
            with self.assertRaisesRegex(ValueError, "no unique matching GDS rectangle"):
                repair.remove_floating(cell, self.box, "VSS")


class StripeTests(unittest.TestCase):
    def test_reads_the_six_stripes_of_the_carrier_and_nothing_legal(self):
        for lines in (VDD, VSS):
            for line in lines:
                y = int(re.findall(r"\d+", line)[3]) // 2
                box = repair.island_box(line)
                self.assertEqual((box.left, box.bottom, box.right, box.top),
                                 (1783960, y - 2500, 1784000, y + 2500), line)
        self.assertEqual(boxes((*VDD, *VSS)), [
            [1783960, bottom, 1784000, bottom + 5000]
            for bottom in (3229610, 3235610, 3304610, 3310610, 3379610, 3385610)])
        for line in (*LEGAL, STRAP, RECT):
            self.assertIsNone(repair.island_box(line), line)
        # The same sliver across the grid reads the same box in each direction.
        self.assertEqual((repair.island_box("NEW Metal5 10000 + SHAPE STRIPE ( 20000 20000 ) ( 20000 20080 )"),
                          repair.island_box("NEW Metal5 10000 + SHAPE STRIPE ( 20000 20080 ) ( 20000 20000 )")),
                         ((7500, 10000, 12500, 10040),) * 2)
        # One on the half-nanometre grid, which the stream cannot hold.
        with self.assertRaisesRegex(ValueError, "off the 1 nm GDS grid"):
            repair.island_box("NEW Metal5 10000 + SHAPE STRIPE ( 20001 20000 ) ( 20081 20000 )")

    def test_floor_is_metaltop_s_width(self):
        # A stripe is 5 µm across: MT.1 fails it from 0.44 µm down, where it still holds 2.2 µm²,
        # four times MT.4's area, and MT.4 fails it only below 0.1125 µm. The width reads both.
        self.assertEqual(repair.MIN_WIDTH_NM, round(1000 * landing.METALTOP_MIN_WIDTH_UM))
        self.assertIsNone(repair.island_box("NEW Metal5 10000 + SHAPE STRIPE ( 20000 20000 ) ( 20880 20000 )"))
        self.assertIsNotNone(repair.island_box("NEW Metal5 10000 + SHAPE STRIPE ( 20000 20000 ) ( 20878 20000 )"))
        self.assertGreater(5000 * 439, landing.METALTOP_MIN_AREA_UM2 * 1e6)
        self.assertLess(5000 * 40, landing.METALTOP_MIN_AREA_UM2 * 1e6)


class MeshTests(unittest.TestCase):
    def cell(self):
        """The carrier's top cell over a layout the test keeps alive."""
        import klayout.db as db
        self.layout = db.Layout()
        self.layout.dbu = 0.001
        top = self.layout.create_cell("chip_top")
        for line in (*VDD, *VSS):
            top.shapes(self.layout.layer(*repair.METAL)).insert(repair.island_box(line))
        for line in LEGAL:
            top.shapes(self.layout.layer(*repair.METAL)).insert(db.Box(*(value // 2 for value in stripe(line))))
        return top

    def test_takes_the_six_stripes_out_of_the_def_and_the_stream(self):
        text = definition()
        top = self.cell()
        after, removed = repair.clean_mesh(top, text)
        self.assertEqual(after, "".join(line + "\n" for line in text.splitlines() if line.strip() not in {*VDD, *VSS}))
        self.assertEqual(removed, {"VDD": boxes(VDD), "VSS": boxes(VSS)})
        self.assertEqual(len(removed["VDD"]) + len(removed["VSS"]), 6)
        self.assertEqual(top.shapes(top.layout().layer(*repair.METAL)).size(), len(LEGAL))

    def test_keeps_the_next_wire_of_a_rail_that_opened_on_a_fragment(self):
        after, _ = repair.clean_mesh(self.cell(), definition(promote=True))
        vss = [line.strip() for line in repair.section(after, "SPECIALNETS")["VSS"].splitlines()]
        self.assertEqual(vss[1:], [f"+ ROUTED{LEGAL[2][3:]}", RECT])
        self.assertEqual(sum(line.startswith("+ ROUTED ") for line in vss[1:]), 1)

    def test_leaves_a_def_without_a_fragment_and_refuses_one_it_cannot_rewrite(self):
        clean = definition().replace("\n      ".join(VDD), LEGAL[1]).replace("\n      ".join(VSS), LEGAL[0])
        top = self.cell()
        self.assertEqual(repair.clean_mesh(top, clean), (clean, {}))
        self.assertEqual(top.shapes(top.layout().layer(*repair.METAL)).size(), 9)
        padded = definition().replace("6851600 ) ;", "6851600 )  ;")
        with self.assertRaisesRegex(ValueError, "does not survive its own rewrite"):
            repair.clean_mesh(top, padded)

    def test_refuses_a_connected_stripe_before_the_first_cut(self):
        import klayout.db as db
        top = self.cell()
        box = repair.island_box(VDD[0])
        top.shapes(top.layout().layer(*repair.VIA4)).insert(
            db.Box(box.left, box.bottom, box.left + 200, box.bottom + 200))
        with self.assertRaisesRegex(ValueError, r"touches \(41, 0\)"):
            repair.clean_mesh(top, definition())
        self.assertEqual(top.shapes(top.layout().layer(*repair.METAL)).size(), 9)


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.parent, self.before = carrier(self.root)
        self.parent_def = self.root / "parent.def"
        self.parent_def.write_text(definition())
        self.record = self.root / "parent.json"
        self.record.write_text(json.dumps({"def_sha256": digest(self.parent_def), "gds_sha256": digest(self.parent)}))
        self.lefs, self.tech, self.out = self.root / "lefs", self.root / "tech.lyt", self.root / "out"

    def tearDown(self):
        self.directory.cleanup()

    def build(self, parent=None, record=None, **returns):
        with mock.patch.object(repair.carrier_repair, "read_masks", **returns):
            return repair.build(self.parent_def, parent or self.parent, self.lefs, self.tech, self.out,
                                record=record or self.record)

    def test_refuses_a_parent_other_than_the_decoder_antenna_carrier(self):
        with self.assertRaisesRegex(ValueError, "Stale parent DEF: not the committed parent stage"):
            repair.build(self.parent_def, self.parent, self.lefs, self.tech, self.out)
        self.assertFalse(self.out.exists())
        self.parent_def.write_text(definition() + "DESIGN chip_top ;\n")
        with self.assertRaisesRegex(ValueError, "Stale parent DEF"):
            self.build()
        self.parent_def.write_text(definition())
        (self.root / "other.gds").write_bytes(b"another stream")
        with self.assertRaisesRegex(ValueError, "Stale parent GDS"):
            self.build(parent=self.root / "other.gds")
        self.assertFalse(self.out.exists())

    def test_removes_the_fragments_from_both_and_reads_the_pair_back(self):
        import klayout.db as db
        built = self.build(return_value=(masks(False), masks(True)))
        self.assertEqual((digest(self.out / "candidate.def"), digest(self.out / "candidate.gds")),
                         (built["def_sha256"], built["gds_sha256"]))
        self.assertEqual((self.out / "candidate.def").read_text(),
                         "".join(line + "\n" for line in definition().splitlines()
                                 if line.strip() not in {*VDD, *VSS}))
        self.assertEqual((built["parent_def_sha256"], built["parent_gds_sha256"]),
                         (digest(self.parent_def), digest(self.parent)))
        self.assertEqual(built["removed_boxes_nm"], {"VDD": boxes(VDD), "VSS": boxes(VSS)})
        self.assertEqual(built["removed_area_nm2"], {"VDD": 600000.0, "VSS": 600000.0})
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["candidate.def", "candidate.gds"])
        saved = repair.stream(self.out / "candidate.gds")
        metal = saved.top_cell().shapes(saved.layer(*repair.METAL))
        # The three legal stripes, the bus and the mark, and nothing of the fragments.
        self.assertEqual(metal.size(), len(LEGAL) + 2)
        self.assertTrue((db.Region(metal) ^ masks(True)["Metal5"].transformed(db.ICplxTrans(0.5))).is_empty())
        for line in (*LEGAL, F1):
            x1, y1, x2, y2 = stripe(line)
            self.assertIsNotNone(repair.metal_fragment(saved.top_cell(), db.Box(x1 // 2, y1 // 2, x2 // 2, y2 // 2)))
        for line in (*VDD, *VSS):
            x1, y1, x2, y2 = stripe(line)
            with self.assertRaisesRegex(ValueError, "no unique matching GDS rectangle"):
                repair.metal_fragment(saved.top_cell(), db.Box(x1 // 2, y1 // 2, x2 // 2, y2 // 2))
        # The same inputs give the same bytes: the writer keeps no timestamp.
        self.build(return_value=(masks(False), masks(True)))
        self.assertEqual((digest(self.out / "candidate.def"), digest(self.out / "candidate.gds")),
                         (built["def_sha256"], built["gds_sha256"]))

    def test_refuses_masks_that_differ_from_the_parent_beyond_the_fragments(self):
        import klayout.db as db
        after = masks(True)
        after["Metal5"] += db.Box(5000000, 5000000, 5002000, 5004000)
        with self.assertRaisesRegex(ValueError, "Metal5 differs from its parent beyond the fragments"):
            self.build(return_value=(masks(False), after))
        after = masks(True)
        after["Via4"] += db.Box(5000000, 5000000, 5002000, 5004000)
        with self.assertRaisesRegex(ValueError, "The repaired DEF changed Via4"):
            self.build(return_value=(masks(False), after))
        self.assertFalse((self.out / "candidate.gds").exists())

    def test_refuses_a_pair_that_disagrees_or_a_stream_changed_elsewhere(self):
        import klayout.db as db
        extra = db.Box(5000000, 5000000, 5002000, 5004000)
        tampered = repair.stream(self.parent)
        tampered.top_cell().shapes(tampered.layer(*repair.METAL)).insert(extra)
        path = self.root / "tampered.gds"
        repair.write_gds(tampered, path, cell=tampered.top_cell())
        named = self.root / "tampered.json"
        named.write_text(json.dumps({"def_sha256": digest(self.parent_def), "gds_sha256": digest(path)}))
        with self.assertRaisesRegex(ValueError, "Parent DEF and GDS disagree on Metal5"):
            self.build(parent=path, record=named, return_value=(masks(False), masks(True)))
        parent = repair.stream(self.parent)
        for layer, message in ((STACK["Metal4"], "differs from its parent beyond"),
                               (STACK["Metal5"], "Repaired DEF and saved GDS disagree on Metal5")):
            elsewhere = repair.stream(self.parent)
            elsewhere.top_cell().shapes(elsewhere.layer(layer, 0)).insert(extra)
            with mock.patch.object(repair.carrier_repair, "read_masks", return_value=(
                    masks(False), masks(True))), mock.patch.object(
                    repair, "stream", side_effect=[repair.stream(self.parent), parent, elsewhere]):
                with self.assertRaisesRegex(ValueError, message):
                    repair.build(self.parent_def, self.parent, self.lefs, self.tech, self.out, record=self.record)
        self.assertFalse((self.out / "candidate.gds").exists())


def polygon(box):
    left, bottom, right, top = (value / 1000 for value in box)
    return "polygon: (%s,%s;%s,%s;%s,%s;%s,%s)" % (left, bottom, left, top, right, top, right, bottom)


def report(path, rules, items=()):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(REPORT.format(
        categories="".join(f"<category><name>{rule}</name></category>" for rule in rules),
        items="".join(ITEM.format(rule=rule, value=value) for rule, value in items)))


def replay(root, fragments=True):
    """A replay directory whose every result names its two small stand-in streams."""
    out = root / "out"
    out.mkdir(exist_ok=True)
    (out / "candidate.gds").write_bytes(b"repaired")
    (out / "candidate.def").write_bytes(b"repaired def")
    (root / "parent.gds").write_bytes(b"parent")
    new, old = digest(out / "candidate.gds"), digest(root / "parent.gds")
    removed = {"VDD": [[1783960, y, 1784000, y + 5000] for y in (3229610, 3304610, 3379610)],
               "VSS": [[1783960, y, 1784000, y + 5000] for y in (3235610, 3310610, 3385610)]}
    files = {
        "build.json": {"parent_gds_sha256": old, "gds_sha256": new, "parent_def_sha256": "1" * 64,
                       "def_sha256": digest(out / "candidate.def"), "def_units": "0.5 nm",
                       "removed_boxes_nm": removed, "removed_area_nm2": {"VDD": 600000.0, "VSS": 600000.0}},
        "interfaces.json": {"gds_sha256": new, **INTERFACES},
    }
    for name, content in files.items():
        (out / name).write_text(json.dumps(content))
    items = [(rule, polygon(box)) for box in removed["VDD"] + removed["VSS"] for rule in repair.ISLAND_RULES]
    report(out / "parent/metaltop.lyrdb", repair.RULES, items if fragments else [])
    report(out / "metaltop.lyrdb", repair.RULES)
    report(out / "metal-via.lyrdb", METAL_RULES)
    return out, files


class RecordTests(unittest.TestCase):
    def record(self, root, tune=None, fragments=True, **changes):
        out, files = replay(root, fragments)
        if tune is not None:
            tune(out)
        for name, value in changes.items():
            (out / {"interfaces": "interfaces.json"}.get(name, name)).write_text(json.dumps(value))
        return repair.record(out, root / "parent.gds", out / "interfaces.json", out / "metaltop.lyrdb",
                             out / "parent/metaltop.lyrdb", out / "metal-via.lyrdb",
                             "KLayout 0.30.12", "gf180mcuD"), out

    def changed(self, key, value):
        def tune(out):
            probe = json.loads((out / "interfaces.json").read_text())
            probe[key] = value(probe[key])
            (out / "interfaces.json").write_text(json.dumps(probe))
        return tune

    def test_keeps_the_decks_and_the_probe(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            found, out = self.record(root)
            self.assertEqual(found["schema"], repair.SCHEMA)
            self.assertEqual(found["gds_sha256"], digest(out / "candidate.gds"))
            self.assertEqual(len(found["removed_boxes_nm"]["VDD"]), 3)
            parent = found["native_drc"]["metaltop"]["parent"]
            self.assertEqual((parent["gds_sha256"], parent["categories"], parent["markers"]),
                             (digest(root / "parent.gds"), 4, {"MT.1": 6, "MT.4": 6}))
            self.assertEqual({tuple(item["box_nm"]) for item in parent["items"] if item["rule"] == "MT.1"},
                             {tuple(box) for boxes_ in found["removed_boxes_nm"].values() for box in boxes_})
            self.assertEqual(found["native_drc"]["metaltop"]["repaired"], {
                "gds_sha256": found["gds_sha256"], "categories": 4, "markers": {}, "items": []})
            self.assertEqual(found["native_drc"]["decks"], ["metaltop", *repair.DECKS])
            self.assertEqual(found["native_drc"]["metal_and_via"]["markers"], {})
            self.assertEqual({k: v for k, v in found["physical_interfaces"].items() if k != "gds_sha256"}, INTERFACES)
            self.assertEqual(found["physical_interfaces"]["power_bonds"], {"VDD": 8, "VSS": 10})
            self.assertEqual(found["physical_interfaces"]["analog_pads"], 9)
            self.assertEqual(found["physical_interfaces"]["signal_nets_physically_connected"], 582)

    def test_refuses_a_result_which_describes_another_stream_or_a_changed_count(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError,
                                        "The stage directory does not hold the streams of its build record"):
                self.record(root, lambda out: (out / "candidate.gds").write_bytes(b"another stream"))
            for key, value in (("signal_nets_physically_connected", lambda n: n - 1),
                               ("power_bonds", lambda bonds: {**bonds, "VDD": 7}),
                               ("analog_pads", lambda n: n - 1)):
                with self.assertRaisesRegex(ValueError, f"The probe's {key} differs"):
                    self.record(root, self.changed(key, value))
            with self.assertRaisesRegex(ValueError, "The probe describes another stream"):
                self.record(root, interfaces={"gds_sha256": "0" * 64})

    def test_refuses_a_marker_on_the_repaired_stream_or_off_the_fragments(self):
        away = polygon([5000000, 5000000, 5000400, 5050000])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for rule in ("MT.1", "MT.2b"):
                marker = r"The native MetalTop deck reports \{'%s': 1\}" % rule
                with self.assertRaisesRegex(ValueError, marker):
                    self.record(root, lambda out, rule=rule: report(
                        out / "metaltop.lyrdb", repair.RULES, [(rule, away)]))
            with self.assertRaisesRegex(ValueError, "lies on no removed fragment"):
                self.record(root, lambda out: report(
                    out / "parent/metaltop.lyrdb", repair.RULES,
                    [("MT.1", polygon([5000000, 5000000, 5000040, 5050000]))]))
            with self.assertRaisesRegex(ValueError, "carries no MT.1 or MT.4 marker"):
                self.record(root, fragments=False)
            with self.assertRaisesRegex(ValueError, "Expected the MetalTop deck's rules"):
                self.record(root, lambda out: report(out / "metaltop.lyrdb", repair.RULES[:3]))
            with self.assertRaisesRegex(ValueError, r"metal and via decks report \{'M3': 1\}"):
                self.record(root, lambda out: report(out / "metal-via.lyrdb", METAL_RULES, [("M3", away)]))

    def test_refuses_a_parent_deck_read_on_another_stream(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            out, _ = replay(root)
            (root / "another.gds").write_bytes(b"another stream")
            with self.assertRaisesRegex(ValueError, "not read on the decoder-antenna carrier"):
                repair.record(out, root / "another.gds", out / "interfaces.json", out / "metaltop.lyrdb",
                              out / "parent/metaltop.lyrdb", out / "metal-via.lyrdb", "KLayout 0.30.12", "gf180mcuD")

    def test_the_committed_record_names_the_stream_it_was_read_on(self):
        record = json.loads(RECORD.read_text())
        self.assertEqual(record["schema"], repair.SCHEMA)
        self.assertEqual(record["parent_gds_sha256"], PARENT["gds_sha256"])
        self.assertEqual(record["parent_def_sha256"], PARENT["def_sha256"])
        # The record keeps the fragments in the order the DEF lists them.
        self.assertEqual({rail: sorted(islands) for rail, islands in record["removed_boxes_nm"].items()},
                         {"VDD": boxes(VDD), "VSS": boxes(VSS)})
        self.assertEqual(record["removed_area_nm2"], {"VDD": 600000.0, "VSS": 600000.0})
        parent = record["native_drc"]["metaltop"]["parent"]
        self.assertEqual((parent["gds_sha256"], parent["markers"]), (PARENT["gds_sha256"], {"MT.1": 6, "MT.4": 6}))
        repair.attributed(parent, record["removed_boxes_nm"])
        self.assertEqual(record["native_drc"]["metaltop"]["repaired"], {
            "gds_sha256": record["gds_sha256"], "categories": 4, "markers": {}, "items": []})
        self.assertEqual(record["native_drc"]["metal_and_via"]["markers"], {})
        self.assertEqual(record["native_drc"]["metal_and_via"]["gds_sha256"], record["gds_sha256"])
        self.assertEqual({k: v for k, v in record["physical_interfaces"].items() if k != "gds_sha256"}, INTERFACES)
        self.assertEqual(record["physical_interfaces"]["power_bonds"], {"VDD": 8, "VSS": 10})
        self.assertEqual(record["physical_interfaces"]["analog_pads"], 9)
        self.assertEqual(record["physical_interfaces"]["signal_nets_physically_connected"], 582)
        entries = {entry["name"]: entry["sha256"] for entry in json.loads(MANIFEST.read_text())["entries"]}
        self.assertEqual(entries, {"candidate.gds": record["gds_sha256"], "candidate.def": record["def_sha256"]})


class StreamRebuildTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("MESH_ISLANDS_PARENT"),
                         "set MESH_ISLANDS_PARENT, CARRIER_LEFS and PDK_ROOT to rebuild the recorded stream")
    def test_build_reproduces_the_recorded_pair(self):
        parent = Path(os.environ["MESH_ISLANDS_PARENT"])
        tech = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
        record = json.loads(RECORD.read_text())
        with tempfile.TemporaryDirectory() as directory:
            built = repair.build(parent / "candidate.def", parent / "candidate.gds",
                                 Path(os.environ["CARRIER_LEFS"]), tech, Path(directory) / "out")
            self.assertEqual(digest(Path(directory) / "out/candidate.gds"), record["gds_sha256"])
            self.assertEqual(digest(Path(directory) / "out/candidate.def"), record["def_sha256"])
        self.assertEqual(built["removed_boxes_nm"], record["removed_boxes_nm"])


if __name__ == "__main__":
    unittest.main()
