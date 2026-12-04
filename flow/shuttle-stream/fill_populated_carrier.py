"""Apply the GF180 shuttle fill deck around the placed CryoChar measurement macros."""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import klayout.db as db

from assemble import digest, stream
from check_fill import FILL_LAYERS, check
from layout.selection import route


def protected_region(top):
    """Protect the 400 µm pad frame and every placed device plus a 4 µm margin."""
    if top.name != "chip_top" or top.bbox() != db.Box(0, 0, 3932000, 5122000):
        raise ValueError("Expected the full-size CryoChar shuttle carrier")
    boundary = db.Region(top.bbox())
    protected = boundary - boundary.sized(-400000)
    for inst in top.each_inst():
        if inst.cell.name != "sealring":
            protected.insert(inst.bbox().enlarged(4000))
    return protected.merged()


def order_fill_arrays(cell):
    """Tile threads can emit the same arrays in different orders. Stabilize the stream."""
    arrays = []
    for inst in cell.each_inst():
        if inst.prop_id:
            raise ValueError(f"Unexpected properties on a generated fill array in {cell.name}")
        arrays.append(inst.cell_inst)
    arrays.sort(key=lambda array: array.to_s())
    cell.clear_insts()
    for array in arrays:
        cell.insert(array)


def fill(source, destination, deck, executable="klayout", threads=2):
    if source.resolve() == destination.resolve():
        raise ValueError("Source and destination must be distinct")
    if threads < 1:
        raise ValueError("Expected a positive thread count")
    source_layout = stream(source)
    top = source_layout.top_cell()
    if any(source_layout.cell(name) for name in FILL_LAYERS):
        raise ValueError("Input already contains whole-die fill cells")
    protected = protected_region(top)
    with tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        work = Path(scratch).resolve()
        mask = work / "keepouts.gds"
        # The foundry deck uses NDMY for COMP/poly and PMNDMY for metal.
        # The output receives only the seven generated fill hierarchies.
        for layer in [(111, 5), (152, 5)]:
            top.shapes(source_layout.layer(*layer)).insert(protected)
        source_layout.write(str(mask), route.options())
        wrapper = work / "fill.rb"
        wrapper.write_text("$threads = Integer($threads)\nload $deck\n")
        generated = work / "generated.gds"
        subprocess.run([executable, "-b", "-r", str(wrapper), "-rd", f"deck={deck.resolve()}",
                        "-rd", f"input={mask}", "-rd", f"output={generated}", "-rd",
                        "Metal2_ignore_active=true", "-rd", f"threads={threads}"], check=True)
        rendered = stream(generated)
        source_layout = stream(source)
        top = source_layout.top_cell()
        for name, number in FILL_LAYERS.items():
            fill_cell = rendered.cell(name)
            if fill_cell is None:
                raise ValueError(f"Foundry fill did not produce {name}")
            added = db.Region(fill_cell.begin_shapes_rec(rendered.layer(number, 4)))
            if not added.overlapping(protected).is_empty():
                raise ValueError(f"{name} overlaps a protected device or pad region")
            root = source_layout.create_cell(name)
            root.copy_tree(fill_cell)
            top.insert(db.CellInstArray(root, db.Trans()))
        # Read native GDS arrays back before sorting. The GDS writer normalizes
        # one-dimensional arrays differently from KLayout's in-memory fill tiler.
        raw = work / "raw.gds"
        source_layout.write(str(raw), route.options())
        saved = stream(raw)
        for name in FILL_LAYERS:
            order_fill_arrays(saved.cell(name))
        output = work / "filled.gds"
        saved.write(str(output), route.options())
        counts = check(stream(source), stream(output))
        result = {"parent_gds_sha256": digest(source), "gds_sha256": digest(output),
                  "fill_deck_sha256": {name: digest(deck.parent / name) for name in
                                       (deck.name, "fill_comp.rb", "fill_poly2.rb", "fill_metal.rb")},
                  "protected_area_nm2": protected.area(), "fill": counts}
        output.replace(destination)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_gds", type=Path)
    parser.add_argument("output_gds", type=Path)
    parser.add_argument("fill_all_rb", type=Path)
    parser.add_argument("--klayout", default="klayout")
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.report.resolve() in (args.source_gds.resolve(), args.output_gds.resolve(), args.fill_all_rb.resolve()):
        parser.error("Choose a report path distinct from the masks and the fill deck")
    record = fill(args.source_gds, args.output_gds, args.fill_all_rb, args.klayout, args.threads)
    args.report.write_text(json.dumps(record, indent=2) + "\n")
