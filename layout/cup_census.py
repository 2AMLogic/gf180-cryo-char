"""The CUP census of the die check (issue #91).

The wafer.space precheck switches the GF180D deck's ``cup`` deck off
(``decks=all,-antenna,-density,-cup`` in its KLayout DRC stage, then
``density`` and ``antenna`` as their own stages): the foundry's own
``gf180mcu_fd_io`` pad cells draw Metal5 slots inside the bond pad that rule
``CUP.3`` flags. By the operator ruling of 2026-12-05 the die check passes on
the precheck's deck set and keeps the CUP deck running as a pinned census. It
fails if any CUP marker lies outside the unmodified pad cells, or if the flat
digest of the stock pad ring's markers changes. Metal this repository draws
under a pad is still caught: it adds a marker.

A KLayout deep-mode report lists each marker once, in the frame of the cell
that holds it, however many times that cell is placed (the 58 markers in
``Bondpad_5LM``, which every pad holds, stand for 58 markers in each of the
74 pads). The census flattens it the way a flat run reports: every marker is
taken through every placement of its cell under the top cell. The pin holds
that flat list, so the verdict does not depend on where in the hierarchy a
run chose to report a marker.

Three steps, so the heavy read happens once and the result is reviewable::

    python3 -m layout.cup_census GDS LIBRARY.gds --report drc-cup.json --out cup-census.json

``read_layout`` reads the die and the foundry library with klayout;
``census`` is the verdict, on plain data; ``main`` writes a failed verdict
rather than raising, so a die check that reaches its summary always has one.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

if __name__ == "__main__" and not __package__:
    # Direct file invocation puts layout/ on sys.path. Add its parent for package imports.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from layout import toolchain_pin
from layout.records import sha256_file as _digest

SCHEMA = "gf180-cryo-char.layout.cup-census/1"
# The drawn layers the deck's cup rules read (gf180mcu.drc: rule_decks/cup.rb
# over generic_layers.rb): the pad opening, the guard-ring mark and Metal1 to
# Metal5. The census's "unmodified" compares exactly these.
CUP_LAYERS = ((37, 0), (167, 5), (34, 0), (36, 0), (42, 0), (46, 0), (81, 0))
# How many of each finding cup-census.json lists.
LISTED = 20
IDENTITY = (1, 0, 0, 1, 0, 0)


class CensusError(RuntimeError):
    """The census cannot describe the die; nothing is decided."""


def _apply(trans: tuple, box: tuple) -> tuple:
    """``box`` under a placement ``(a, b, c, d, x, y)``: the klayout
    transform's two axis images and its displacement, so a point maps to
    ``(a * px + c * py + x, b * px + d * py + y)``."""
    a, b, c, d, x, y = trans
    left, bottom, right, top = box
    points = [
        (a * px + c * py + x, b * px + d * py + y)
        for px, py in ((left, bottom), (right, bottom), (right, top), (left, top))
    ]
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def _contains(outer: tuple, inner: tuple) -> bool:
    return outer[0] <= inner[0] and outer[1] <= inner[1] and outer[2] >= inner[2] and outer[3] >= inner[3]


def _line(record: tuple) -> str:
    rule, left, bottom, right, top = record
    return f"{rule}\t{left}\t{bottom}\t{right}\t{top}"


def flat_digest(records: list[tuple]) -> str:
    """SHA-256 of the sorted flat records: every marker occurrence once, as
    ``rule``, then its box in the top cell's database units."""
    return hashlib.sha256("\n".join(sorted(_line(r) for r in records)).encode()).hexdigest()


def _box(item: dict) -> tuple:
    box = item["bbox"]
    return (box["left"], box["bottom"], box["right"], box["top"])


def _describe(record: tuple) -> dict:
    rule, left, bottom, right, top = record
    return {"rule": rule, "bbox": {"left": left, "bottom": bottom, "right": right, "top": top}}


