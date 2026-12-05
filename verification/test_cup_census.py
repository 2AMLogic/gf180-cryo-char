"""The CUP census of the die check (issue #91): the stock pad ring's markers
pass, and anything else fails."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from layout import cup_census, toolchain_pin

PINS = toolchain_pin.load()
CENSUS_PIN = PINS["diecheck"]["cup_census"]
DECKS = PINS["diecheck"]["decks"]
PAD = "gf180mcu_fd_io"
TOP = "chip_top"
# The stock bond pad's slots as the deep report lists them: 29 at 2 um pitch,
# each twice, in Bondpad_5LM's own frame.
BOND_SLOTS = [(5040 + 2000 * k, 2290, 5340 + 2000 * k, 61600) for k in range(29)]
# The pad-level slots, in each pad cell's frame.
PAD_SLOTS = [(10540 + 2000 * k, 2000, 10840 + 2000 * k, 62000) for k in range(29)]
SIGNAL = (("asig_5p0", 9), ("bi_24t", 33), ("in_c", 13), ("in_s", 1))
POWER = 18
PADS = [(26000 + 400000 * (i % 9), 200000 * (i // 9)) for i in range(74)]
# Every other pad is mirrored at the x-axis, which keeps its outline where
# the straight placement puts it.
IDENTITY = (1, 0, 0, 1, 0, 0)


def _pad_trans(index, x, y):
    return (1, 0, 0, 1, x, y) if index % 2 == 0 else (1, 0, 0, -1, x, y + 350000)


def _moved(box, dx, dy):
    return (box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy)


def _placement(trans, x, y):
    return (*trans[:4], x, y)


def _item(cell, box, path=None, rule="CUP.3"):
    return {
        "rule": rule,
        "cell": cell,
        "bbox": dict(zip(("left", "bottom", "right", "top"), box)),
        "source_cell": path[-1] if path else None,
        "source_path": path,
    }


def stock_items():
    """The 696 CUP.3 items of the stock pad ring, grouped as klt reports
    them: the bond pad's 58 slots once, 29 pad-level slots per signal pad
    master, and 29 per power pad in the top cell's frame."""
    items = [_item("Bondpad_5LM", box) for box in BOND_SLOTS for _ in range(2)]
    path = [f"{PAD}__dvdd", "5LM_METAL_RAIL_PAD_60", "Bondpad_5LM"]
    for x, y in PADS[:POWER]:
        items += [_item(TOP, _moved(box, x, y), path) for box in PAD_SLOTS]
    for master, _ in SIGNAL:
        items += [_item(f"{PAD}__{master}", box) for box in PAD_SLOTS]
    assert len(items) == 696
    return items


def stock_layout():
    """What read_layout finds in the stock pad ring: 74 pad instances on a
    grid, every other one mirrored, Bondpad_5LM in each, and a pad hierarchy
    the library holds unchanged."""
    placements = {"Bondpad_5LM": []}
    signal = iter((master, count) for master, count in SIGNAL for _ in range(count))
    for index, (x, y) in enumerate(PADS):
        trans = _pad_trans(index, x, y)
        placements["Bondpad_5LM"].append(_placement(trans, x + 2000, y + 280000))
        if index >= POWER:
            master = next(signal)[0]
            placements.setdefault(f"{PAD}__{master}", []).append(_placement(trans, x, y))
    return {
        "top": TOP,
        "dbu_um": 0.001,
        "pad_prefix": PAD + "__",
        "pad_library": PAD,
        "pad_boxes": [
            cup_census._apply(_pad_trans(index, x, y), (0, 0, 75160, 350000))
            for index, (x, y) in enumerate(PADS)
        ],
        "pad_cells": [f"{PAD}__{master}" for master, _ in SIGNAL] + [f"{PAD}__dvdd", "Bondpad_5LM"],
        "placements": placements,
        "library": {"path": "$PDK_ROOT/gf180mcu_fd_io.gds", "sha256": "b" * 64, "cells": 10, "modified": {}},
        "report": "drc-cup.json",
    }


