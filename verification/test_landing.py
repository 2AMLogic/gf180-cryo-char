"""The pin landing window (issue #113): the shared step that cuts dummy metal away
from every declared pin of a structure macro, sized from the bus track contract
and the deck's DM.n.3, so a Via2 stub and its trunk can land without touching
dummy metal. The window grows each pin box by the trunk's half width plus DM.n.3,
the cut leaves no piece under MetalTop's MT.1 and MT.4, and the layers outside
the window and the dummy-metal set are untouched. `over_cell` measures a loaded
cell as `over_pins` does a stream, and `verify_committed` replays a record on
the committed stream it was made from."""

import json
import re
import tempfile
import unittest
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from types import MappingProxyType
from unittest import mock

import klayout.db as db

from layout import gds
from layout.selection import landing

PIN = (36, 0)
TRACKS = {"pin_layer": {"gds": [36, 0]}, "trunk_layer": {"gds": [42, 0]}, "stub_via": {"gds": [38, 0]},
          "width_um": 1.0, "space_um": 4.0, "pitch_um": 5.0}
OUTLINE = db.Box(0, 0, 20000, 10000)
FILL = {"22/4": (22, 4), "34/4": (34, 4), "36/4": (36, 4), "42/4": (42, 4), "46/4": (46, 4), "81/4": (81, 4)}
METAL_DUMMY = ("34/4", "42/4", "46/4", "81/4")


def same(left, right):
    return (left ^ right).is_empty()


def macro(pins, pieces):
    """A top cell of `OUTLINE` with the pin boxes on Metal2, a label each, and a
    fill cell carrying `pieces` (layer name to boxes)."""
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("macro")
    fill = layout.create_cell("density_fill")
    for index, box in enumerate(pins):
        top.shapes(layout.layer(*PIN)).insert(box)
        top.shapes(layout.layer(36, 10)).insert(db.Text(f"p{index}", db.Trans(box.center())))
    for name, boxes in pieces.items():
        for box in boxes:
            fill.shapes(layout.layer(*FILL[name])).insert(box)
    top.insert(db.CellInstArray(fill.cell_index(), db.Trans()))
    return layout, top, fill


class WindowTest(unittest.TestCase):
    def test_each_pin_box_grows_by_the_trunk_half_width_plus_dm3_and_clips_to_the_outline(self):
        keep = landing.clearance(TRACKS)
        self.assertEqual(keep, 2500)
        pins = [db.Box(1000, 7000, 1400, 10000), db.Box(6000, 7000, 6400, 10000)]
        window = landing.window(pins, OUTLINE, TRACKS)
        grown = db.Region()
        for box in pins:
            grown += db.Region(box).sized(keep)
        self.assertTrue(same(window, (grown & db.Region(OUTLINE)).merged()))
        self.assertEqual((window.bbox().left, window.bbox().bottom, window.bbox().right, window.bbox().top),
                         (0, 4500, 8900, 10000))
        self.assertEqual(window.count(), 1)

    def test_the_window_follows_the_track_width(self):
        pins = [db.Box(1000, 7000, 1400, 10000)]
        wider = dict(TRACKS, width_um=2.0)
        self.assertEqual(landing.clearance(wider), 3000)
        self.assertEqual(landing.window(pins, OUTLINE, wider).bbox(), db.Box(0, 4000, 4400, 10000))