def _owned_by_pad(item: dict, pad_prefix: str) -> bool:
    """Whether klt placed a top-cell marker inside one pad instance: its
    ``source_path`` is the chain of cells from the top cell's own child down,
    and the first is the pad."""
    path = item.get("source_path")
    return bool(path) and str(path[0]).startswith(pad_prefix)


def census(items: list[dict], layout: dict, pin: dict) -> dict:
    """The census verdict.

    ``items`` are the CUP deck report's violations, ``layout`` what
    :func:`read_layout` found in the die and its library, and ``pin`` the
    ``cup_census`` block of ``layout/toolchain.json``. The census passes when
    the deck reports nothing but the pinned rule, every marker is reported
    inside the pad hierarchy or placed by klt inside one pad instance, the
    pad hierarchy is unmodified, every flat marker lies inside a pad
    instance, and the pinned counts and digest are what the run found.
    """
    top = layout["top"]
    prefix = layout["pad_prefix"]
    rule = pin["rule"]
    failures: list[str] = []
    pad_cells = set(layout["pad_cells"])

    rule_counts = dict(sorted(Counter(item["rule"] for item in items).items()))
    foreign = {name: count for name, count in rule_counts.items() if name != rule}
    if foreign:
        failures.append(
            f"the CUP deck reports {sum(foreign.values())} marker(s) under rules other than "
            f"{rule}: {json.dumps(foreign, sort_keys=True)}"
        )

    by_cell = dict(sorted(Counter(item["cell"] for item in items).items()))
    alien = {cell: count for cell, count in by_cell.items() if cell != top and cell not in pad_cells}
    if alien:
        failures.append(
            f"{sum(alien.values())} marker(s) are reported in cells outside the {prefix}* pad "
            f"hierarchy: {json.dumps(alien, sort_keys=True)}"
        )
    unattributed = [
        _describe((item["rule"], *_box(item)))
        for item in items
        if item["cell"] == top and not _owned_by_pad(item, prefix)
    ]
    if unattributed:
        failures.append(
            f"{len(unattributed)} marker(s) in {top} are not inside one {prefix}* pad instance"
        )

    modified = layout["library"]["modified"]
    if modified:
        failures.append(
            f"{len(modified)} cell(s) of the pad hierarchy differ from the foundry library: "
            f"{json.dumps(dict(list(modified.items())[:LISTED]), sort_keys=True)}"
        )

    flat: list[tuple] = []
    unplaced: Counter = Counter()
    for item in items:
        if item["cell"] == top:
            placements = [IDENTITY]
        else:
            placements = layout["placements"].get(item["cell"]) or []
            if not placements:
                unplaced[item["cell"]] += 1
        for trans in placements:
            flat.append((item["rule"], *_apply(trans, _box(item))))
    if unplaced:
        failures.append(
            f"markers are reported in cells {top} does not place: "
            f"{json.dumps(dict(sorted(unplaced.items())))}"
        )
    outside = [record for record in flat if not any(_contains(pad, record[1:]) for pad in layout["pad_boxes"])]
    if outside:
        failures.append(
            f"{len(outside)} of the {len(flat)} flat marker(s) lie outside every {prefix}* pad instance"
        )

    found = {
        "report_items": len(items),
        "flat_markers": len(flat),
        "flat_sha256": flat_digest(flat),
    }
    for key, expected in pin.items():
        if key in found and found[key] != expected:
            failures.append(f"the census found {key} {found[key]}, and pins {expected}")

    return {
        "schema": SCHEMA,
        "pass": not failures,
        "rule": rule,
        "pad_library": layout["pad_library"],
        "top": top,
        "report": {
            "path": layout["report"],
            "dbu_um": layout["dbu_um"],
            "items": len(items),
            "rule_counts": rule_counts,
            "by_cell": by_cell,
        },
        "pads": {
            "instances": len(layout["pad_boxes"]),
            "hierarchy_cells": len(pad_cells),
        },
        "flat": {
            "markers": found["flat_markers"],
            "distinct_geometries": len(set(flat)),
            "sha256": found["flat_sha256"],
        },
        "library": {
            "path": layout["library"]["path"],
            "sha256": layout["library"]["sha256"],
            "cells": layout["library"]["cells"],
            "compared": len(pad_cells),
            "layers": [list(layer) for layer in CUP_LAYERS],
            "modified": modified,
        },
        "pin": {key: value for key, value in pin.items() if key in (*found, "rule")},
        "failures": failures,
        "outside": [_describe(record) for record in sorted(outside)[:LISTED]],
        "unattributed": unattributed[:LISTED],
    }


