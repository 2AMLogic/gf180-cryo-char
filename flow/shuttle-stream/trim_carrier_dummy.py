"""Clear macro dummy metal around the GF180D carrier's final drawn wiring."""

import argparse
from collections import defaultdict
from functools import lru_cache
import json
from pathlib import Path
import tempfile

import klayout.db as db

from assemble import digest, stream
from layout.carrier import cells_match
from layout.selection import landing, route


def fill_placements(layout, top):
    """Collect every orthogonal placement of a dedicated density-fill master."""
    placements = defaultdict(list)

    @lru_cache(None)
    def contains_fill(index):
        cell = layout.cell(index)
        return cell.name.endswith("density_fill") or any(
            contains_fill(child) for child in cell.each_child_cell()
        )

    def visit(cell, transform):
        if cell.name.endswith("density_fill"):
            placements[cell.name].append(transform)
        for inst in cell.each_inst():
            if contains_fill(inst.cell_index):
                if inst.is_complex():
                    raise ValueError(f"Unsupported non-Manhattan placement of {inst.cell.name}")
                for local in inst.cell_inst.each_trans():
                    visit(inst.cell, transform * local)

    visit(top, db.Trans())
    if not placements:
        raise ValueError("Carrier contains no placed density-fill masters")
    return placements


def trim_layer(layout, top, cell, placements, drawn, dummy, gap):
    """Union wiring clearances for every occurrence before trimming a shared master."""
    drawn_index = layout.find_layer(*drawn)
    dummy_index = layout.find_layer(*dummy)
    if drawn_index is None or dummy_index is None:
        return None
    shapes = cell.shapes(dummy_index)
    if shapes.is_empty():
        return None
    original = db.Region(shapes)
    bounds = original.bbox()
    clearance = db.Region()
    for transform in placements:
        window = bounds.transformed(transform).enlarged(gap)
        metal = db.Region(top.begin_shapes_rec_touching(drawn_index, window)) & db.Region(window)
        clearance += metal.transformed(transform.inverted()).sized(gap)
    clearance.merge()
    affected = original.overlapping(clearance)
    if affected.is_empty():
        return None
    if any(s.prop_id or not (s.is_box() or s.is_polygon() or s.is_simple_polygon()) for s in shapes.each()):
        raise ValueError(f"Expected unlabelled dummy polygons on {cell.name} {dummy}")
    final = original.not_overlapping(clearance) + landing.sturdy(affected - clearance, layout.dbu)
    if not (final - original).is_empty() or not (final & clearance).is_empty():
        raise ValueError(f"Invalid trim on {cell.name} {dummy}")
    removed = (original - final).area()
    shapes.clear()
    shapes.insert(final)
    return {"touched_polygons": affected.count(), "removed_nm2": removed}


def verify_saved(source, destination, changes):
    """Prove that the two streams differ only by the recorded dummy removals."""
    before, after = stream(source), stream(destination)
    for name, metals in changes.items():
        for metal, result in metals.items():
            dummy = landing.METALS[metal][1]
            old = before.cell(name).shapes(before.layer(*dummy))
            new = after.cell(name).shapes(after.layer(*dummy))
            original, final = db.Region(old), db.Region(new)
            if not (final - original).is_empty() or (original - final).area() != result["removed_nm2"]:
                raise ValueError(f"Dummy area changed on readback at {name} {metal}")
            old.clear()
            new.clear()
    if not cells_match(before.top_cell(), after.top_cell()):
        raise ValueError("Mask, labels or placements changed outside the recorded fill")


def trim(source, destination):
    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError("Source and destination must be distinct")
    layout = stream(source)
    top = layout.top_cell()
    placements = fill_placements(layout, top)
    gap = round(landing.DUMMY_SPACE_UM / layout.dbu)
    changes = {}
    for name, transforms in sorted(placements.items()):
        cell = layout.cell(name)
        for metal, (drawn, dummy) in landing.METALS.items():
            result = trim_layer(layout, top, cell, transforms, drawn, dummy, gap)
            if result:
                changes.setdefault(name, {})[metal] = result

    options = route.options()
    options.select_cell(top.cell_index())
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        output = Path(work) / "trimmed.gds"
        layout.write(str(output), options)
        verify_saved(source, output, changes)
        result = {"parent_gds_sha256": digest(source), "gds_sha256": digest(output),
                  "clearance_um": landing.DUMMY_SPACE_UM, "changed_fill_cells": changes}
        output.replace(destination)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_gds", type=Path)
    parser.add_argument("output_gds", type=Path)
    args = parser.parse_args()
    print(json.dumps(trim(args.source_gds, args.output_gds), indent=2))
