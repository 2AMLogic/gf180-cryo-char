"""The shared drawing helper (issue #205): one `Pen` for every generator and
selection script, drawing the bytes the four classes it replaces drew --
normalised, shifted by its offset, on a `(layer, datatype)` pair or a bare layer
number -- and remembering a box by its net for the routing record. No generator
carries its own copy."""

import re
import unittest
from pathlib import Path

import klayout.db as db

from layout.drawing import LABEL, Pen

REPO = Path(__file__).resolve().parents[1]
METAL2, VIA2 = (36, 0), (38, 0)


def boxes(layout, cell, layer):
    return sorted((s.box.left, s.box.bottom, s.box.right, s.box.top)
                  for s in cell.shapes(layout.layer(*layer)).each() if s.is_box())


def label_at(layout, cell, layer):
    text = next(cell.shapes(layout.layer(*layer)).each()).text
    return text.string, text.trans.disp.x, text.trans.disp.y


class SharedPen(unittest.TestCase):
    def setUp(self):
        self.layout = db.Layout()
        self.layout.dbu = 0.001
        self.cell = self.layout.create_cell("c")
        self.pen = Pen(self.layout, self.cell)

    def test_box_is_normalised_and_returned(self):
        box = self.pen.box(METAL2, 30, 40, 10, 20)
        self.assertEqual((box.left, box.bottom, box.right, box.top), (10, 20, 30, 40))
        self.assertEqual(boxes(self.layout, self.cell, METAL2), [(10, 20, 30, 40)])

    def test_a_bare_layer_number_is_datatype_zero(self):
        self.pen.box(36, 0, 0, 10, 10)
        self.assertEqual(boxes(self.layout, self.cell, METAL2), [(0, 0, 10, 10)])
        self.assertEqual(boxes(self.layout, self.cell, (36, 4)), [])

    def test_square_is_centred_on_half_the_size(self):
        self.pen.square(VIA2, 100, 200, 260)
        self.assertEqual(boxes(self.layout, self.cell, VIA2), [(-30, 70, 230, 330)])

    def test_wire_reaches_half_its_width_past_both_ends(self):
        self.pen.wire(METAL2, (0, 0), (1000, 0), 400)
        self.assertEqual(boxes(self.layout, self.cell, METAL2), [(-200, -200, 1200, 200)])

    def test_a_diagonal_wire_is_refused(self):
        with self.assertRaisesRegex(ValueError, "Manhattan"):
            self.pen.wire(METAL2, (0, 0), (100, 100), 400)
        self.assertEqual(boxes(self.layout, self.cell, METAL2), [])

    def test_hline_and_vline_are_the_wire_spelled_by_axis(self):
        self.pen.hline(METAL2, 1000, 0, 500, 400)
        self.pen.vline(METAL2, 0, 1000, 1500, 400)
        self.assertEqual(boxes(self.layout, self.cell, METAL2),
                         [(-200, 300, 1200, 700), (1300, -200, 1700, 1200)])

    def test_label_names_a_point_on_the_metal2_pin_layer(self):
        self.assertEqual(LABEL, (36, 10))
        self.pen.label("F1_465", 10, 20)
        self.assertEqual(label_at(self.layout, self.cell, LABEL), ("F1_465", 10, 20))

    def test_label_takes_another_layer(self):
        self.pen.label("vdd", 10, 20, layer=(42, 10))
        self.assertEqual(self.cell.shapes(self.layout.layer(*LABEL)).size(), 0)
        self.assertEqual(label_at(self.layout, self.cell, (42, 10)), ("vdd", 10, 20))

    def test_label_accepts_a_bare_layer_number(self):
        self.pen.label("probe", 10, 20, layer=42)
        self.assertEqual(self.cell.shapes(self.layout.layer(*LABEL)).size(), 0)
        self.assertEqual(label_at(self.layout, self.cell, (42, 0)), ("probe", 10, 20))
        self.assertEqual(self.cell.shapes(self.layout.layer(42, 10)).size(), 0)

    def test_the_offset_shifts_every_box_and_label(self):
        pen = Pen(self.layout, self.cell, offset=(7000, 6000))
        pen.box(METAL2, 0, 0, 10, 10)
        pen.label("a", 1, 2)
        self.assertEqual(boxes(self.layout, self.cell, METAL2), [(7000, 6000, 7010, 6010)])
        self.assertEqual(label_at(self.layout, self.cell, LABEL), ("a", 7001, 6002))

    def test_a_box_with_a_net_is_remembered_per_net_and_layer(self):
        self.pen.box(METAL2, 0, 0, 10, 10, net="S1")
        self.pen.square(VIA2, 100, 100, 260, net="S1")
        self.pen.box(METAL2, 20, 20, 30, 30)
        self.assertEqual(sorted(self.pen.nets), ["S1"])
        self.assertEqual(sorted(self.pen.nets["S1"]), sorted([METAL2, VIA2]))
        self.assertEqual(self.pen.nets["S1"][METAL2].bbox(), db.Box(0, 0, 10, 10))
        self.assertEqual(self.pen.nets["S1"][VIA2].bbox(), db.Box(-30, -30, 230, 230))
        self.assertEqual(boxes(self.layout, self.cell, METAL2), [(0, 0, 10, 10), (20, 20, 30, 30)])

    def test_no_net_leaves_the_record_empty(self):
        self.pen.box(METAL2, 0, 0, 10, 10, net=None)
        self.assertEqual(self.pen.nets, {})


class OneDrawingHelper(unittest.TestCase):
    """No generator or selection script carries its own drawing class: each one
    the issue names imports the shared `Pen`."""

    USERS = ("design/isolated-fets/generate.py", "layout/selection/route.py",
             "layout/selection/switch_banks.py", "design/meanders/generate.py",
             "design/diodes/generate.py", "design/bank/generate.py")

    def test_every_user_imports_the_shared_pen(self):
        for path in self.USERS:
            source = (REPO / path).read_text()
            with self.subTest(path=path):
                self.assertIsNone(re.search(r"^class (Pen|Drawer)\b", source, re.M))
                self.assertIn("from layout.drawing import Pen", source)


if __name__ == "__main__":
    unittest.main()