class TrimTest(unittest.TestCase):
    def test_the_cut_removes_only_dummy_metal_inside_the_window(self):
        pins = [db.Box(1000, 7000, 1400, 10000)]
        pieces = {name: [db.Box(0, 0, 20000, 10000)] for name in FILL}
        layout, top, fill = macro(pins, pieces)
        window = landing.window(pins, OUTLINE, TRACKS)
        removed = landing.trim(layout, fill, window)
        self.assertEqual(set(removed), set(METAL_DUMMY))
        self.assertEqual(set(removed.values()), {window.area()})
        for name in METAL_DUMMY:
            region = db.Region(layout.begin_shapes(top, layout.layer(*FILL[name])))
            self.assertEqual((region & window).area(), 0, name)
            self.assertEqual((db.Region(OUTLINE) - window - region).area(), 0, name)
        for name in ("22/4", "36/4"):
            self.assertTrue(same(db.Region(layout.begin_shapes(top, layout.layer(*FILL[name]))), db.Region(OUTLINE)))

    def test_an_absent_layer_is_skipped_and_an_untouched_layer_keeps_its_shapes(self):
        pins = [db.Box(1000, 7000, 1400, 10000)]
        layout, top, fill = macro(pins, {"42/4": [db.Box(15000, 0, 20000, 5000)]})
        before = db.Region(fill.shapes(layout.layer(42, 4)))
        removed = landing.trim(layout, fill, landing.window(pins, OUTLINE, TRACKS))
        self.assertEqual(removed, {"42/4": 0})
        self.assertTrue(same(db.Region(fill.shapes(layout.layer(42, 4))), before))
        self.assertEqual(landing.trim(layout, fill, db.Region(), layers=((38, 4),)), {})

    def test_a_piece_the_cut_left_under_metaltop_minimums_goes_whole(self):
        pins = [db.Box(105380, 54825, 106480, 85000)]
        outline = db.Box(0, 0, 156000, 85000)
        square = db.Box(103000, 47000, 109000, 53000)
        whole = db.Box(111000, 47000, 117000, 53000)
        layout, top, fill = macro(pins, {"42/4": [square, whole]})
        window = landing.window(pins, outline, TRACKS)
        self.assertTrue((window & db.Region(square)).area() > 0)
        removed = landing.trim(layout, fill, window)
        left = db.Region(fill.shapes(layout.layer(42, 4)))
        self.assertTrue(same(left, db.Region(whole)))
        self.assertEqual(removed["42/4"], db.Region(square).area())
        self.assertTrue(left.width_check(440).is_empty())

    def test_a_wide_cut_piece_stays(self):
        pins = [db.Box(105380, 54825, 106480, 85000)]
        outline = db.Box(0, 0, 156000, 85000)
        square = db.Box(103000, 40000, 109000, 46000)
        layout, top, fill = macro(pins, {"42/4": [square]})
        removed = landing.trim(layout, fill, landing.window(pins, outline, TRACKS))
        self.assertTrue(same(db.Region(fill.shapes(layout.layer(42, 4))), db.Region(square)))
        self.assertEqual(removed, {"42/4": 0})

    def test_sturdy_drops_only_pieces_under_the_minimums(self):
        wide = db.Box(0, 0, 6000, 6000)
        sliver = db.Box(7000, 0, 7020, 6000)
        tiny = db.Box(8000, 0, 8500, 500)
        region = db.Region(wide) + db.Region(sliver) + db.Region(tiny)
        self.assertTrue(same(landing.sturdy(region, 0.001), db.Region(wide)))

    def test_trim_refuses_an_offset_or_uninstantiated_fill_cell(self):
        keep = landing.window([db.Box(1000, 7000, 1400, 10000)], OUTLINE, TRACKS)
        for kind in ("offset", "rotated", "arrayed", "nested", "orphan"):
            with self.subTest(kind=kind):
                layout = db.Layout()
                layout.dbu = 0.001
                top = layout.create_cell("macro")
                fill = layout.create_cell("density_fill")
                fill.shapes(layout.layer(42, 4)).insert(OUTLINE)
                if kind == "offset":
                    top.insert(db.CellInstArray(fill.cell_index(), db.Trans(100, 0)))
                elif kind == "rotated":
                    top.insert(db.CellInstArray(fill.cell_index(), db.Trans(1, False, 0, 0)))
                elif kind == "arrayed":
                    top.insert(db.CellInstArray(fill.cell_index(), db.Trans(), db.Vector(1000, 0), db.Vector(0, 1000), 2, 1))
                elif kind == "nested":
                    mid = layout.create_cell("mid")
                    mid.insert(db.CellInstArray(fill.cell_index(), db.Trans()))
                    top.insert(db.CellInstArray(mid.cell_index(), db.Trans(100, 0)))
                with self.assertRaises(ValueError):
                    landing.trim(layout, fill, keep)


class MeasureTest(unittest.TestCase):
    def test_covered_counts_pins_under_dummy_and_shares_each_layer(self):
        dummy = {"42/4": db.Region(db.Box(0, 0, 500, 1000)), "34/4": db.Region()}
        hits, shares = landing.covered([db.Box(0, 0, 1000, 1000), db.Box(2000, 0, 3000, 1000)], dummy)
        self.assertEqual(hits, 1)
        self.assertEqual(shares, {"42/4": [50.0, 0.0], "34/4": [0.0, 0.0]})

    def test_density_is_drawn_plus_dummy_over_the_extent_by_fill_report_name(self):
        pins = [db.Box(0, 8000, 20000, 10000)]
        pieces = {"34/4": [db.Box(0, 0, 20000, 2500)], "36/4": [db.Box(0, 2500, 20000, 4500)]}
        layout, top, _ = macro(pins, pieces)
        self.assertEqual(landing.density(layout, top), {"Metal1": 25.0, "Metal2": 40.0, "Metal3": 0.0,
                                                        "Metal4": 0.0, "Metal5": 0.0})

    def test_dummy_regions_and_covered_read_the_flat_stream(self):
        pins = [db.Box(1000, 7000, 1400, 10000)]
        pieces = {"42/4": [db.Box(0, 0, 1200, 10000)], "46/4": [db.Box(5000, 0, 6000, 10000)]}
        layout, top, _ = macro(pins, pieces)
        dummy = landing.dummy_regions(layout, top)
        self.assertEqual(sorted(dummy), ["42/4", "46/4"])
        hits, shares = landing.covered(pins, dummy)
        self.assertEqual(hits, 1)
        self.assertEqual(shares["42/4"], [50.0])
        self.assertEqual(shares["46/4"], [0.0])

    def test_lef_pins_reads_the_first_rect_of_every_pin_in_nanometres(self):
        lef = ("MACRO m\n  SIZE 156.0000 BY 85.0000 ;\n  PIN d456_0_F1\n    DIRECTION INOUT ;\n    PORT\n"
               "      LAYER Metal2 ;\n        RECT 30.5000 54.7250 30.9000 85.0000 ;\n    END\n  END d456_0_F1\n"
               "  PIN vss\n    PORT\n      LAYER Metal2 ;\n        RECT 0.0000 42.2000 0.6000 42.8000 ;\n"
               "        RECT 155.4000 42.2000 156.0000 42.8000 ;\n    END\n  END vss\nEND m\nEND LIBRARY\n")
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "m.lef"
            path.write_text(lef)
            self.assertEqual(landing.lef_pins(path), {"d456_0_F1": db.Box(30500, 54725, 30900, 85000),
                                                      "vss": db.Box(0, 42200, 600, 42800)})