def _shape_signature(cell, layer: tuple) -> list:
    """The cell's own shapes on ``layer``: polygon hulls and texts, sorted."""
    index = cell.layout().find_layer(*layer)
    shapes = []
    if index is not None:
        for shape in cell.shapes(index).each():
            if shape.is_text():
                shapes.append(("text", shape.text.string, shape.text_trans.disp.x, shape.text_trans.disp.y))
            else:
                shapes.append(("polygon",) + tuple((p.x, p.y) for p in shape.polygon.each_point_hull()))
    return sorted(shapes)


def _instances(cell) -> list:
    """The cell's sub-cells: each child's name and placement, sorted."""
    return sorted((inst.cell.name, inst.trans.to_s()) for inst in cell.each_inst())


def _placements(top_cell, target: str, parents: dict) -> list:
    """Every transform ``target`` sits under in ``top_cell``, as the
    placement tuple :func:`_apply` reads.

    Only cells with a path down to ``target`` are walked, so a cell placed
    thousands of times under cells of no other interest costs nothing.
    """
    import klayout.db as db

    reach = {target}
    stack = [target]
    while stack:
        for parent in parents.get(stack.pop(), ()):
            if parent not in reach:
                reach.add(parent)
                stack.append(parent)
    found = []

    def walk(cell, trans):
        for inst in cell.each_inst():
            composed = trans * inst.trans
            if inst.cell.name == target:
                found.append(_placement(composed))
            elif inst.cell.name in reach:
                walk(inst.cell, composed)

    walk(top_cell, db.Trans())
    return found


def _placement(trans) -> tuple:
    """A klayout transform as ``(a, b, c, d, x, y)``: where its unit axes
    land and where it moves the origin."""
    import klayout.db as db

    ex = trans * db.Point(1, 0) - trans.disp
    ey = trans * db.Point(0, 1) - trans.disp
    return (ex.x, ex.y, ey.x, ey.y, trans.disp.x, trans.disp.y)


def _box_of(trans, box) -> tuple:
    """``box`` under klayout ``trans``, as ``(left, bottom, right, top)``."""
    moved = trans * box
    return (moved.left, moved.bottom, moved.right, moved.top)