class FlatRecordTests(unittest.TestCase):
    def test_a_placement_maps_a_box_as_klayout_does(self):
        box = (5040, 2290, 5340, 61600)
        x, y = 1000, 2000
        for trans, want in (
            ((1, 0, 0, 1, x, y), (6040, 4290, 6340, 63600)),
            ((1, 0, 0, -1, x, y), (6040, -59600, 6340, -290)),
            ((0, 1, -1, 0, x, y), (-60600, 7040, -1290, 7340)),
            ((0, 1, 1, 0, x, y), (3290, 7040, 62600, 7340)),
            ((-1, 0, 0, -1, x, y), (-4340, -59600, -4040, -290)),
            ((-1, 0, 0, 1, x, y), (-4340, 4290, -4040, 63600)),
            ((0, -1, 1, 0, x, y), (3290, -3340, 62600, -3040)),
            ((0, -1, -1, 0, x, y), (-60600, -3340, -1290, -3040)),
        ):
            with self.subTest(trans=trans):
                self.assertEqual(cup_census._apply(trans, box), want)

    def test_the_digest_is_over_the_sorted_flat_records(self):
        records = [("CUP.3", 1, 2, 3, 4), ("CUP.3", 1, 2, 3, 4), ("CUP.3", 5, 6, 7, 8)]
        self.assertEqual(cup_census.flat_digest(records), cup_census.flat_digest(records[::-1]))
        self.assertNotEqual(cup_census.flat_digest(records), cup_census.flat_digest(records[1:]))