class OverPinsTest(unittest.TestCase):
    def stream(self):
        """A macro with dummy over two of its three pins, written to a GDS file: the third pin
        sits under nothing, and the Metal5 piece is a sliver off to one side, so every count and
        rounded share has to come from the geometry rather than the list lengths."""
        pins = [db.Box(1000, 7000, 1400, 10000), db.Box(6000, 7000, 6300, 10000),
                db.Box(10000, 7000, 10400, 10000)]
        pieces = {"42/4": [db.Box(0, 0, 1200, 10000)], "46/4": [db.Box(5000, 0, 6100, 10000)],
                  "81/4": [db.Box(0, 0, 1234, 999)]}
        layout, _, _ = macro(pins, pieces)
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        path = Path(scratch.name) / "macro.gds"
        layout.write(str(path))
        return path, pins

    def test_without_a_keepout_it_reports_the_dummy_over_each_pin_and_the_stream_density(self):
        path, pins = self.stream()
        view = landing.over_pins(path, pins)
        self.assertEqual(set(view), {"pins_with_dummy", "pin_coverage_pct", "density_percent", "dummy_um2"})
        self.assertEqual(view["pins_with_dummy"], 2)
        self.assertEqual(view["pin_coverage_pct"], {"42/4": [0.0, 50.0], "46/4": [0.0, 33.33],
                                                    "81/4": [0.0, 0.0]})
        self.assertEqual(view["dummy_um2"], {"42/4": 12.0, "46/4": 11.0, "81/4": 1.233})
        self.assertEqual(view["density_percent"], {"Metal1": 0.0, "Metal2": 3.17, "Metal3": 11.54,
                                                    "Metal4": 10.58, "Metal5": 1.19})

    def test_a_keepout_adds_the_dummy_under_the_window_and_changes_nothing_else(self):
        path, pins = self.stream()
        keepout = db.Region(db.Box(1100, 0, 6100, 5000))
        view = landing.over_pins(path, pins, keepout)
        self.assertEqual(view["window_under_dummy_um2"], {"42/4": 0.5, "46/4": 5.5, "81/4": 0.134})
        plain = landing.over_pins(path, pins)
        self.assertEqual(set(view) - set(plain), {"window_under_dummy_um2"})
        for key in plain:
            self.assertEqual(view[key], plain[key], key)

    def test_a_mapping_of_named_boxes_reports_each_pads_own_share(self):
        """The per-pad form (issue #181): `boxes` keyed by pad name gives every pad its own
        share per layer in place of the list's `[least, most]`, and the keepout it requires
        adds the window view. The pads are inserted out of alphabetical order, so a share
        attached to the wrong pad shows."""
        path, pins = self.stream()
        pads = {"right": pins[2], "left": pins[0], "middle": pins[1]}
        keepout = db.Region(db.Box(1100, 0, 6100, 5000))
        view = landing.over_pins(path, pads, keepout)
        self.assertEqual(view["pin_coverage_pct"],
                         {"42/4": {"left": 50.0, "middle": 0.0, "right": 0.0},
                          "46/4": {"left": 0.0, "middle": 33.33, "right": 0.0},
                          "81/4": {"left": 0.0, "middle": 0.0, "right": 0.0}})
        self.assertEqual(view["window_under_dummy_um2"], {"42/4": 0.5, "46/4": 5.5, "81/4": 0.134})
        listed = landing.over_pins(path, list(pins), keepout)
        self.assertEqual(set(view), set(listed))
        for key in listed:
            if key != "pin_coverage_pct":
                self.assertEqual(view[key], listed[key], key)

    def test_a_mapping_of_named_boxes_needs_the_keepout(self):
        """Any `Mapping` of named boxes, not only a dict: without the keepout the window view
        would be missing, so the call is refused rather than reporting half the evidence."""
        path, pins = self.stream()
        for pads in ({"left": pins[0], "right": pins[1]}, MappingProxyType({"left": pins[0]})):
            with self.subTest(mapping=type(pads).__name__), self.assertRaises(ValueError):
                landing.over_pins(path, pads)

    def test_it_is_over_cell_on_the_loaded_top_cell(self):
        """`over_pins` adds only the file: the same boxes, as a list or as a mapping, with or
        without a window, give the same view from the stream read back and from `over_cell`."""
        path, pins = self.stream()
        layout = db.Layout()
        layout.read(str(path))
        keepout = db.Region(db.Box(1100, 0, 6100, 5000))
        pads = {"right": pins[2], "left": pins[0], "middle": pins[1]}
        for boxes, keep in ((pins, None), (pins, keepout), (pads, keepout)):
            with self.subTest(mapping=isinstance(boxes, Mapping), window=keep is not None):
                self.assertEqual(landing.over_pins(path, boxes, keep),
                                 landing.over_cell(layout, layout.top_cell(), boxes, keep))


