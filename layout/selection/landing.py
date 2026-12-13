"""The landing window the selection bus needs at every structure-macro pin (issue #113).

`bus-interface.json` reaches a DUT pin with one Via2 stub from a trunk on
`tracks.trunk_layer`, `tracks.width_um` wide. The pinned decks merge dummy metal
into drawn metal (`drc/generic_layers.rb` METAL_NAMES,
`lvs/rule_decks/layers_definitions.lvs`) and DM.n.3 keeps dummy metal 2.0 um from
drawn metal on its own layer. A macro whose density fill covers its pins hands
the integrator a DM.n.3 violation at every stub, and one fill square can touch
the stubs of two tracks a pitch apart. `window` reserves the band a stub lands
through at each pin and `trim` cuts every dummy-metal layer to it once the fill
has run, so the structure families trim alike instead of each deriving their own;
`over_cell` measures a cell's dummy metal, `clearance_evidence` records the cut and checks
the window from the same two views for each, `verify_committed` replays a record on the
committed stream, and `fill_stream` runs `fill_partitions.py`, renames `density_fill`,
optionally cuts the window, and writes the stream through `layout.gds.write_gds`
(issue #203). `trim` serves a fill cell at the top cell's origin; `placements` finds
every transform of a fill master a carrier shares, arrays and turned instances included,
and `trim_shared` cuts that master once by the union of the clearances its placements need
around drawn metal (issue #288).
The deck measures MetalTop's MT.1 and MT.4 on Metal5 dummy, and `sturdy` applies
that 0.44 um / 0.5625 um² floor across all four dummy layers so a cut piece left
under either goes whole rather than staying as a sliver (conservative on the
lower layers, trading a small extra dummy area for one layer-independent rule).

Prose: `layout/selection/README.md`, `design/resistors/README.md` and
`design/meanders/README.md`. Tests: `verification/test_landing.py`, the replays
in `design/resistors/verify.py` and `design/meanders/verify.py`, and the
committed-stream replays in the `verification/` suites, through `verify_committed`.
"""

from collections.abc import Mapping
import json
from pathlib import Path
import subprocess
import sys

import klayout.db as db

from layout import gds, lef
from layout.selection import bus_interface

DUMMY_METALS = ((34, 4), (42, 4), (46, 4), (81, 4))
DUMMY_SPACE_UM = 2.0
METALTOP_MIN_WIDTH_UM = 0.44
METALTOP_MIN_AREA_UM2 = 0.5625
METALS = {"Metal1": ((34, 0), (34, 4)), "Metal2": ((36, 0), (36, 4)), "Metal3": ((42, 0), (42, 4)),
          "Metal4": ((46, 0), (46, 4)), "Metal5": ((81, 0), (81, 4))}
REMOVED_TOLERANCE_UM2 = 0.001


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
    pins = {}
    for name, ports in lef.parse_macro(Path(path))["pins"].items():
        rects = [coords for _, kind, coords in ports if kind == "RECT"]
        if not rects:
            raise ValueError(f"{path}: the LEF pin {name} has no RECT")
        pins[name] = db.Box(*rects[0])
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


def over_cell(layout, cell, boxes, keepout=None):
    """Dummy metal over `boxes` (and under `keepout`, when given) and the metal density of
    `cell` in the loaded `layout`. `boxes` is either a sequence of boxes, whose `pin_coverage_pct`
    is the `[least, most]` share per layer, or a mapping of pad name to box, which needs `keepout`
    so `window_under_dummy_um2` is always reported and whose `pin_coverage_pct` is each pad's own
    share per layer."""
    dummy = dummy_regions(layout, cell)
    if isinstance(boxes, Mapping):
        if keepout is None:
            raise ValueError("over_cell: a mapping of named boxes needs the keepout")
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
        "density_percent": density(layout, cell),
        "dummy_um2": {layer: round(region.area() / 1e6, 3) for layer, region in dummy.items()},
    }
    if keepout is not None:
        view["window_under_dummy_um2"] = {layer: round((keepout & region).area() / 1e6, 3)
                                          for layer, region in dummy.items()}
    return view


def over_pins(path, boxes, keepout=None):
    """`over_cell` on the top cell of the stream at `path`."""
    layout = db.Layout()
    layout.read(str(path))
    return over_cell(layout, layout.top_cell(), boxes, keepout)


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


