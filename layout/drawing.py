"""The one shape-drawing helper every generator and selection script shares (issue #205).

A :class:`Pen` draws into one cell of one layout: a `box`, a centred `square`,
a Manhattan `wire` with its `hline` / `vline` spellings, and a text `label`,
each on the layout's own grid. Coordinates are normalised and shifted by the
pen's `offset`; a layer is a `(layer, datatype)` pair or a bare layer number at
datatype 0. A box drawn for a `net` is also remembered per net and layer, which
is the drawn-metal readback `layout/selection/route.py` records.
"""

import klayout.db as db

LABEL = (36, 10)


class Pen:
    """Shapes drawn into one cell of one layout."""

    def __init__(self, layout, cell, offset=(0, 0)):
        self.layout, self.cell, self.offset, self.nets = layout, cell, offset, {}

    def box(self, layer, x0, y0, x1, y1, net=None):
        info = layer if isinstance(layer, tuple) else (layer, 0)
        dx, dy = self.offset
        box = db.Box(min(x0, x1) + dx, min(y0, y1) + dy, max(x0, x1) + dx, max(y0, y1) + dy)
        self.cell.shapes(self.layout.layer(*info)).insert(box)
        if net is not None:
            self.nets.setdefault(net, {}).setdefault(info, db.Region()).insert(box)
        return box

    def square(self, layer, x, y, size, net=None):
        half = size // 2
        return self.box(layer, x - half, y - half, x + half, y + half, net)

    def wire(self, layer, start, end, width):
        """A Manhattan run of `width` whose ends reach `width / 2` past both points."""
        (x0, y0), (x1, y1) = start, end
        if x0 != x1 and y0 != y1:
            raise ValueError("A route must be Manhattan")
        half = width // 2
        return self.box(layer, min(x0, x1) - half, min(y0, y1) - half, max(x0, x1) + half,
                        max(y0, y1) + half)

    def hline(self, layer, x0, x1, y, width):
        return self.wire(layer, (x0, y), (x1, y), width)

    def vline(self, layer, y0, y1, x, width):
        return self.wire(layer, (x, y0), (x, y1), width)

    def label(self, name, x, y, layer=LABEL):
        info = layer if isinstance(layer, tuple) else (layer, 0)
        dx, dy = self.offset
        self.cell.shapes(self.layout.layer(*info)).insert(
            db.Text(name, db.Trans(x + dx, y + dy))
        )