class OverCellTest(unittest.TestCase):
    def test_it_measures_the_cell_it_is_given_rather_than_the_layouts_top_cell(self):
        """The switch banks sit as sibling top cells in one stream, so the cell is named: the
        same pin over two fills measures each fill alone."""
        pin = db.Box(1000, 7000, 1400, 10000)
        layout = db.Layout()
        layout.dbu = 0.001
        for name, right in (("first", 1200), ("second", 6000)):
            cell = layout.create_cell(name)
            fill = layout.create_cell(f"{name}_fill")
            cell.shapes(layout.layer(*PIN)).insert(pin)
            fill.shapes(layout.layer(42, 4)).insert(db.Box(0, 0, right, 10000))
            cell.insert(db.CellInstArray(fill.cell_index(), db.Trans()))
        for name, area, share in (("first", 12.0, 50.0), ("second", 60.0, 100.0)):
            with self.subTest(cell=name):
                view = landing.over_cell(layout, layout.cell(name), [pin])
                self.assertEqual((view["pins_with_dummy"], view["pin_coverage_pct"]["42/4"], view["dummy_um2"]),
                                 (1, [share, share], {"42/4": area}))

    def test_a_mapping_of_named_boxes_needs_the_keepout(self):
        layout = db.Layout()
        cell = layout.create_cell("macro")
        with self.assertRaisesRegex(ValueError, "^over_cell: a mapping of named boxes needs the keepout$"):
            landing.over_cell(layout, cell, MappingProxyType({"left": db.Box(0, 0, 1000, 1000)}))


class ClearanceEvidenceTest(unittest.TestCase):
    FLOOR = dict.fromkeys(landing.METALS, 0.0)

    def views(self):
        """A one-pin macro under two dummy slabs, measured before and after `trim` cuts the
        window out: each slab loses exactly its overlap with the window, so every recorded
        number comes from the cut rather than the list lengths."""
        pins = [db.Box(1000, 7000, 1400, 10000)]
        pieces = {name: [db.Box(0, 5000, 20000, 10000)] for name in ("42/4", "46/4")}
        layout, _, fill = macro(pins, pieces)
        keepout = landing.window(pins, OUTLINE, TRACKS)
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        paths = [Path(scratch.name) / f"{step}.gds" for step in ("untrimmed", "trimmed")]
        layout.write(str(paths[0]))
        landing.trim(layout, fill, keepout)
        layout.write(str(paths[1]))
        before, after = (landing.over_pins(path, pins, keepout) for path in paths)
        return before, after, pins, keepout

    def test_it_records_the_cut_with_both_views_and_the_window(self):
        before, after, pins, keepout = self.views()
        evidence = landing.clearance_evidence(before, after, pins, keepout, TRACKS, self.FLOOR)
        self.assertEqual(list(evidence), ["clearance_nm", "layers", "pins", "window_um2", "removed_um2",
                                          "untrimmed", "trimmed"])
        self.assertEqual(evidence["clearance_nm"], 2500)
        self.assertEqual(evidence["layers"], [[34, 4], [42, 4], [46, 4], [81, 4]])
        self.assertEqual(evidence["pins"], 1)
        self.assertEqual(evidence["window_um2"], 21.45)
        self.assertEqual(evidence["removed_um2"], {"42/4": 19.5, "46/4": 19.5})
        self.assertIs(evidence["untrimmed"], before)
        self.assertIs(evidence["trimmed"], after)

    def test_it_refuses_dummy_left_in_the_window_with_the_label_ahead_of_the_message(self):
        before, _, pins, keepout = self.views()
        with self.assertRaisesRegex(ValueError, "^the landing window is not clear at every pin: "):
            landing.clearance_evidence(before, before, pins, keepout, TRACKS, self.FLOOR)
        with self.assertRaisesRegex(ValueError, "^area_diode_bank: the landing window is not clear"):
            landing.clearance_evidence(before, before, pins, keepout, TRACKS, self.FLOOR,
                                       label="area_diode_bank")

    def test_it_refuses_a_control_without_dummy_over_the_expected_pins(self):
        _, after, pins, keepout = self.views()
        with self.assertRaisesRegex(ValueError, "^the landing window is not clear at every pin: "):
            landing.clearance_evidence(after, after, pins, keepout, TRACKS, self.FLOOR)
        cleared = landing.clearance_evidence(after, after, pins, keepout, TRACKS, self.FLOOR, expected_hits=0)
        self.assertEqual(cleared["removed_um2"], {"42/4": 0.0, "46/4": 0.0})

    def test_it_refuses_a_trimmed_density_under_its_bound_with_the_label_ahead_of_the_message(self):
        before, after, pins, keepout = self.views()
        bounds = dict(self.FLOOR, Metal4=99.0)
        with self.assertRaisesRegex(ValueError, r"^pres_bank: the trim took a metal under its density bound: "
                                                r"\{'Metal4': 84\.74\}$"):
            landing.clearance_evidence(before, after, pins, keepout, TRACKS, bounds, label="pres_bank")


