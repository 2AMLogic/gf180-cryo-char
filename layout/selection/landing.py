"""The landing window the selection bus needs at every structure-macro pin (issue #113).

`bus-interface.json` reaches a DUT pin with one Via2 stub from a trunk on
`tracks.trunk_layer`, `tracks.width_um` wide. The pinned decks merge dummy metal
into drawn metal (`drc/generic_layers.rb` METAL_NAMES,
`lvs/rule_decks/layers_definitions.lvs`) and DM.n.3 keeps dummy metal 2.0 um from
drawn metal on its own layer. A macro whose density fill covers its pins hands
the integrator a DM.n.3 violation at every stub, and one fill square can touch
the stubs of two tracks a pitch apart. `window` reserves the band a stub lands
through at each pin and `trim` cuts every dummy-metal layer to it once the fill
has run, so the structure families trim alike instead of each deriving their own, and
`clearance_evidence` records the cut and checks the window from the same two views for each.
The deck measures MetalTop's MT.1 and MT.4 on Metal5 dummy, and `sturdy` applies
that 0.44 um / 0.5625 um² floor across all four dummy layers so a cut piece left
under either goes whole rather than staying as a sliver (conservative on the
lower layers, trading a small extra dummy area for one layer-independent rule).

Prose: `layout/selection/README.md`, `design/resistors/README.md` and
`design/meanders/README.md`. Tests: `verification/test_landing.py`, the replays
in `design/resistors/verify.py` and `design/meanders/verify.py`, and the
committed-stream checks in `verification/test_resistors.py` and
`verification/test_meanders.py`.
"""

from collections.abc import Mapping
from pathlib import Path
import re

import klayout.db as db

from layout.selection import bus_interface

DUMMY_METALS = ((34, 4), (42, 4), (46, 4), (81, 4))
DUMMY_SPACE_UM = 2.0
METALTOP_MIN_WIDTH_UM = 0.44
METALTOP_MIN_AREA_UM2 = 0.5625
METALS = {"Metal1": ((34, 0), (34, 4)), "Metal2": ((36, 0), (36, 4)), "Metal3": ((42, 0), (42, 4)),
          "Metal4": ((46, 0), (46, 4)), "Metal5": ((81, 0), (81, 4))}
LEF_PIN = re.compile(r"^  PIN (\S+)\s*$")
LEF_RECT = re.compile(r"^\s+RECT ([\d.]+) ([\d.]+) ([\d.]+) ([\d.]+) ;")


def tracks():
    """The bus track contract every window is sized from."""
    return bus_interface.load()["tracks"]


def name(layer):
    return f"{layer[0]}/{layer[1]}"


def clearance(track, dbu=0.001):
    """How far beyond a pin the dummy stays clear: the trunk's half width plus
    DM.n.3, so a trunk centred anywhere on the pin clears the dummy."""
    return round((track["width_um"] / 2 + DUMMY_SPACE_UM) / dbu)


def window(pin_boxes, outline, track, dbu=0.001):
    """The region of `outline` no dummy metal may occupy: every declared pin box
    grown by `clearance` and clipped to the outline."""
    keep = db.Region()
    for box in pin_boxes:
        keep += db.Region(box).sized(clearance(track, dbu))
    return (keep & db.Region(outline)).merged()


def lef_pins(path):
    """Every LEF PIN's first RECT, in database units of 1 nm, keyed by pin name."""
    pins, current = {}, None
    for line in Path(path).read_text().splitlines():
        head = LEF_PIN.match(line)
        if head:
            current = head.group(1)
        rect = LEF_RECT.match(line)
        if rect and current and current not in pins:
            pins[current] = db.Box(*(round(float(v) * 1000) for v in rect.groups()))
    return pins


def dummy_regions(layout, top, layers=DUMMY_METALS):
    """The flattened dummy regions under `top`, by layer name."""
    return {name(layer): db.Region(layout.begin_shapes(top, layout.layer(*layer)))
            for layer in layers if layout.find_layer(*layer) is not None}


def covered(boxes, dummy):
    """How many of `boxes` have dummy metal over them, and the share of each
    box under each dummy layer, in percent, by layer name."""
    boxes = [db.Region(box) for box in boxes]
    shares = {label: [100 * (box & region).area() / box.area() for box in boxes]
              for label, region in dummy.items()}
    hits = sum(any(shares[label][i] for label in shares) for i in range(len(boxes)))
    return hits, shares


def density(layout, top):
    """Drawn plus dummy coverage of the top cell's extent, in percent, by the
    fill report's layer names."""
    extent = db.Region(top.bbox()).area()

    def area(layer):
        index = layout.find_layer(*layer)
        return db.Region(layout.begin_shapes(top, index)).area() if index is not None else 0

    return {label: round(100 * (area(drawn) + area(dummy)) / extent, 2)
            for label, (drawn, dummy) in METALS.items()}