def read_layout(
    gds: Path,
    library: Path,
    cells,
    *,
    top: str,
    pad_library: str,
    report: str,
    pdk_root: Path | None = None,
) -> dict:
    """What the census needs from the die and from the foundry library.

    The pad instances are the top cell's instances of ``pad_library``'s cells
    (``<pad_library>__*``); the pad hierarchy is every cell under them. A
    hierarchy cell is unmodified when the library holds a cell of that name
    whose own shapes on the CUP layers and whose sub-cells are the same.
    ``cells`` are the cells the CUP report names; each gets its placements
    under the top cell. Needs the ``klayout`` module.
    """
    import klayout.db as db

    for path in (gds, library):
        if not Path(path).is_file():
            raise CensusError(f"no file at {path}")
    die = db.Layout()
    die.read(str(gds))
    top_cell = die.cell(top)
    if top_cell is None:
        raise CensusError(f"{gds} has no cell {top}")
    prefix = pad_library + "__"

    parents: dict = {}
    for cell in die.each_cell():
        for inst in cell.each_inst():
            parents.setdefault(inst.cell.name, set()).add(cell.name)

    pad_boxes = []
    hierarchy = set()
    stack = []
    for inst in top_cell.each_inst():
        if inst.cell.name.startswith(prefix):
            pad_boxes.append(_box_of(inst.trans, inst.cell.bbox()))
            if inst.cell.name not in hierarchy:
                hierarchy.add(inst.cell.name)
                stack.append(inst.cell)
    while stack:
        for inst in stack.pop().each_inst():
            if inst.cell.name not in hierarchy:
                hierarchy.add(inst.cell.name)
                stack.append(inst.cell)

    lib = db.Layout()
    lib.read(str(library))
    modified = {}
    for name in sorted(hierarchy):
        cell = die.cell(name)
        master = lib.cell(name)
        if master is None:
            modified[name] = ["no such cell in the library"]
            continue
        differences = [
            f"layer {layer[0]}/{layer[1]} differs"
            for layer in CUP_LAYERS
            if _shape_signature(cell, layer) != _shape_signature(master, layer)
        ]
        if _instances(cell) != _instances(master):
            differences.append("sub-cells differ")
        if differences:
            modified[name] = differences

    library_path = Path(library).resolve()
    if pdk_root is not None and library_path.is_relative_to(Path(pdk_root).resolve()):
        library_path = "$PDK_ROOT/" + library_path.relative_to(Path(pdk_root).resolve()).as_posix()
    return {
        "top": top,
        "dbu_um": die.dbu,
        "pad_prefix": prefix,
        "pad_library": pad_library,
        "pad_boxes": pad_boxes,
        "pad_cells": sorted(hierarchy),
        "placements": {name: _placements(top_cell, name, parents) for name in sorted(set(cells) - {top})},
        "library": {
            "path": str(library_path),
            "sha256": _digest(Path(library)),
            "cells": lib.cells(),
            "modified": modified,
        },
        "report": report,
    }


def pin_of(pins: dict) -> dict:
    """``diecheck.cup_census`` of a validated pin mapping, with the pad
    library it names the stock cells of."""
    block = pins.get("diecheck") or {}
    if "cup_census" not in block:
        raise CensusError("layout/toolchain.json holds no diecheck.cup_census block")
    return {**block["cup_census"], "pad_library": pins["wafer_space"]["template"]["pad"]}


def run(
    gds: Path,
    library: Path,
    report: Path,
    pins: dict,
    *,
    top: str,
    pdk_root: Path | None = None,
) -> dict:
    """Read the CUP deck's report, the die and the library; the verdict."""
    pin = pin_of(pins)
    document = json.loads(Path(report).read_text(encoding="utf-8"))
    items = document.get("violations") or []
    if document.get("violation_count") != len(items):
        raise CensusError(
            f"{report} counts {document.get('violation_count')} violations and lists {len(items)}"
        )
    layout = read_layout(
        gds,
        library,
        [item["cell"] for item in items],
        top=top,
        pad_library=pin["pad_library"],
        report=Path(report).name,
        pdk_root=pdk_root,
    )
    if document.get("dbu_um") != layout["dbu_um"]:
        raise CensusError(
            f"{report} is in {document.get('dbu_um')} um units and {gds} in {layout['dbu_um']}"
        )
    return census(items, layout, pin)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="layout.cup_census", description=__doc__.split("\n\n")[0]
    )
    parser.add_argument("gds", type=Path, help="the die under check")
    parser.add_argument("library", type=Path, help="the foundry pad library GDS")
    parser.add_argument("--report", type=Path, required=True, help="klt drc's decks=cup report")
    parser.add_argument("--out", type=Path, required=True, help="where the verdict goes")
    parser.add_argument("--top", required=True, help="the die's top cell")
    parser.add_argument("--pdk-root", type=Path, help="record the library as $PDK_ROOT/...")
    args = parser.parse_args(argv)
    try:
        verdict = run(
            args.gds,
            args.library,
            args.report,
            toolchain_pin.load(),
            top=args.top,
            pdk_root=args.pdk_root,
        )
    except Exception as error:
        verdict = {
            "schema": SCHEMA,
            "pass": False,
            "failures": [f"the census could not run: {type(error).__name__}: {error}"],
        }
    args.out.write_text(json.dumps(verdict, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"cup census pass={verdict['pass']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