class VerifyCommittedTest(unittest.TestCase):
    """The replay the `verification/` landing-window suites share: a `clearance_evidence`
    record against the committed stream it was made from."""

    FLOOR = dict.fromkeys(landing.METALS, 0.0)
    PIN = db.Box(1000, 7000, 1400, 10000)

    def record(self, pins=None, pieces=None, **checks):
        """A macro with every dummy layer, cut by `trim`, and the record a producer writes
        around the cut. By default one pin under a fill that covers the whole outline, so the
        cell keeps its extent and only the window goes."""
        pins = pins or [self.PIN]
        pieces = pieces or {name: [OUTLINE] for name in METAL_DUMMY}
        layout, top, fill = macro(pins, pieces)
        keepout = landing.window(pins, OUTLINE, TRACKS)
        before = landing.over_cell(layout, top, pins, keepout)
        landing.trim(layout, fill, keepout)
        after = landing.over_cell(layout, top, pins, keepout)
        return layout, top, pins, landing.clearance_evidence(before, after, pins, keepout, TRACKS,
                                                             self.FLOOR, **checks)

    def restated(self, evidence, path, value):
        """A copy of the record with the entry at `path` set to `value`."""
        out = deepcopy(evidence)
        entry = out
        for key in path[:-1]:
            entry = entry[key]
        entry[path[-1]] = value
        return out

    def test_the_record_rebuilt_from_the_trimmed_stream_replays(self):
        layout, top, pins, evidence = self.record()
        self.assertIsNone(landing.verify_committed(layout, top, pins, evidence, self.FLOOR))
        self.assertIsNone(landing.verify_committed(layout, top, pins, evidence, self.FLOOR, outline=OUTLINE,
                                                   expected_hits=1, max_fragment_ratio=0.01))
        producer = dict(evidence, density_bound_percent=self.FLOOR)
        self.assertIsNone(landing.verify_committed(layout, top, pins, producer, self.FLOOR))

    def test_it_refuses_a_missing_dummy_layer_or_dummy_over_a_pin(self):
        pieces = {name: [OUTLINE] for name in METAL_DUMMY if name != "81/4"}
        layout, top, pins, evidence = self.record(pieces=pieces)
        with self.assertRaisesRegex(ValueError, r"^macro: the dummy-metal layers are \['34/4', '42/4', '46/4'\], "
                                                r"not \['34/4', '42/4', '46/4', '81/4'\]$"):
            landing.verify_committed(layout, top, pins, evidence, self.FLOOR)
        layout, top, pins, evidence = self.record()
        layout.cell("density_fill").shapes(layout.layer(42, 4)).insert(self.PIN)
        with self.assertRaisesRegex(ValueError, "^macro: dummy metal covers 1 of 1 pins$"):
            landing.verify_committed(layout, top, pins, evidence, self.FLOOR)

    def test_it_refuses_any_dummy_in_the_window_however_small(self):
        """20 x 20 nm is 0.0004 um2, nothing in a view rounded to three places and over no pin:
        the window is read off the geometry, where it is 400 nm2, not off the record's view."""
        layout, top, pins, evidence = self.record()
        layout.cell("density_fill").shapes(layout.layer(42, 4)).insert(db.Box(3000, 5000, 3020, 5020))
        keepout = landing.window(pins, OUTLINE, TRACKS)
        self.assertEqual(landing.over_cell(layout, top, pins, keepout), evidence["trimmed"])
        with self.assertRaisesRegex(ValueError, r"^macro: the landing window still holds dummy metal: "
                                                r"\{'42/4': 400\}$"):
            landing.verify_committed(layout, top, pins, evidence, self.FLOOR)

    def test_it_refuses_a_record_that_drifted_from_the_stream(self):
        _, top, pins, evidence = self.record()
        evidence["density_bound_percent"] = self.FLOOR
        for path, value in ((("window_um2",), 21.451), (("clearance_nm",), 3000), (("pins",), 2),
                            (("layers",), [[34, 4]]), (("trimmed", "pins_with_dummy"), 1),
                            (("trimmed", "dummy_um2", "42/4"), 0.0),
                            (("trimmed", "density_percent", "Metal3"), 0.0), (("spare",), 1)):
            with self.subTest(path=path), self.assertRaisesRegex(
                    ValueError, rf"^macro: the landing record differs from the stream: \{{'{path[0]}'"):
                landing.verify_committed(top.layout(), top, pins, self.restated(evidence, path, value), self.FLOOR)

    def test_the_control_must_show_dummy_over_the_expected_pins(self):
        """The meander bank has 24 of its 48 pins under dummy before the cut: a producer passes
        that count, and the replay holds the record's control to it."""
        pins = [self.PIN, db.Box(6000, 7000, 6400, 10000)]
        pieces = {name: [db.Box(0, 0, 5000, 10000), db.Box(8900, 0, 20000, 10000)] for name in METAL_DUMMY}
        layout, top, pins, evidence = self.record(pins, pieces, expected_hits=1)
        self.assertEqual((evidence["untrimmed"]["pins_with_dummy"], evidence["pins"]), (1, 2))
        self.assertIsNone(landing.verify_committed(layout, top, pins, evidence, self.FLOOR, expected_hits=1))
        with self.assertRaisesRegex(ValueError, "^macro: the landing window is not clear at every pin: "):
            landing.verify_committed(layout, top, pins, evidence, self.FLOOR)

    def test_it_refuses_a_control_with_no_dummy_in_the_window_or_a_cut_below_it(self):
        _, top, pins, evidence = self.record()
        for path, value, message in (
                (("untrimmed", "window_under_dummy_um2", "42/4"), 0.0,
                 "the untrimmed control holds no 42/4 dummy in the window"),
                (("untrimmed", "window_under_dummy_um2", "42/4"), 21.451,
                 "the cut took less 42/4 than the window held: 21.45 < 21.451"),
                (("removed_um2", "42/4"), 21.449,
                 "the cut took less 42/4 than the window held: 21.449 < 21.45")):
            pattern = "^macro: " + re.escape(message) + "$"
            with self.subTest(path=path, value=value), self.assertRaisesRegex(ValueError, pattern):
                landing.verify_committed(top.layout(), top, pins, self.restated(evidence, path, value), self.FLOOR)

    def test_it_refuses_a_metal_denser_after_the_cut_or_a_changed_metal2(self):
        """The cut only takes dummy away, so no metal can end denser than the control shows,
        and Metal2 has no dummy layer to lose."""
        _, top, pins, evidence = self.record()
        was = evidence["trimmed"]["density_percent"]
        lower = round(was["Metal3"] - 1.0, 2)
        for path, value, message in (
                (("untrimmed", "density_percent", "Metal3"), lower,
                 f"the cut left a metal denser than before: {{'Metal3': ({lower}, {was['Metal3']})}}"),
                (("untrimmed", "density_percent", "Metal2"), 1.6,
                 f"the cut changed Metal2: 1.6 -> {was['Metal2']}")):
            pattern = "^macro: " + re.escape(message) + "$"
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, pattern):
                landing.verify_committed(top.layout(), top, pins, self.restated(evidence, path, value), self.FLOOR)

    def test_it_refuses_a_trimmed_density_under_its_bound(self):
        layout, top, pins, evidence = self.record()
        low = evidence["trimmed"]["density_percent"]["Metal3"]
        with self.assertRaisesRegex(ValueError, "^macro: the trim took a metal under its density bound: "
                                                + re.escape(f"{{'Metal3': {low}}}") + "$"):
            landing.verify_committed(layout, top, pins, evidence, dict(self.FLOOR, Metal3=99.0))

    def test_it_refuses_fragments_beyond_the_ratio_only_when_asked(self):
        """A 1,000 x 500 nm bar of Metal1 dummy straddles the window's lower edge: the cut takes
        the 0.1 um2 inside it and the 0.4 um2 outside, under MetalTop's 0.5625 um2, goes whole."""
        pieces = {name: [OUTLINE] for name in METAL_DUMMY}
        pieces["34/4"] = [db.Box(0, 0, 20000, 4000), db.Box(0, 4600, 20000, 10000), db.Box(1000, 4100, 2000, 4600)]
        layout, top, pins, evidence = self.record(pieces=pieces)
        self.assertEqual((evidence["removed_um2"]["34/4"], evidence["untrimmed"]["window_under_dummy_um2"]["34/4"]),
                         (21.56, 21.16))
        self.assertIsNone(landing.verify_committed(layout, top, pins, evidence, self.FLOOR))
        self.assertIsNone(landing.verify_committed(layout, top, pins, evidence, self.FLOOR, max_fragment_ratio=0.02))
        with self.assertRaisesRegex(ValueError, r"^macro: the cut dropped 0\.4 um2 of 34/4 beyond the window, "
                                                r"more than 1% of the 21\.56 it removed$"):
            landing.verify_committed(layout, top, pins, evidence, self.FLOOR, max_fragment_ratio=0.01)

    def test_a_record_rounding_the_cut_area_once_replays_within_a_thousandth(self):
        """`switch_banks.py` records `removed_um2` as the area `trim` returned, rounded once;
        `clearance_evidence` differences two rounded `dummy_um2`. A 10,010 x 9,995 nm fill losing
        a 29,035,475 nm2 window separates the two by a thousandth, the most they can differ, and
        the replay accepts either. The producer measures the cell in memory and `verify.py` the
        written stream, so both views are the same."""
        pin, outline = db.Box(0, 0, 405, 9995), db.Box(0, 0, 10010, 9995)
        layout, top, fill = macro([pin], {name: [outline] for name in METAL_DUMMY})
        keepout = landing.window([pin], outline, TRACKS)
        self.assertEqual(keepout.area(), 29_035_475)
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        streams = [Path(scratch.name) / f"{step}.gds" for step in ("untrimmed", "trimmed")]
        layout.write(str(streams[0]))
        before = landing.over_pins(streams[0], [pin], keepout)
        self.assertEqual(before, landing.over_cell(layout, top, [pin], keepout))
        removed = landing.trim(layout, fill, keepout)
        layout.write(str(streams[1]))
        after = landing.over_pins(streams[1], [pin], keepout)
        self.assertEqual(after, landing.over_cell(layout, top, [pin], keepout))
        differenced = landing.clearance_evidence(before, after, [pin], keepout, TRACKS, self.FLOOR)
        once = dict(differenced, density_bound_percent=self.FLOOR,
                    removed_um2={layer: round(area / 1e6, 3) for layer, area in removed.items()})
        self.assertEqual(once["removed_um2"], dict.fromkeys(METAL_DUMMY, 29.035))
        self.assertEqual(differenced["removed_um2"], dict.fromkeys(METAL_DUMMY, 29.036))
        for layer in removed:
            self.assertEqual(round(abs(once["removed_um2"][layer] - differenced["removed_um2"][layer]), 3), 0.001)
        self.assertIsNone(landing.verify_committed(layout, top, [pin], once, self.FLOOR))
        self.assertIsNone(landing.verify_committed(layout, top, [pin], differenced, self.FLOOR))
        for area in (29.034, 29.038):
            with self.subTest(removed_um2=area), self.assertRaisesRegex(ValueError,
                                                                        "^macro: the recorded cut differs"):
                landing.verify_committed(layout, top, [pin], dict(once, removed_um2=dict.fromkeys(METAL_DUMMY, area)),
                                         self.FLOOR)


