"""The pin landing window (issue #113): the shared step that cuts dummy metal away
from every declared pin of a structure macro, sized from the bus track contract
and the deck's DM.n.3, so a Via2 stub and its trunk can land without touching
dummy metal. The window grows each pin box by the trunk's half width plus DM.n.3,
the cut leaves no piece under MetalTop's MT.1 and MT.4, and the layers outside
the window and the dummy-metal set are untouched."""

import json
import tempfile
import unittest
from pathlib import Path
from types import MappingProxyType

import klayout.db as db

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


if __name__ == "__main__":
    unittest.main()