def verify_committed(layout, cell, boxes, evidence, bounds, *, outline=None, expected_hits=None,
                     max_fragment_ratio=None):
    """Replay the `clearance_evidence` record of `cell` on its committed stream, the record's own
    `untrimmed` view standing for the control stream: every dummy-metal layer is present, no pin
    of `boxes` and no part of the window grown around them (clipped to `outline`, the cell's
    extent unless given) is under dummy, and `over_cell` with `clearance_evidence` rebuilds the
    record from the stream. A producer may round the area `trim` returned once where
    `clearance_evidence` differences two rounded areas, so a rebuilt `removed_um2` may differ
    from the record by up to `REMOVED_TOLERANCE_UM2`; `density_bound_percent` is the producer's
    and is not rebuilt. The control must hold dummy inside the window on every layer, the cut
    may take no less than that and, when `max_fragment_ratio` is given, may drop beyond it no
    more than that share of what it removed, and afterwards no metal may be denser and Metal2
    must be unchanged; otherwise `cell.name` names the stream in the error."""
    prefix = f"{cell.name}: "
    dummy = dummy_regions(layout, cell)
    if sorted(dummy) != [name(layer) for layer in DUMMY_METALS]:
        raise ValueError(f"{prefix}the dummy-metal layers are {sorted(dummy)}, not "
                         f"{[name(layer) for layer in DUMMY_METALS]}")
    pad_boxes = list(boxes.values()) if isinstance(boxes, Mapping) else list(boxes)
    keepout = window(pad_boxes, cell.bbox() if outline is None else outline, tracks(), layout.dbu)
    after = over_cell(layout, cell, boxes, keepout)
    if after["pins_with_dummy"]:
        raise ValueError(f"{prefix}dummy metal covers {after['pins_with_dummy']} of {len(pad_boxes)} pins")
    left = {layer: area for layer, region in dummy.items() if (area := (keepout & region).area())}
    if left:
        raise ValueError(f"{prefix}the landing window still holds dummy metal: {left}")
    rebuilt = clearance_evidence(evidence["untrimmed"], after, boxes, keepout, tracks(), bounds,
                                 expected_hits=expected_hits, label=cell.name)
    recorded = {key: value for key, value in evidence.items() if key != "density_bound_percent"}
    drift = {key: (recorded.get(key), rebuilt.get(key)) for key in sorted(set(recorded) | set(rebuilt))
             if key != "removed_um2" and recorded.get(key) != rebuilt.get(key)}
    if drift:
        raise ValueError(f"{prefix}the landing record differs from the stream: {drift}")
    removed = evidence["removed_um2"]
    cut = {layer: (removed.get(layer), area) for layer, area in rebuilt["removed_um2"].items()
           if removed.get(layer) is None or round(abs(removed[layer] - area), 3) > REMOVED_TOLERANCE_UM2}
    if cut:
        raise ValueError(f"{prefix}the recorded cut differs from the dummy before and after it: {cut}")
    before = evidence["untrimmed"]
    for layer in rebuilt["removed_um2"]:
        area = removed[layer]
        held = before["window_under_dummy_um2"][layer]
        if held <= 0:
            raise ValueError(f"{prefix}the untrimmed control holds no {layer} dummy in the window")
        fragments = round(area - held, 3)
        if fragments < 0:
            raise ValueError(f"{prefix}the cut took less {layer} than the window held: {area} < {held}")
        if max_fragment_ratio is not None and fragments >= max_fragment_ratio * area:
            raise ValueError(f"{prefix}the cut dropped {fragments} um2 of {layer} beyond the window, "
                             f"more than {max_fragment_ratio:.0%} of the {area} it removed")
    control, trimmed = before["density_percent"], after["density_percent"]
    denser = {metal: (control[metal], pct) for metal, pct in trimmed.items() if pct > control[metal]}
    if denser:
        raise ValueError(f"{prefix}the cut left a metal denser than before: {denser}")
    if trimmed["Metal2"] != control["Metal2"]:
        raise ValueError(f"{prefix}the cut changed Metal2: {control['Metal2']} -> {trimmed['Metal2']}")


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


def placements(layout, cells, top=None):
    """Every transform that places each cell of `cells` below `top`, the top cell unless given.

    Returns, by cell index, the transforms from the cell to `top` in the order the instances
    are met: an array is one placement per element and an instance at any Manhattan angle or
    mirror is one too. A cell of `cells` not below `top` has no entry. Refuses a cell of
    `cells` placed at another angle than a multiple of 90°."""
    top = layout.top_cell() if top is None else top
    wanted = {cell.cell_index() for cell in cells}
    pending, holds = list(wanted), set(wanted)
    while pending:
        for parent in layout.cell(pending.pop()).each_parent_cell():
            if parent not in holds:
                holds.add(parent)
                pending.append(parent)
    found = {index: [] for index in wanted}

    def visit(cell, transform):
        for inst in cell.each_inst():
            if inst.cell_index not in holds:
                continue
            if inst.is_complex():
                raise ValueError(f"{inst.cell.name} is placed at another angle than a multiple of 90°")
            for local in inst.cell_inst.each_trans():
                here = transform * local
                if inst.cell_index in wanted:
                    found[inst.cell_index].append(here)
                visit(inst.cell, here)

    visit(top, db.Trans())
    return {index: found[index] for index in wanted if found[index]}