class ContractTest(unittest.TestCase):
    def test_the_window_is_sized_from_the_committed_bus_interface(self):
        tracks = landing.tracks()
        committed = json.loads((Path(__file__).resolve().parents[1] / "layout/selection/bus-interface.json")
                               .read_text())["tracks"]
        self.assertEqual(tracks, committed)
        self.assertEqual(landing.clearance(tracks), round((tracks["width_um"] / 2 + landing.DUMMY_SPACE_UM) * 1000))
        self.assertEqual(tracks["pin_layer"]["gds"], [36, 0])
        self.assertEqual(tracks["trunk_layer"]["gds"], [42, 0])
        self.assertEqual(landing.DUMMY_SPACE_UM, 2.0)
        self.assertEqual(sorted(landing.DUMMY_METALS), [(34, 4), (42, 4), (46, 4), (81, 4)])


STUB_FILL_SCRIPT = """\
import argparse
import json
from pathlib import Path
import klayout.db as db

parser = argparse.ArgumentParser()
parser.add_argument("--input", required=True)
parser.add_argument("--output", required=True)
parser.add_argument("--top", required=True)
parser.add_argument("--report", required=True)
args = parser.parse_args()

layout = db.Layout()
layout.read(args.input)
top = layout.cell(args.top)
fill = layout.create_cell("density_fill")
box = top.bbox()
for layer in ((34, 4), (36, 4), (42, 4), (46, 4), (81, 4)):
    fill.shapes(layout.layer(*layer)).insert(box)
top.insert(db.CellInstArray(fill.cell_index(), db.Trans()))
layout.write(args.output)
report = {
    "schema_version": 1,
    "input": Path(args.input).name,
    "output": Path(args.output).name,
    "top_cell": args.top,
    "all_pass": True,
}
Path(args.report).write_text(json.dumps(report, indent=2) + "\\n")
print("stub fill stdout")
"""


