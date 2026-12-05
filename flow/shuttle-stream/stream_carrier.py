"""Stream the carrier pads, real switch banks, capacitors and controller from one routed DEF."""

import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile

import klayout.db as db

from assemble import (
    MARKS,
    ORIENT,
    STACK,
    Masters,
    digest,
    lef_sizes,
    on_stream_grid,
    parse_components,
    place,
    route_masks,
    stream,
    transfer,
)
from check_members import match
from prepare_carrier import section
from layout.carrier import lef_files_in
from layout.selection import pad_access, bus_interface, route


def add_carrier_routes(layout, definition, routed, lefs, tech, output):
    """Write a carrier with the new DEF metal and verify every saved routing layer."""
    top = layout.top_cell()
    libraries = lef_files_in(lefs)
    before = route_masks(definition, tech, lefs=libraries)
    after = route_masks(routed, tech, lefs=libraries)
    if set(before) != set(after):
        raise ValueError("Routed DEF layer stack changed")
    added = {}
    for name in sorted(after):
        number = STACK[name]
        shapes = top.shapes(layout.layer(number, 0))
        base = on_stream_grid(name, before[name])
        result = on_stream_grid(name, after[name])
        if not (db.Region(shapes) ^ base).is_empty() or not (base - result).is_empty():
            raise ValueError(f"Source carrier metal differs from the DEF on {name}")
        added[name] = (result - base).area()
        shapes.clear()
        shapes.insert(result)
    options = route.options()
    options.select_cell(top.cell_index())
    layout.write(str(output), options)
    saved = stream(output)
    for name in sorted(after):
        number = STACK[name]
        result = db.Region(saved.top_cell().shapes(saved.layer(number, 0)))
        if not (result ^ on_stream_grid(name, after[name])).is_empty():
            raise ValueError(f"Routed {name} changed on GDS readback")
    return saved, added


def carrier(frame, powered, routed, lef_dir, tech, output, preview=False):
    design = routed.read_text()
    signals = section(design, "NETS")
    routed_nets = {
        name
        for name, entry in signals.items()
        if "+ ROUTED " in entry or "+ FIXED " in entry
    }
    if not preview and (not signals or set(signals) != routed_nets):
        raise ValueError(
            f"Only {len(routed_nets)} of {len(signals)} carrier signal nets have routes"
        )
    source = stream(frame)
    core = stream(powered)
    original, populated = source.top_cell(), core.top_cell()
    components = parse_components(routed)
    lefs = [
        lef_dir / "tech.lef",
        *sorted(p for p in lef_dir.glob("*.lef") if p.name != "tech.lef"),
    ]
    sizes = lef_sizes(lefs)
    if original.name != "chip_top" or populated.name != "powered_selection":
        raise ValueError("Unexpected carrier or core top cell")
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("chip_top")
    pool = Masters(layout)
    top.set_properties(original.properties())
    for layer in ((0, 0), (81, 10)):
        top.shapes(layout.layer(*layer)).insert(original.shapes(source.layer(*layer)))
    # These parent labels identify the physical pad and capacitor approach on each fixed analog route.
    labels = populated.shapes(core.layer(36, 10))
    if any(not s.is_text() for s in labels.each()) or labels.size() != 17:
        raise ValueError("Expected 17 analog labels on parent Metal2")
    top.shapes(layout.layer(36, 10)).insert(labels)
    package = Counter()
    marks = Counter()
    for inst in original.each_inst():
        name = inst.cell.name
        if name in MARKS:
            marks[name] += 1
        elif name.startswith("gf180mcu_fd_io__"):
            bb = sizes[name].transformed(inst.trans)
            package[
                name, bb.left * 2, bb.bottom * 2, ORIENT[inst.trans.to_s().split()[0]]
            ] += 1
        else:
            continue
        transfer(inst, top, pool)
    expected = Counter(desc for n, desc in components.items() if n.startswith("pad"))
    if package != expected or package.total() != 1140 or marks != Counter(MARKS):
        raise ValueError("Carrier fixed instances disagree with the routed floorplan")
    physical = {
        i.cell.name: i
        for i in populated.each_inst()
        if i.cell.name == "cryo_char_ctrl"
        or i.cell.name.startswith(("mim_", "sw_bank_"))
    }
    required = set(physical)
    names = Counter()
    for n, (name, x, y, orient) in components.items():
        if n.startswith("pad"):
            continue
        if x % 2 or y % 2 or orient != "N":
            raise ValueError(f"Unsupported placement for {n}")
        x, y = x // 2, y // 2
        master = name.removesuffix("_kelvin") if name.startswith("mim_") else name
        if master in physical:
            src = physical[master]
            box = src.bbox()
            if (
                src.trans.angle
                or src.trans.is_mirror()
                or (x, y) != (box.left, box.bottom)
            ):
                raise ValueError(f"{n} disagrees with the powered block placement")
            cell = src.cell
            if db.Box(0, 0, box.width(), box.height()) != sizes[name]:
                raise ValueError(f"{n} disagrees with its routed LEF width or height")
            transform = src.trans
            required.remove(master)
        else:
            cell = source.cell(name)
            if cell is None or not name.endswith(("__tieh", "__tiel", "__filltie")):
                raise ValueError(f"Missing physical master {name}")
            transform = db.Trans(x, y)
            if any(
                cell.bbox().transformed(transform).overlaps(i.bbox())
                for i in physical.values()
            ):
                raise ValueError(
                    f"Static pad-control cell {n} overlaps the compact core"
                )
        place(cell, top, transform, pool)
        names[master] += 1
    if (
        required
        or len(physical) != 34
        or len(components) != package.total() + names.total()
    ):
        raise ValueError(f"Carrier is missing core instances {sorted(required)}")
    metal = route_masks(routed, tech, lefs=lefs)
    for name, region in metal.items():
        if not region.is_empty():
            top.shapes(layout.layer(STACK[name], 0)).insert(
                on_stream_grid(name, region)
            )
    options = route.options()
    options.select_cell(top.cell_index())
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        gds = Path(tmp) / "chip_top.gds"
        layout.write(str(gds), options)
        saved = stream(gds)
        st = saved.top_cell()
        if st.bbox() != db.Box(0, 0, 3932000, 5122000) or st.bbox() != original.bbox():
            raise ValueError("Unexpected serialized carrier outline")
        for name, inst in physical.items():
            match(saved.cell(name), inst.cell)
        pad_access.check_landings(saved, st, bus_interface.load(), route.PAD_ACCESS)
        report = {
            "frame_sha256": digest(frame),
            "powered_sha256": digest(powered),
            "def_sha256": digest(routed),
            "gds_sha256": digest(gds),
            "top": st.name,
            "outline_nm": [0, 0, st.bbox().right, st.bbox().top],
            "frame_io_instances": package.total(),
            "shuttle_marks": sorted(marks),
            "core_instances": dict(sorted(names.items())),
            "signal_nets": len(signals),
            "signal_nets_with_routing": len(routed_nets),
            "placement_preview": preview,
        }
        gds.replace(output)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in (
        "frame",
        "powered",
        "routed",
        "lef_dir",
        "technology",
        "output",
        "report",
    ):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--placement-preview", action="store_true")
    args = parser.parse_args()
    r = carrier(
        args.frame,
        args.powered,
        args.routed,
        args.lef_dir,
        args.technology,
        args.output,
        args.placement_preview,
    )
    args.report.write_text(json.dumps(r, indent=2) + "\n")