class CensusTests(unittest.TestCase):
    def setUp(self):
        self.layout = stock_layout()
        self.items = stock_items()
        # The pin is what the stock pad ring measures, not a number typed in.
        measured = cup_census.census(self.items, self.layout, {"rule": "CUP.3", "pad_library": PAD})
        self.pin = {
            "rule": "CUP.3",
            "pad_library": PAD,
            "report_items": measured["report"]["items"],
            "flat_markers": measured["flat"]["markers"],
            "flat_sha256": measured["flat"]["sha256"],
        }

    def census(self, items=None, layout=None, pin=None):
        return cup_census.census(
            self.items if items is None else items,
            self.layout if layout is None else layout,
            self.pin if pin is None else pin,
        )

    def test_the_expected_696_markers_pass(self):
        verdict = self.census()
        self.assertEqual(verdict["failures"], [])
        self.assertTrue(verdict["pass"], verdict["failures"])
        self.assertEqual(
            (verdict["report"]["items"], verdict["report"]["rule_counts"]),
            (696, {"CUP.3": 696}),
        )
        self.assertEqual(
            verdict["report"]["by_cell"],
            {"Bondpad_5LM": 58, TOP: 522, **{f"{PAD}__{master}": 29 for master, _ in SIGNAL}},
        )
        self.assertEqual(
            (verdict["flat"]["markers"], verdict["flat"]["distinct_geometries"]),
            (6438, 4292),
        )
        self.assertEqual(
            (self.pin["report_items"], self.pin["flat_markers"]),
            (CENSUS_PIN["report_items"], CENSUS_PIN["flat_markers"]),
        )
        self.assertEqual(verdict["pin"], {k: v for k, v in self.pin.items() if k != "pad_library"})
        self.assertEqual((verdict["outside"], verdict["unattributed"]), ([], []))

    def test_a_marker_outside_the_pad_cells_fails(self):
        stray = _item(TOP, (1900000, 2500000, 1900300, 2560000), [f"{PAD}__fill10"])
        verdict = self.census(self.items + [stray])
        self.assertFalse(verdict["pass"])
        self.assertIn(
            "1 of the 6439 flat marker(s) lie outside every gf180mcu_fd_io__* pad instance",
            verdict["failures"],
        )
        self.assertEqual(
            verdict["outside"],
            [{"rule": "CUP.3", "bbox": {"left": 1900000, "bottom": 2500000, "right": 1900300, "top": 2560000}}],
        )

    def test_a_marker_in_the_top_cell_that_no_pad_owns_fails(self):
        """A marker drawn at the top level, even under a pad's outline,
        belongs to no pad instance unless klt places it in one."""
        verdict = self.census([_item(TOP, _moved(PAD_SLOTS[0], *PADS[0]))])
        self.assertFalse(verdict["pass"])
        self.assertIn(
            "1 marker(s) in chip_top are not inside one gf180mcu_fd_io__* pad instance",
            verdict["failures"],
        )
        self.assertEqual(len(verdict["unattributed"]), 1)
        self.assertEqual(verdict["outside"], [])

    def test_a_marker_in_a_cell_outside_the_pad_hierarchy_fails(self):
        """Metal this repository draws in a cell of its own, placed under a
        pad's outline: inside the pad instance, and still not the pad's."""
        x, y = PADS[0]
        own = _item("repo_block", (30000, 5000, 30300, 65000))
        layout = {
            **self.layout,
            "placements": {**self.layout["placements"], "repo_block": [_placement(IDENTITY, x, y)]},
        }
        verdict = self.census([own], layout)
        self.assertFalse(verdict["pass"])
        self.assertEqual(verdict["outside"], [])
        self.assertEqual(
            verdict["failures"],
            [
                "1 marker(s) are reported in cells outside the gf180mcu_fd_io__* pad hierarchy: "
                '{"repo_block": 1}',
                "the census found report_items 1, and pins 696",
                "the census found flat_markers 1, and pins 6438",
                f"the census found flat_sha256 {verdict['flat']['sha256']}, and pins {self.pin['flat_sha256']}",
            ],
        )

    def test_a_changed_digest_fails(self):
        moved = [dict(item) for item in self.items]
        moved[0]["bbox"] = {**moved[0]["bbox"], "left": 5050, "right": 5350}
        verdict = self.census(moved)
        self.assertFalse(verdict["pass"])
        self.assertEqual(
            verdict["failures"],
            [f"the census found flat_sha256 {verdict['flat']['sha256']}, and pins {self.pin['flat_sha256']}"],
        )
        self.assertEqual((verdict["report"]["items"], verdict["flat"]["markers"]), (696, 6438))

    def test_an_added_marker_fails_on_its_count_and_the_digest(self):
        added = self.items + [_item(TOP, _moved(PAD_SLOTS[0], *PADS[0]), [f"{PAD}__dvdd"])]
        verdict = self.census(added)
        self.assertFalse(verdict["pass"])
        self.assertEqual(
            verdict["failures"],
            [
                "the census found report_items 697, and pins 696",
                "the census found flat_markers 6439, and pins 6438",
                f"the census found flat_sha256 {verdict['flat']['sha256']}, and pins {self.pin['flat_sha256']}",
            ],
        )

    def test_a_rule_other_than_the_pinned_one_fails(self):
        verdict = self.census([_item("Bondpad_5LM", BOND_SLOTS[0], rule="CUP.2")])
        self.assertFalse(verdict["pass"])
        self.assertIn('rules other than CUP.3: {"CUP.2": 1}', verdict["failures"][0])

    def test_a_modified_pad_cell_fails(self):
        library = {**self.layout["library"], "modified": {"Bondpad_5LM": ["layer 81/0 differs"]}}
        verdict = self.census(layout={**self.layout, "library": library})
        self.assertFalse(verdict["pass"])
        self.assertIn("1 cell(s) of the pad hierarchy differ from the foundry library", verdict["failures"][0])
        self.assertIn("layer 81/0 differs", verdict["failures"][0])
        self.assertEqual(verdict["library"]["modified"], {"Bondpad_5LM": ["layer 81/0 differs"]})

    def test_a_marker_in_a_cell_the_top_does_not_place_fails(self):
        placements = {k: v for k, v in self.layout["placements"].items() if k != "Bondpad_5LM"}
        verdict = self.census(layout={**self.layout, "placements": placements})
        self.assertFalse(verdict["pass"])
        self.assertIn(
            "markers are reported in cells chip_top does not place: " + '{"Bondpad_5LM": 58}',
            verdict["failures"],
        )

    def test_the_flat_list_takes_every_placement_of_its_cell(self):
        verdict = self.census([_item("Bondpad_5LM", BOND_SLOTS[0])], pin={"rule": "CUP.3", "pad_library": PAD})
        self.assertEqual((verdict["flat"]["markers"], verdict["flat"]["distinct_geometries"]), (74, 74))
        self.assertEqual(verdict["outside"], [])

    def test_a_long_list_of_findings_is_listed_in_part_and_counted_in_full(self):
        stray = [_item(TOP, (1900000 + 10 * k, 2500000, 1900300 + 10 * k, 2560000)) for k in range(30)]
        verdict = self.census(self.items + stray)
        self.assertEqual(len(verdict["outside"]), cup_census.LISTED)
        self.assertEqual(len(verdict["unattributed"]), cup_census.LISTED)
        self.assertEqual(
            verdict["failures"][:2],
            [
                "30 marker(s) in chip_top are not inside one gf180mcu_fd_io__* pad instance",
                "30 of the 6468 flat marker(s) lie outside every gf180mcu_fd_io__* pad instance",
            ],
        )

    def test_pin_of_needs_the_block(self):
        with self.assertRaisesRegex(cup_census.CensusError, "diecheck.cup_census"):
            cup_census.pin_of({"wafer_space": {"template": {"pad": PAD}}})
        self.assertEqual(cup_census.pin_of(PINS)["pad_library"], PINS["wafer_space"]["template"]["pad"])