def over_pins(path, boxes, keepout=None):
    """Dummy metal over `boxes` (and under `keepout`, when given) and the metal density of the
    stream at `path`. `boxes` is either a sequence of boxes, whose `pin_coverage_pct` is the
    `[least, most]` share per layer, or a mapping of pad name to box, which needs `keepout` so
    `window_under_dummy_um2` is always reported and whose `pin_coverage_pct` is each pad's own
    share per layer."""
    layout = db.Layout()
    layout.read(str(path))
    top = layout.top_cell()
    dummy = dummy_regions(layout, top)
    if isinstance(boxes, Mapping):
        if keepout is None:
            raise ValueError("over_pins: a mapping of named boxes needs the keepout")
        pads = list(boxes.items())
        hits, shares = covered([box for _, box in pads], dummy)
        coverage = {layer: {name: round(v, 2) for (name, _), v in zip(pads, vals)}
                    for layer, vals in shares.items()}
    else:
        hits, shares = covered(boxes, dummy)
        coverage = {layer: [round(min(v), 2), round(max(v), 2)] for layer, v in shares.items()}
    view = {
        "pins_with_dummy": hits,
        "pin_coverage_pct": coverage,
        "density_percent": density(layout, top),
        "dummy_um2": {layer: round(region.area() / 1e6, 3) for layer, region in dummy.items()},
    }
    if keepout is not None:
        view["window_under_dummy_um2"] = {layer: round((keepout & region).area() / 1e6, 3)
                                          for layer, region in dummy.items()}
    return view


def clearance_evidence(before, after, boxes, keepout, track, bounds, expected_hits=None, label=""):
    """The landing evidence every structure records around `trim`: `over_pins` views of the
    untrimmed control (`before`) and the committed stream (`after`) over `boxes` and `keepout`,
    the dummy area the cut removed per layer, the window's area and the clearance. Dummy must
    cover `expected_hits` of the pins on `before` (every box unless given) and no pin or window
    on `after`, and every metal's density on `after` must meet its bound in `bounds` (by fill
    report layer name); otherwise `label` names the stream in the error."""
    removed = {layer: round(before["dummy_um2"][layer] - after["dummy_um2"][layer], 3)
               for layer in after["dummy_um2"]}
    prefix = f"{label}: " if label else ""
    if (before["pins_with_dummy"] != (len(boxes) if expected_hits is None else expected_hits)
            or after["pins_with_dummy"] or any(after["window_under_dummy_um2"].values())):
        raise ValueError(f"{prefix}the landing window is not clear at every pin: {after}")
    low = {layer: pct for layer, pct in after["density_percent"].items() if pct < bounds[layer]}
    if low:
        raise ValueError(f"{prefix}the trim took a metal under its density bound: {low}")
    return {"clearance_nm": clearance(track),
            "layers": [list(layer) for layer in DUMMY_METALS], "pins": len(boxes),
            "window_um2": round(keepout.area() * 1e-6, 3), "removed_um2": removed,
            "untrimmed": before, "trimmed": after}


def sturdy(pieces, dbu):
    """The pieces that clear MetalTop's MT.1 and MT.4 (variant D: no edge pair
    closer than 0.44 um and at least 0.5625 um²). The deck measures those rules
    on Metal5 dummy (`81/4`); `trim` applies the same conservative floor to
    `34/4`, `42/4` and `46/4` as well so a cut piece under either goes whole
    rather than staying as a sliver."""
    width = round(METALTOP_MIN_WIDTH_UM / dbu)
    area = round(METALTOP_MIN_AREA_UM2 / dbu ** 2)
    out = db.Region()
    for piece in pieces.each():
        if piece.area() >= area and db.Region(piece).width_check(width).is_empty():
            out.insert(piece)
    return out


def trim(layout, cell, keepout, layers=DUMMY_METALS):
    """Cut `keepout` (in top-cell coordinates) out of every dummy-metal layer of
    `cell` and drop what the cut left under `sturdy`'s minimums; return the area
    removed per layer, in square database units, by layer name. `cell` must be
    the top cell itself or instantiated only at the top cell's origin."""
    parents = list(cell.each_parent_inst())
    if not parents and len(layout.top_cells()) > 1:
        raise ValueError(f"{cell.name}: fill cell is not instantiated in the top cell")
    for parent in parents:
        inst = parent.child_inst()
        if inst.size() != 1 or inst.cplx_trans != db.ICplxTrans() \
                or list(layout.cell(parent.parent_cell_index()).each_parent_inst()):
            raise ValueError(f"{cell.name}: fill instance is not at the top cell's origin")
    removed = {}
    for layer in layers:
        index = layout.find_layer(*layer)
        if index is None:
            continue
        shapes = cell.shapes(index)
        before = db.Region(shapes)
        after = sturdy(before - keepout, layout.dbu)
        removed[name(layer)] = (before - after).area()
        if removed[name(layer)]:
            shapes.clear()
            shapes.insert(after)
    return removed