class FillStreamTest(unittest.TestCase):
    def make_unfilled(self, top_name="macro", *, dbu=0.001):
        pins = [db.DBox(1, 7, 1.4, 10).to_itype(dbu), db.DBox(6, 7, 6.4, 10).to_itype(dbu)]
        layout = db.Layout()
        layout.dbu = dbu
        top = layout.create_cell(top_name)
        top.shapes(layout.layer(0, 0)).insert(OUTLINE.to_dtype(0.001).to_itype(dbu))
        for index, box in enumerate(pins):
            top.shapes(layout.layer(*PIN)).insert(box)
            top.shapes(layout.layer(36, 10)).insert(db.Text(f"p{index}", db.Trans(box.center())))
        return layout, pins

    def write_stub(self, scratch):
        script = scratch / "fill_partitions.py"
        script.write_text(STUB_FILL_SCRIPT)
        return script

    def test_renames_density_fill_trims_landing_window_and_preserves_report_basenames(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            stub = self.write_stub(scratch)
            layout, pins = self.make_unfilled("area_diode_bank")
            pads = MappingProxyType({"p0": pins[0], "p1": pins[1]})
            dest = scratch / "out.gds"
            report_path = scratch / "out.fill.json"

            back, report = landing.fill_stream(
                layout,
                "area_diode_bank",
                dest,
                report_path,
                stub,
                unfilled=scratch / "area_diode_bank-raw.gds",
                pads=pads,
            )

            self.assertIsNone(back.cell("density_fill"))
            self.assertIsNotNone(back.cell("area_diode_bank__density_fill"))
            self.assertEqual(report["input"], "area_diode_bank-raw.gds")
            self.assertEqual(report["output"], "filled.gds")
            self.assertEqual(report["top_cell"], "area_diode_bank")
            self.assertEqual(report, json.loads(report_path.read_text()))

            keepout = landing.window(pins, OUTLINE, landing.tracks(), back.dbu)
            view = landing.over_pins(dest, pins, keepout)
            self.assertEqual(view["pins_with_dummy"], 0)
            self.assertEqual(view["window_under_dummy_um2"], dict.fromkeys(METAL_DUMMY, 0.0))
            for layer in METAL_DUMMY:
                self.assertGreater(view["dummy_um2"][layer], 0.0)

            reloaded = db.Layout()
            reloaded.read(str(dest))
            self.assertIsNone(reloaded.cell("density_fill"))
            self.assertIsNotNone(reloaded.cell("area_diode_bank__density_fill"))
            self.assertTrue(
                same(
                    db.Region(reloaded.begin_shapes(reloaded.top_cell(), reloaded.layer(36, 4))),
                    db.Region(OUTLINE),
                )
            )

            seq_dest = scratch / "out-seq.gds"
            seq_report = scratch / "out-seq.fill.json"
            landing.fill_stream(
                layout,
                "area_diode_bank",
                seq_dest,
                seq_report,
                stub,
                unfilled=scratch / "area_diode_bank-raw.gds",
                pads=pins,
            )
            self.assertEqual(dest.read_bytes(), seq_dest.read_bytes())

    def test_trim_off_and_pads_none_leave_dummy_over_pins_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            stub = self.write_stub(scratch)
            layout, pins = self.make_unfilled("ro_7t")
            for case, kwargs in (
                ("trim_false", {"pads": pins, "trim": False}),
                ("pads_none", {"pads": None, "trim": True}),
                ("pads_empty", {"pads": [], "trim": True}),
            ):
                with self.subTest(case=case):
                    dest = scratch / f"{case}.gds"
                    report_path = scratch / f"{case}.fill.json"
                    back, report = landing.fill_stream(
                        layout,
                        "ro_7t",
                        dest,
                        report_path,
                        stub,
                        unfilled=scratch / "ro_7t.gds",
                        filled=scratch / "filled-7t.gds",
                        **kwargs,
                    )
                    self.assertIsNone(back.cell("density_fill"))
                    self.assertIsNotNone(back.cell("ro_7t__density_fill"))
                    self.assertEqual(report["input"], "ro_7t.gds")
                    self.assertEqual(report["output"], "filled-7t.gds")
                    view = landing.over_pins(dest, pins)
                    self.assertEqual(view["pins_with_dummy"], len(pins))

    def test_dest_may_equal_filled_with_dbu_and_uses_layout_gds_writer(self):
        self.assertFalse(hasattr(landing, "save_options"))
        self.assertFalse(hasattr(landing, "write_gds"))
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            stub = self.write_stub(scratch)
            layout, pins = self.make_unfilled("isofet_bank", dbu=0.0005)
            unfilled = scratch / "isofet_bank.unfilled.gds"
            filled = scratch / "isofet_bank.gds"
            report_path = scratch / "isofet_bank.fill.json"

            with mock.patch.object(gds, "write_gds", wraps=gds.write_gds) as writer:
                back, report = landing.fill_stream(
                    layout,
                    "isofet_bank",
                    filled,
                    report_path,
                    stub,
                    unfilled=unfilled,
                    filled=filled,
                    pads={"p0": pins[0], "p1": pins[1]},
                    trim=True,
                    dbu=0.001,
                )

            self.assertEqual(
                [(call.args[1], call.kwargs) for call in writer.call_args_list],
                [(unfilled, {"dbu": 0.001}), (filled, {"dbu": 0.001})],
            )
            self.assertEqual(report["input"], "isofet_bank.unfilled.gds")
            self.assertEqual(report["output"], "isofet_bank.gds")
            self.assertEqual(back.dbu, 0.001)
            reloaded = db.Layout()
            reloaded.read(str(filled))
            self.assertEqual(reloaded.dbu, 0.001)
            self.assertIsNone(reloaded.cell("density_fill"))
            self.assertIsNotNone(reloaded.cell("isofet_bank__density_fill"))
            top = reloaded.top_cell()
            written_pins = [shape.box for shape in top.shapes(reloaded.layer(*PIN)).each()]
            self.assertEqual(len(written_pins), len(pins))
            keepout = landing.window(written_pins, top.bbox(), landing.tracks(), reloaded.dbu)
            view = landing.over_pins(filled, written_pins, keepout)
            self.assertEqual(view["pins_with_dummy"], 0)
            self.assertEqual(view["window_under_dummy_um2"], dict.fromkeys(METAL_DUMMY, 0.0))

    def test_two_runs_produce_byte_identical_gds_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            stub = self.write_stub(scratch)
            outputs = []
            reports = []
            for run in ("first", "second"):
                run_dir = scratch / run
                run_dir.mkdir()
                layout, pins = self.make_unfilled("pres_bank")
                dest = run_dir / "pres_bank.gds"
                report_path = run_dir / "pres_bank.fill.json"
                landing.fill_stream(
                    layout,
                    "pres_bank",
                    dest,
                    report_path,
                    stub,
                    unfilled=run_dir / "unfilled.gds",
                    pads=pins,
                )
                outputs.append(dest.read_bytes())
                reports.append(report_path.read_bytes())
            self.assertEqual(outputs[0], outputs[1])
            self.assertEqual(reports[0], reports[1])


if __name__ == "__main__":
    unittest.main()
