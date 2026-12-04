"""Remove electrically isolated, subminimum Metal5 power-grid fragments."""

import argparse
import json
from pathlib import Path
import re
import tempfile

import klayout.db as db

from assemble import digest, stream
from layout.carrier import cells_match
from layout.selection import landing, route
from prepare_carrier import section, write_section

M5_STRIPE = re.compile(r"(?:NEW|\+ ROUTED) Metal5 10000 \+ SHAPE STRIPE \( (\d+) (\d+) \) \( (\d+) (\d+) \)")
MIN_WIDTH_NM = round(1000 * landing.METALTOP_MIN_WIDTH_UM)


def island_box(line):
    match = M5_STRIPE.fullmatch(line.strip())
    if match is None:
        return None
    x, y, xx, yy = map(int, match.groups())
    if y != yy or abs(xx - x) >= 2 * MIN_WIDTH_NM:
        return None
    if any(value % 2 for value in (x, y, xx)):
        raise ValueError("Subminimum stripe falls off the 1 nm GDS grid")
    return db.Box(min(x, xx) // 2, y // 2 - 2500, max(x, xx) // 2, y // 2 + 2500)


def metal_fragment(top, box):
    """Find the exact top-level mask element named by a DEF stripe."""
    shapes = top.shapes(top.layout().layer(81, 0))
    direct = [s for s in shapes.each_touching(box) if s.polygon is not None and
              s.polygon.is_box() and s.bbox() == box]
    if len(direct) != 1:
        raise ValueError(f"DEF fragment has no unique matching GDS rectangle at {box}")
    return direct[0]


def remove_floating(top, box, rail):
    layout = top.layout()
    metal = layout.layer(81, 0)
    fragment = metal_fragment(top, box)
    if fragment.property(1) not in (None, rail):
        raise ValueError(f"DEF and saved Metal5 assign different supply rails at {box}")
    island = db.Region(box)
    for mask in ((41, 0), (81, 4)):
        nearby = db.Region(top.begin_shapes_rec_touching(layout.layer(*mask), box))
        if not nearby.interacting(island).is_empty():
            raise ValueError(f"Subminimum Metal5 touches {mask} at {box}")
    pins = top.begin_shapes_rec_touching(layout.layer(81, 10), box)
    if not pins.at_end():
        raise ValueError(f"Subminimum Metal5 carries a label at {box}")
    nearby = top.begin_shapes_rec_touching(metal, box)
    while not nearby.at_end():
        shape = nearby.shape()
        if (nearby.cell() != top or shape != fragment) and shape.polygon is not None:
            mask = db.Region(shape.polygon.transformed(nearby.trans()))
            if not mask.interacting(island).is_empty():
                raise ValueError(f"Subminimum Metal5 touches other drawn metal at {box}")
        nearby.next()
    fragment.delete()


def clean_mesh(top, definition):
    rails = section(definition, "SPECIALNETS")
    removed = {}
    for rail in ("VDD", "VSS"):
        keep = []
        needs_start = False
        for line in rails[rail].splitlines():
            box = island_box(line)
            if box is None:
                if needs_start and line.lstrip().startswith("NEW "):
                    line = line.replace("NEW ", "+ ROUTED ", 1)
                    needs_start = False
                keep.append(line)
            else:
                needs_start = needs_start or line.lstrip().startswith("+ ROUTED ")
                remove_floating(top, box, rail)
                removed.setdefault(rail, []).append([box.left, box.bottom, box.right, box.top])
        rails[rail] = "\n".join(keep)
    return (write_section(definition, "SPECIALNETS", rails) if removed else definition), removed


def repair(source_def, source_gds, output):
    output.mkdir(parents=True, exist_ok=True)
    inputs = {source_def.resolve(), source_gds.resolve()}
    if any((output / name).resolve() in inputs for name in ("candidate.gds", "candidate.def")):
        raise ValueError("Choose an output directory separate from the source files")
    layout = stream(source_gds)
    definition, removed = clean_mesh(layout.top_cell(), source_def.read_text())
    with tempfile.TemporaryDirectory(dir=output) as directory:
        work = Path(directory)
        gds, routed = work / "candidate.gds", work / "candidate.def"
        layout.write(str(gds), route.options())
        routed.write_text(definition)
        # Restore only the deleted rectangles in a readback and compare all layers and instances.
        recovered = stream(gds)
        original = stream(source_gds)
        for boxes in removed.values():
            for coords in boxes:
                box = db.Box(*coords)
                source_shape = metal_fragment(original.top_cell(), box)
                restored = recovered.top_cell().shapes(recovered.layer(81, 0)).insert(source_shape)
                restored.set_properties(source_shape.properties())
        if not cells_match(original.top_cell(), recovered.top_cell()):
            raise ValueError("Saved mask changed outside the isolated Metal5 fragments")
        record = {"parent_gds_sha256": digest(source_gds), "parent_def_sha256": digest(source_def),
                  "gds_sha256": digest(gds), "def_sha256": digest(routed), "removed_boxes_nm": removed}
        gds.replace(output / gds.name)
        routed.replace(output / routed.name)
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("source_def", "source_gds", "output"):
        parser.add_argument(field, type=Path)
    print(json.dumps(repair(**vars(parser.parse_args())), indent=2))