def _klayout():
    try:
        import klayout.db  # noqa: F401
    except ImportError:
        return False
    return True


def _build(root: Path) -> tuple:
    """A foundry pad library with one pad and its bond pad, and a die that
    places the pad twice, the second time turned. Returns the module, the
    library GDS and the die."""
    import klayout.db as db

    library = root / "gf180mcu_fd_io.gds"
    lib = db.Layout()
    lib.dbu = 0.001
    metal, opening, text = (lib.layer(*layer) for layer in ((81, 0), (37, 0), (63, 0)))
    bond = lib.create_cell("Bondpad_5LM")
    bond.shapes(metal).insert(db.Box(5000, 2000, 60000, 62000))
    bond.shapes(opening).insert(db.Box(0, 0, 66000, 65325))
    bond.shapes(text).insert(db.Text("PAD", db.Trans(2000, 2000)))
    pad = lib.create_cell(f"{PAD}__bi_24t")
    pad.shapes(metal).insert(db.Box(0, 0, 75160, 350000))
    pad.insert(db.CellInstArray(bond.cell_index(), db.Trans(2000, 280000)))
    lib.write(str(library))

    die = root / "chip_top.gds"
    layout = db.Layout()
    layout.read(str(library))
    top = layout.create_cell(TOP)
    for trans in (db.Trans(26000, 26000), db.Trans(1, False, 500000, 26000)):
        top.insert(db.CellInstArray(pad.cell_index(), trans))
    layout.write(str(die))
    return db, library, die


def _rewrite(db, source: Path, target: Path, edit) -> None:
    layout = db.Layout()
    layout.read(str(source))
    edit(layout)
    layout.write(str(target))