def trim_shared(layout, cell, transforms, top=None, layers=METALS):
    """Cut the drawn metal of its own layer out of every dummy-metal layer of the shared fill
    master `cell`, at every placement of `transforms`, the transforms from `cell` to `top` (the
    top cell unless given) that `placements` found. Returns the area each layer lost, in square
    database units, by layer name.

    The master is cut once, by the union of what its placements need: on each layer a dummy
    shape goes when drawn metal below `top` lies less than `DUMMY_SPACE_UM` from it at any
    placement, the distance the deck's DM.n.3 measures, and what the cut left under `sturdy`'s
    minimums goes whole. `layers` defaults to all five of `METALS`, Metal2's dummy included, where `trim`
    defaults to `DUMMY_METALS`, which leaves it out: the two defaults are not equivalent. `trim` takes one keepout for a cell at the top cell's origin; a cut
    made for one instance of a shared master alone would foul the wiring at another. Refuses a
    dummy shape that carries a label or is no polygon, and a cut that adds to a layer or leaves
    dummy inside a clearance."""
    top = layout.top_cell() if top is None else top
    gap = round(DUMMY_SPACE_UM / layout.dbu)
    removed = {}
    for drawn, dummy in layers.values():
        drawn_index, dummy_index = layout.find_layer(*drawn), layout.find_layer(*dummy)
        if drawn_index is None or dummy_index is None:
            continue
        shapes = cell.shapes(dummy_index)
        if shapes.is_empty():
            continue
        if any(s.prop_id or not (s.is_box() or s.is_polygon() or s.is_simple_polygon())
               for s in shapes.each()):
            raise ValueError(f"{cell.name} {name(dummy)}: a dummy shape is labelled or no polygon")
        original, clearance = db.Region(shapes), db.Region()
        bounds = original.bbox()
        for transform in transforms:
            window = bounds.transformed(transform).enlarged(gap)
            metal = db.Region(top.begin_shapes_rec_touching(drawn_index, window)) & db.Region(window)
            clearance += metal.transformed(transform.inverted()).sized(gap)
        clearance.merge()
        cut = original.not_overlapping(clearance) + sturdy(original.overlapping(clearance) - clearance,
                                                          layout.dbu)
        if not (cut - original).is_empty() or not (cut & clearance).is_empty():
            raise ValueError(f"{cell.name} {name(dummy)}: the cut adds dummy or leaves it inside a clearance")
        lost = (original - cut).area()
        if lost:
            shapes.clear()
            shapes.insert(cut)
            removed[name(dummy)] = lost
    return removed


def fill_stream(
    layout,
    top_name,
    dest,
    report_path,
    fill_script,
    *,
    unfilled,
    filled=None,
    pads=None,
    trim=True,
    dbu=None,
):
    """Run the pinned GF180 density-fill script on `layout`, scope its `density_fill`
    cell to `top_name`, optionally cut the landing window of `pads` out of its dummy
    metal, and write `dest` through `layout.gds.write_gds`. Pad boxes are in the
    input layout's database units.

    `unfilled` and `filled` (default `unfilled.with_name("filled.gds")`) are passed
    explicitly so the fill report preserves its recorded `"input"` and `"output"`
    basenames. `dest` may equal `filled`. Returns `(reloaded_layout, parsed_report)`.
    """
    unfilled = Path(unfilled)
    filled = unfilled.with_name("filled.gds") if filled is None else Path(filled)
    dest = Path(dest)
    report_path = Path(report_path)
    gds.write_gds(layout, unfilled, dbu=dbu)
    subprocess.run(
        [
            sys.executable,
            str(fill_script),
            "--input",
            str(unfilled),
            "--output",
            str(filled),
            "--top",
            top_name,
            "--report",
            str(report_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    back = db.Layout()
    back.read(str(filled))
    fill_cell = back.cell("density_fill")
    if fill_cell is None:
        raise ValueError(f"{top_name}: fill script did not emit a density_fill cell")
    fill_cell.name = f"{top_name}__density_fill"
    if trim and pads:
        boxes = list(pads.values()) if isinstance(pads, Mapping) else list(pads)
        if layout.dbu != back.dbu:
            to_fill_grid = db.ICplxTrans(layout.dbu / back.dbu)
            boxes = [box.transformed(to_fill_grid) for box in boxes]
        globals()["trim"](
            back,
            fill_cell,
            window(boxes, back.cell(top_name).bbox(), tracks(), back.dbu),
        )
    gds.write_gds(back, dest, dbu=dbu)
    return back, json.loads(report_path.read_text())
