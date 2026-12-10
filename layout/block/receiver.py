"""The oscillator receiver's mode control inside the block (Decision 0005).

``RO_READ`` enters the block at its south edge as one register-driven input
beside ``ADDR``, ``MEAS_EN`` and ``RO_EN``: the select register's ``SEL1[4]``,
which resets to 0, the current-measurement mode. It drives two loads, the ring
bank's ``read`` terminal and the input of one GF180 7-track ``inv_1`` on the
controller supply whose output is ``read_b``. ``RO_EN`` is not touched: it
still starts the selected ring in either mode.

Everything sits in the south margin under ``dut_ro_bank``, where the bank's
``read`` and ``read_b`` pins reach its south edge:

* ``RO_READ`` is a Metal2 stub from the south edge straight up into the
  bank's ``read`` pin, the rule every controller pin follows: 0.28 µm wide,
  under the label as far as the pin's own span at the edge allows, 0.2 µm
  into the pin.
* The inverter lies under the supply rings, mirrored so that its input faces
  the stub: a Metal2 arm reaches a Via1 on the input pin. Its output stripe
  stands under the bank's ``read_b`` pin, and a Metal2 stub rises from a Via1
  on the stripe into that pin.
* One ``filltie`` abuts the inverter on the west, so both well taps are within
  the 15 µm the 5 V tap rules allow. Via1 to Via4 stacks on the tap's
  followpins land on the VSS and VDD rings directly above; the VDD one crosses
  the gap between the rings on Metal2.

``plan`` derives every coordinate from the committed streams (the bank view's
labels, the cells' pin conductors) and ``draw`` streams it; ``abstracts``
writes the two cells' LEF abstracts for the DEF reader.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from layout.block import interface
from layout.block.macros import CONTROLLER, LAYOUT_DIR, Macro
from layout.records import sha256_file

PIN = "RO_READ"
COMPLEMENT = "RO_READ_B"
BANK = "dut_ro_bank"
LIB = "gf180mcu_fd_sc_mcu7t5v0__"
INVERTER = "ro_mode_inv"
TAP = "ro_mode_tap"
INVERTER_MASTER = LIB + "inv_1"
TAP_MASTER = LIB + "filltie"
DECISION = "spec/0005-oscillator-receiver-mode.md"
ORIENT = "FN"

METAL1, VIA1, METAL2, VIA2, METAL3, VIA3, METAL4, VIA4 = 34, 35, 36, 38, 42, 40, 46, 41
STUB_WIDTH_NM = 280
INTO_PIN_NM = 200
LABEL_Y_NM = 500
VIA_NM = 260
LAND_NM = 380
STACK_LAND_NM = 500
EDGE_MARGIN_NM = 20
GRID_NM = 5
ROW_Y_NM = 11_000
STACK_X_NM = 200
INPUT_PIN_Y_NM = 1_700
OUTPUT_STRIPE_Y_NM = 3_000
INTO_RING_NM = 600
_PIN_USE = {"I": ("INPUT", "SIGNAL"), "ZN": ("OUTPUT", "SIGNAL"), "VDD": ("INOUT", "POWER"), "VSS": ("INOUT", "GROUND")}


@dataclass(frozen=True)
class Cell:
    """One placed standard cell: its master, the block point its local origin
    maps to (the cell is mirrored about the vertical line through it) and its
    abstract size."""

    instance: str
    master: str
    origin_nm: tuple[int, int]
    size_nm: tuple[int, int]

    @property
    def lower_left_nm(self) -> tuple[int, int]:
        return self.origin_nm[0] - self.size_nm[0], self.origin_nm[1]

    @property
    def orientation(self) -> str:
        return ORIENT

    @property
    def transform(self):
        import klayout.db as db

        return db.Trans(db.Trans.M90, *self.origin_nm)

    def at(self, x: int, y: int) -> tuple[int, int]:
        """A point of the cell's own frame, in the block."""
        return self.origin_nm[0] - x, self.origin_nm[1] + y

    def box(self, box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        """A box of the cell's own frame, in the block."""
        left, bottom = self.at(box[2], box[1])
        right, top = self.at(box[0], box[3])
        return left, bottom, right, top


@dataclass(frozen=True)
class Plan:
    """The receiver as drawn: its cells, its wiring by layer and by cut, and
    the two bank labels it is built around."""

    cells: dict[str, Cell]
    read_nm: tuple[int, int]
    read_b_nm: tuple[int, int]
    edge_nm: int
    boxes: dict[int, tuple[tuple[int, int, int, int], ...]]
    cuts: dict[int, tuple[tuple[int, int, int, int], ...]]

    @property
    def stub(self) -> tuple[int, int, int, int]:
        return self.boxes[METAL2][0]

    def nets(self) -> dict[str, list[tuple[str, str]]]:
        """The DEF connections the drawing makes, beyond the controller's."""
        return {
            PIN: [(BANK, "read"), (INVERTER, "I")],
            COMPLEMENT: [(INVERTER, "ZN"), (BANK, "read_b")],
            "VDD": [(INVERTER, "VDD"), (TAP, "VDD")],
            "VSS": [(INVERTER, "VSS"), (TAP, "VSS")],
        }


def _grid(x: float) -> int:
    return round(x / GRID_NM) * GRID_NM


def _around(x: int, y: int):
    import klayout.db as db

    return db.Region(db.Box(x - 1, y - 1, x + 1, y + 1))


def _label(layout, cell, layer, name):
    found = [
        shape.text
        for shape in cell.shapes(layout.layer(*layer)).each()
        if shape.is_text() and shape.text.string == name
    ]
    if len(found) != 1:
        raise ValueError(f"{cell.name} carries {len(found)} {name} labels")
    return found[0]


def _conductor(layout, cell, name):
    """The one piece of the cell's Metal1 under its ``name`` label."""
    import klayout.db as db

    at = _label(layout, cell, (METAL1, 10), name)
    metal = db.Region(cell.begin_shapes_rec(layout.layer(METAL1, 0))).merged()
    under = metal.interacting(_around(at.x, at.y))
    if under.count() != 1:
        raise ValueError(f"{cell.name}.{name} sits on {under.count()} pieces of Metal1")
    return under, at


def _edge_span(layout, cell, name: str) -> tuple[int, int, int]:
    """Where the cell's Metal2 pin ``name`` spans where it meets the cell's
    south edge: its left, its right and the edge itself, in the cell's frame."""
    import klayout.db as db

    at = _label(layout, cell, (METAL2, 10), name)
    edge = cell.bbox().bottom
    metal = db.Region(cell.begin_shapes_rec(layout.layer(METAL2, 0))).merged()
    under = metal.interacting(_around(at.x, at.y))
    box = cell.bbox()
    strip = (under & db.Region(db.Box(box.left, edge, box.right, edge + INTO_PIN_NM))).merged()
    if strip.count() != 1:
        raise ValueError(f"{cell.name}.{name} covers {strip.count()} pieces at its south edge")
    return strip.bbox().left, strip.bbox().right, edge


def _column(region, x: int) -> tuple[int, int]:
    """Where the conductor spans at the column ``x``: its bottom and top."""
    import klayout.db as db

    box = region & db.Region(db.Box(x, -10_000, x + 1, 20_000))
    if box.count() != 1:
        raise ValueError(f"the conductor covers {box.count()} pieces at x = {x}")
    return box.bbox().bottom, box.bbox().top


def _size(layout, cell) -> tuple[int, int]:
    boxes = [shape.box for shape in cell.shapes(layout.layer(0, 0)).each() if shape.is_box()]
    if len(boxes) != 1:
        raise ValueError(f"{cell.name} draws {len(boxes)} abstract boxes")
    return boxes[0].width(), boxes[0].height()


def _box(region) -> tuple[int, int, int, int]:
    box = region.bbox()
    return box.left, box.bottom, box.right, box.top


def _centred(x: int, y: int, size: int) -> tuple[int, int, int, int]:
    return x - size // 2, y - size // 2, x + size // 2, y + size // 2


def _inside(inner, outer) -> bool:
    return inner[0] >= outer[0] and inner[1] >= outer[1] and inner[2] <= outer[2] and inner[3] <= outer[3]


def plan(placement, macros: dict[str, Macro]) -> Plan:
    """Where the receiver goes, read from the bank view and the controller's
    stream: the bank's two labels at the edge of the margin and the cells'
    pins."""
    import klayout.db as db

    bank = macros[BANK]
    if not bank.by_origin:
        raise ValueError(f"{BANK} is placed by its outline, not by its origin")
    views = db.Layout()
    views.read(str(bank.gds))
    cell = views.cell(BANK)
    bx, by = placement.macros[BANK]
    labels = {name: _label(views, cell, interface.METAL2_TEXT, name) for name in ("read", "read_b")}
    spans = {name: _edge_span(views, cell, name) for name in labels}
    if len({span[2] for span in spans.values()}) != 1 or max(span[2] for span in spans.values()) > INTO_PIN_NM:
        raise ValueError("the bank's read and read_b pins do not meet one south edge")

    def stub_x(name: str) -> int:
        """Where the stub into ``name`` is centred: under its label, as far as
        the pin's own span at the edge allows."""
        left, right, _ = spans[name]
        room = STUB_WIDTH_NM // 2 + EDGE_MARGIN_NM
        if right - left < 2 * room:
            raise ValueError(f"the bank's {name} pin is narrower than a stub at its edge")
        return _grid(min(max(labels[name].x, left + room), right - room))

    read_x, read_b_x, edge = bx + stub_x("read"), bx + stub_x("read_b"), by + spans["read"][2]

    library = db.Layout()
    library.read(str(macros[CONTROLLER].gds))
    inverter, tap = library.cell(INVERTER_MASTER), library.cell(TAP_MASTER)
    if inverter is None or tap is None:
        raise ValueError(f"the controller's stream does not hold {INVERTER_MASTER} and {TAP_MASTER}")
    output = _box(_conductor(library, inverter, "ZN")[0])
    input_ = _box(_conductor(library, inverter, "I")[0])
    inverter_cell = Cell(INVERTER, INVERTER_MASTER,
                         (read_b_x + (output[0] + output[2]) // 2, ROW_Y_NM), _size(library, inverter))
    tap_cell = Cell(TAP, TAP_MASTER, (inverter_cell.origin_nm[0] - inverter_cell.size_nm[0], ROW_Y_NM),
                    _size(library, tap))
    output_pin, input_pin = inverter_cell.box(output), inverter_cell.box(input_)
    output_via = (read_b_x, ROW_Y_NM + OUTPUT_STRIPE_Y_NM)
    input_via = (_grid((input_pin[0] + input_pin[2]) / 2), ROW_Y_NM + INPUT_PIN_Y_NM)
    for via, pin in ((output_via, output_pin), (input_via, input_pin)):
        if not _inside(_centred(*via, VIA_NM), pin):
            raise ValueError(f"the via at {via} falls off the inverter pin {pin}")

    stack_x = tap_cell.at(STACK_X_NM, 0)[0]
    bands = []
    for name in ("VSS", "VDD"):
        rail, _ = _conductor(library, tap, name)
        bands.append(tuple(tap_cell.at(STACK_X_NM, y)[1] for y in _column(rail, STACK_X_NM)))
    vss_y = bands[0][0] + (bands[0][1] - bands[0][0]) // 2
    vdd_y = bands[1][0] + (bands[1][1] - bands[1][0]) // 2
    ring_y = interface.RING_WIDTH_NM + interface.RING_SPACE_NM + INTO_RING_NM
    rings = ((0, interface.RING_WIDTH_NM),
             (interface.RING_WIDTH_NM + interface.RING_SPACE_NM,
              2 * interface.RING_WIDTH_NM + interface.RING_SPACE_NM))
    for cut, band in ((vss_y, rings[0]), (ring_y, rings[1])):
        if not band[0] + STACK_LAND_NM // 2 <= cut <= band[1] - STACK_LAND_NM // 2:
            raise ValueError(f"a supply stack at y = {cut} misses its ring")

    stub = (read_x - STUB_WIDTH_NM // 2, 0, read_x + STUB_WIDTH_NM // 2, edge + INTO_PIN_NM)
    arm = (input_via[0] - LAND_NM // 2, input_via[1] - STUB_WIDTH_NM // 2, stub[2],
           input_via[1] + STUB_WIDTH_NM // 2)
    output_stub = (read_b_x - STUB_WIDTH_NM // 2, output_via[1] - LAND_NM // 2,
                   read_b_x + STUB_WIDTH_NM // 2, edge + INTO_PIN_NM)
    vss_land, vdd_land = _centred(stack_x, vss_y, STACK_LAND_NM), _centred(stack_x, ring_y, STACK_LAND_NM)
    vdd_arm = (vdd_land[0], vdd_y - STACK_LAND_NM // 2, vdd_land[2], vdd_land[3])
    boxes = {
        METAL2: (stub, arm, _centred(*input_via, LAND_NM), _centred(*output_via, LAND_NM), output_stub,
                 vss_land, vdd_arm),
        METAL3: (vss_land, vdd_land),
        METAL4: (vss_land, vdd_land),
    }
    cuts = {
        VIA1: (_centred(*output_via, VIA_NM), _centred(*input_via, VIA_NM),
               _centred(stack_x, vss_y, VIA_NM), _centred(stack_x, vdd_y, VIA_NM)),
        VIA2: (_centred(stack_x, vss_y, VIA_NM), _centred(stack_x, ring_y, VIA_NM)),
        VIA3: (_centred(stack_x, vss_y, VIA_NM), _centred(stack_x, ring_y, VIA_NM)),
        VIA4: (_centred(stack_x, vss_y, VIA_NM), _centred(stack_x, ring_y, VIA_NM)),
    }
    where = {name: (bx + text.x, by + text.y) for name, text in labels.items()}
    return Plan({TAP: tap_cell, INVERTER: inverter_cell}, where["read"], where["read_b"], edge, boxes, cuts)


def draw(layout, top, plan: Plan) -> dict[str, list]:
    """Stream the plan: the two cells, the wiring and the ``RO_READ`` label;
    the boundary pin's boxes."""
    import klayout.db as db

    for cell in plan.cells.values():
        master = layout.cell(cell.master)
        if master is None:
            raise ValueError(f"the stream does not hold {cell.master}")
        top.insert(db.CellInstArray(master.cell_index(), cell.transform))
    for number, boxes in plan.boxes.items():
        for box in boxes:
            top.shapes(layout.layer(number, 0)).insert(db.Box(*box))
    for number, boxes in plan.cuts.items():
        for box in boxes:
            top.shapes(layout.layer(number, 0)).insert(db.Box(*box))
    top.shapes(layout.layer(*interface.METAL2_TEXT)).insert(db.Text(PIN, db.Trans(plan.read_nm[0], LABEL_Y_NM)))
    return {PIN: [db.Box(*plan.stub)]}


def describe(plan: Plan, macros: dict[str, Macro]) -> dict:
    """The manifest's record of the receiver: its cells, their source, the
    nets and the wiring, in nanometres."""
    source = macros[CONTROLLER].gds
    return {
        "decision": DECISION,
        "pin": PIN,
        "bank_pins_nm": {"read": list(plan.read_nm), "read_b": list(plan.read_b_nm)},
        "cells": {
            cell.instance: {
                "master": cell.master,
                "origin_nm": list(cell.origin_nm),
                "lower_left_nm": list(cell.lower_left_nm),
                "size_nm": list(cell.size_nm),
                "orientation": cell.orientation,
                "source": {"path": str(source.relative_to(LAYOUT_DIR.parent)), "sha256": sha256_file(source)},
            }
            for cell in plan.cells.values()
        },
        "nets": {net: [list(term) for term in terms] for net, terms in plan.nets().items()},
        "wiring_nm": {str(number): [list(box) for box in boxes] for number, boxes in sorted(plan.boxes.items())},
        "cuts_nm": {str(number): [list(box) for box in boxes] for number, boxes in sorted(plan.cuts.items())},
    }


def abstracts(directory: Path | None = None) -> dict[str, Path]:
    """LEF abstracts of the two cells, read from the controller's stream: each
    labelled Metal1 conductor is a pin, the rest is obstruction."""
    import klayout.db as db

    directory = directory or LAYOUT_DIR / "_work" / "block" / "views" / "lefs"
    directory.mkdir(parents=True, exist_ok=True)
    library = db.Layout()
    library.read(str(LAYOUT_DIR.parent / "flow" / "readout" / "cryo_char_ctrl.gds"))
    metal_layer = library.layer(METAL1, 0)
    written = {}
    for master in (INVERTER_MASTER, TAP_MASTER):
        cell = library.cell(master)
        width, height = _size(library, cell)
        metal = db.Region(cell.begin_shapes_rec(metal_layer)).merged()
        lines = [
            "VERSION 5.8 ;",
            'BUSBITCHARS "[]" ;',
            'DIVIDERCHAR "/" ;',
            f"MACRO {master}",
            "  CLASS CORE ;",
            "  ORIGIN 0.000 0.000 ;",
            f"  SIZE {width / 1000:.3f} BY {height / 1000:.3f} ;",
            "  SYMMETRY X Y ;",
        ]
        pinned = db.Region()
        names = sorted(shape.text.string for shape in cell.shapes(library.layer(METAL1, 10)).each() if shape.is_text())
        for name in names:
            if name not in _PIN_USE:
                raise ValueError(f"{master} carries a {name} label, which is not a receiver pin")
            under, _ = _conductor(library, cell, name)
            direction, use = _PIN_USE[name]
            lines.extend([f"  PIN {name}", f"    DIRECTION {direction} ;", f"    USE {use} ;", "    PORT",
                          "      LAYER Metal1 ;"])
            for part in under.decompose_trapezoids():
                box = part.bbox()
                if part.area() != box.area():
                    raise ValueError(f"{master}.{name} does not decompose into rectangles")
                lines.append(f"      RECT {box.left / 1000:.3f} {box.bottom / 1000:.3f} "
                             f"{box.right / 1000:.3f} {box.top / 1000:.3f} ;")
                pinned.insert(box)
            lines.extend(["    END", f"  END {name}"])
        rest = (metal - pinned).merged()
        if not rest.is_empty():
            lines.extend(["  OBS", "    LAYER Metal1 ;"])
            for part in rest.decompose_trapezoids():
                box = part.bbox()
                if part.area() != box.area():
                    raise ValueError(f"{master}'s unpinned Metal1 does not decompose into rectangles")
                lines.append(f"    RECT {box.left / 1000:.3f} {box.bottom / 1000:.3f} "
                             f"{box.right / 1000:.3f} {box.top / 1000:.3f} ;")
            lines.append("  END")
        lines.extend([f"END {master}", "END LIBRARY"])
        path = directory / f"{master}.lef"
        path.write_text("\n".join(lines) + "\n")
        written[master] = path
    return written