@unittest.skipUnless(_klayout(), "no klayout module: run under the klt environment")
class ReadLayoutTests(unittest.TestCase):
    """``read_layout`` on a small die built with klayout: the pad hierarchy,
    every placement of the bond pad, and what a modified pad cell does."""

    # The bond pad's marker box under each placement of the pad: straight at
    # (26000, 26000), then a quarter turn about (500000, 26000).
    MARKER = (5040, 2290, 5340, 61600)
    PLACED = [(33040, 308290, 33340, 367600), (158400, 33040, 217710, 33340)]

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.db, self.library, self.die = _build(self.root)

    def layout(self, die=None, cells=("Bondpad_5LM",), top=TOP):
        return cup_census.read_layout(
            self.die if die is None else die, self.library, cells,
            top=top, pad_library=PAD, report="drc-cup.json", pdk_root=self.root,
        )

    def test_the_pad_hierarchy_is_read_and_found_unmodified(self):
        layout = self.layout()
        self.assertEqual((layout["top"], layout["dbu_um"]), (TOP, 0.001))
        self.assertEqual(layout["pad_cells"], ["Bondpad_5LM", f"{PAD}__bi_24t"])
        self.assertEqual(
            sorted(layout["pad_boxes"]),
            sorted([(26000, 26000, 101160, 376000), (150000, 26000, 500000, 101160)]),
        )
        self.assertEqual(layout["library"]["modified"], {})
        self.assertEqual(layout["library"]["path"], f"$PDK_ROOT/{self.library.name}")
        self.assertEqual(layout["library"]["sha256"], cup_census._digest(self.library))

    def test_every_placement_of_the_marker_cell_is_found(self):
        placements = self.layout()["placements"]["Bondpad_5LM"]
        self.assertEqual(
            sorted(placements), sorted([(1, 0, 0, 1, 28000, 306000), (0, 1, -1, 0, 220000, 28000)])
        )
        self.assertEqual(
            sorted(cup_census._apply(trans, self.MARKER) for trans in placements), self.PLACED
        )
        with_klayout = sorted(
            tuple(
                getattr(box, side)
                for side in ("left", "bottom", "right", "top")
            )
            for box in (
                self.db.Trans(28000, 306000) * self.db.Box(*self.MARKER),
                self.db.Trans(1, False, 220000, 28000) * self.db.Box(*self.MARKER),
            )
        )
        self.assertEqual(self.PLACED, with_klayout)

    def test_a_marker_under_every_placement_is_inside_its_pad(self):
        item = _item("Bondpad_5LM", self.MARKER)
        verdict = cup_census.census([item], self.layout(), {"rule": "CUP.3", "pad_library": PAD})
        self.assertEqual(verdict["outside"], [])
        self.assertEqual((verdict["flat"]["markers"], verdict["flat"]["distinct_geometries"]), (2, 2))

    def test_a_modified_pad_cell_is_reported(self):
        def add_metal(layout):
            layout.cell("Bondpad_5LM").shapes(layout.find_layer(81, 0)).insert(self.db.Box(61000, 2000, 63000, 3000))

        modified = self.root / "modified.gds"
        _rewrite(self.db, self.die, modified, add_metal)
        self.assertEqual(self.layout(die=modified)["library"]["modified"], {"Bondpad_5LM": ["layer 81/0 differs"]})

    def test_a_pad_cell_the_library_does_not_hold_is_reported(self):
        def add_cell(layout):
            extra = layout.create_cell("repo_metal")
            extra.shapes(layout.find_layer(81, 0)).insert(self.db.Box(0, 0, 100, 100))
            layout.cell(f"{PAD}__bi_24t").insert(self.db.CellInstArray(extra.cell_index(), self.db.Trans()))

        other = self.root / "other.gds"
        _rewrite(self.db, self.die, other, add_cell)
        self.assertEqual(self.layout(die=other)["library"]["modified"], {
            f"{PAD}__bi_24t": ["sub-cells differ"], "repo_metal": ["no such cell in the library"],
        })

    def test_a_missing_input_or_top_cell_is_an_error(self):
        with self.assertRaisesRegex(cup_census.CensusError, "no file at"):
            cup_census.read_layout(
                self.root / "absent.gds", self.library, (), top=TOP, pad_library=PAD, report="r"
            )
        with self.assertRaisesRegex(cup_census.CensusError, "has no cell nope"):
            self.layout(top="nope")


@unittest.skipUnless(_klayout(), "no klayout module: run under the klt environment")
class RunTests(unittest.TestCase):
    """``run`` and ``main`` on the small die: the verdict, and a census that
    cannot run is written as a failed one, never raised."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        _, self.library, self.die = _build(self.root)

    def report(self, items, **overrides):
        path = self.root / "drc-cup.json"
        document = {"status": "violations", "violation_count": len(items), "dbu_um": 0.001, "violations": items}
        path.write_text(json.dumps({**document, **overrides}))
        return path

    def pins(self, **census):
        return {**PINS, "diecheck": {"decks": DECKS, "cup_census": {
            "rule": "CUP.3", "report_items": 1, "flat_markers": 2, "flat_sha256": "0" * 64, **census}}}

    def test_run_reads_the_report_the_die_and_the_pin(self):
        report = self.report([_item("Bondpad_5LM", (5040, 2290, 5340, 61600))])
        verdict = cup_census.run(self.die, self.library, report, self.pins(), top=TOP)
        self.assertEqual(
            verdict["failures"],
            [f"the census found flat_sha256 {verdict['flat']['sha256']}, and pins " + "0" * 64],
        )
        verdict = cup_census.run(self.die, self.library, report, self.pins(flat_sha256=verdict["flat"]["sha256"]), top=TOP)
        self.assertTrue(verdict["pass"], verdict["failures"])
        self.assertEqual((verdict["flat"]["markers"], verdict["report"]["items"]), (2, 1))
        self.assertEqual(verdict["pin"], self.pins()["diecheck"]["cup_census"] | {"flat_sha256": verdict["flat"]["sha256"]})
        self.assertEqual(verdict["pad_library"], PAD)

    def test_a_report_that_counts_other_than_it_lists_or_in_other_units_is_an_error(self):
        report = self.report([], violation_count=3)
        with self.assertRaisesRegex(cup_census.CensusError, "counts 3 violations and lists 0"):
            cup_census.run(self.die, self.library, report, self.pins(), top=TOP)
        report = self.report([], dbu_um=0.0005)
        with self.assertRaisesRegex(cup_census.CensusError, "0.0005 um units"):
            cup_census.run(self.die, self.library, report, self.pins(), top=TOP)

    def test_a_pin_file_without_the_block_fails_the_census(self):
        pins = {key: value for key, value in PINS.items() if key != "diecheck"}
        report = self.report([])
        with self.assertRaisesRegex(cup_census.CensusError, "diecheck.cup_census"):
            cup_census.run(self.die, self.library, report, pins, top=TOP)

    def test_main_writes_a_failed_verdict_when_the_census_cannot_run(self):
        out = self.root / "cup-census.json"
        report = self.report([])
        argv = [str(self.root / "absent.gds"), str(self.library), "--report", str(report), "--out", str(out), "--top", TOP]
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            self.assertEqual(cup_census.main(argv), 0)
        self.assertIn("cup census pass=False", said.getvalue())
        verdict = json.loads(out.read_text())
        self.assertEqual((verdict["pass"], len(verdict["failures"])), (False, 1))
        self.assertIn("the census could not run: CensusError: no file at", verdict["failures"][0])

    def test_main_writes_the_verdict_of_a_die(self):
        out = self.root / "cup-census.json"
        report = self.report([_item("Bondpad_5LM", (5040, 2290, 5340, 61600))])
        argv = [str(self.die), str(self.library), "--report", str(report), "--out", str(out), "--top", TOP]
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            self.assertEqual(cup_census.main(argv), 0)
        self.assertIn("cup census pass=False", said.getvalue())
        verdict = json.loads(out.read_text())
        self.assertFalse(verdict["pass"])
        self.assertTrue(any("pins " in failure for failure in verdict["failures"]))


if __name__ == "__main__":
    unittest.main()
