"""Stream the integrated controller floorplan into the actual configured GF180D carrier."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

import klayout.db as db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from layout.records import sha256_file as digest  # noqa: E402

STACK = {
    "Metal1": 34,
    "Via1": 35,
    "Metal2": 36,
    "Via2": 38,
    "Metal3": 42,
    "Via3": 40,
    "Metal4": 46,
    "Via4": 41,
    "Metal5": 81,
    "Via5": 82,
    "MetalTop": 53,
}
MARKS = {
    "sealring",
    "gf180mcu_ws_ip__shuttle_id",
    "gf180mcu_ws_ip__project_id",
    "gf180mcu_ws_ip__marker",
    "gf180mcu_ws_ip__logo",
    "gf180mcu_ws_ip__qrcode_id",
}
ORIENT = {
    "r0": "N",
    "r90": "W",
    "r180": "S",
    "r270": "E",
    "m0": "FS",
    "m45": "FW",
    "m90": "FN",
    "m135": "FE",
}


def stream(path):
    layout = db.Layout()
    layout.read(str(path))
    if layout.dbu != 0.001:
        raise ValueError(f"Unexpected scale in {path}")
    return layout


class Masters:
    def __init__(self, layout):
        self.output = layout
        self.cache = {}
        self.layer_map = {}

    def copy(self, cell):
        layout = cell.layout()
        key = (layout, cell.cell_index())
        if key in self.cache:
            return self.cache[key]
        existing = self.output.cell(cell.name)
        if existing is not None:
            # LayoutDiff treats a missing layer declaration as a difference, even when the cell is empty on it.
            for info in self.output.layer_infos():
                layout.layer(info)
            for info in layout.layer_infos():
                self.output.layer(info)
            if not db.LayoutDiff().compare(existing, cell, 0, 0):
                raise ValueError(
                    f"Conflicting source geometry in real master {cell.name}"
                )
            self.cache[key] = existing
            return existing
        dest = self.output.create_cell(cell.name)
        self.cache[key] = dest
        dest.set_properties(cell.properties())
        if layout not in self.layer_map:
            mapping = db.LayerMapping()
            mapping.create_full(self.output, layout)
            self.layer_map[layout] = mapping
        dest.copy_shapes(cell, self.layer_map[layout])
        for inst in cell.each_inst():
            array = inst.cell_inst
            array.cell_index = self.copy(inst.cell).cell_index()
            transferred = dest.insert(array)
            transferred.set_properties(inst.properties())
        return dest


def parse_components(routed):
    text = routed.read_text().split("\nCOMPONENTS ", 1)[1].split("END COMPONENTS", 1)[0]
    count = int(text.split()[0])
    entries = re.findall(
        r"^\s*- (\S+) (\S+) \+ (?:FIXED|PLACED) \( (-?\d+) (-?\d+) \) (\S+) ;",
        text,
        re.M,
    )
    if len(entries) != count:
        raise ValueError(f"Read {len(entries)} of {count} placed components")
    return {
        instance: (master, int(x), int(y), orient)
        for instance, master, x, y, orient in entries
    }


def lef_files(harness):
    return [
        harness / name for name in ("tech.lef", "ctrl.lef", "mim.lef", "ties.lef")
    ] + sorted(harness.glob("gf180mcu_fd_io__*.lef"))


def lef_sizes(paths):
    """Map every LEF MACRO to the box its SIZE reserves about its origin, in stream nanometres."""
    sizes = {}
    for path in paths:
        for name, body in re.findall(
            r"\bMACRO\s+(\S+)\s(.*?)\bEND\s+\1\b", path.read_text(), re.S
        ):
            w, h = re.search(r"\bSIZE ([0-9.]+) BY ([0-9.]+) ;", body).groups()
            origin = re.search(r"\bORIGIN (-?[0-9.]+) (-?[0-9.]+) ;", body)
            x, y = (
                (round(float(v) * 1000) for v in origin.groups()) if origin else (0, 0)
            )
            sizes[name] = db.Box(
                -x, -y, round(float(w) * 1000) - x, round(float(h) * 1000) - y
            )
    return sizes


def read_route(routed, tech):
    technology = db.Technology()
    technology.load(str(tech))
    options = technology.load_layout_options
    config = options.lefdef_config
    config.dbu = 0.0005
    config.lef_files = [str(p) for p in lef_files(routed.parent)]
    options.lefdef_config = config
    layout = db.Layout()
    layout.read(str(routed), options)
    if layout.dbu != 0.0005:
        raise ValueError("Unexpected DEF scale")
    return layout


def route_masks(routed, tech):
    layout = read_route(routed, tech)
    root = layout.top_cell()
    levels = {
        layout.get_info(i).name: i
        for i in layout.layer_indices()
        if layout.get_info(i).name in STACK
    }
    metal = {level: db.Region(root.shapes(idx)) for level, idx in levels.items()}
    cache = {}
    for inst in root.each_inst():
        if not inst.cell.name.startswith("VIA_"):
            continue
        if inst.cell_index not in cache:
            cache[inst.cell_index] = {
                name: db.Region(inst.cell.begin_shapes_rec(i))
                for name, i in levels.items()
            }
        for name, region in cache[inst.cell_index].items():
            if not region.is_empty():
                metal[name] += region.transformed(inst.trans)
    return metal


def on_stream_grid(name, region):
    """Reject any DEF mask that changes on conversion from half-nanometres."""
    smaller = region.transformed(db.ICplxTrans(0.5, 0, False, 0, 0))
    restored = smaller.transformed(db.ICplxTrans(2, 0, False, 0, 0))
    if not (restored ^ region).is_empty():
        raise ValueError(f"{name} contains geometry finer than the 1 nm stream grid")
    return smaller


def place(src, top, trans, pool):
    dest = pool.copy(src)
    return top.insert(db.CellInstArray(dest.cell_index(), trans))


def transfer(inst, top, pool):
    """Copy one carrier instance, which must be a single placement with a simple transform."""
    if inst.is_regular_array() or inst.is_complex():
        raise ValueError(
            f"Unexpected array or complex instance on the carrier: {inst.cell.name}"
        )
    moved = place(inst.cell, top, inst.trans, pool)
    if inst.properties():
        moved.set_properties(inst.properties())
    return moved


def outline(cell, abstracts, master):
    """The GDS master's box, which must span exactly the LEF abstract the router reserved."""
    box = cell.bbox()
    reserved = abstracts.get(master)
    if reserved is None:
        raise ValueError(f"Macro master {master} has no LEF abstract")
    if (reserved.left, reserved.bottom) != (0, 0):
        raise ValueError(
            f"Macro master {master} has a LEF abstract offset from its origin"
        )
    if box.empty() or db.Box(0, 0, box.width(), box.height()) != reserved:
        raise ValueError(
            f"Master {cell.name} does not span the {master} LEF abstract {reserved.to_s()}"
        )
    return box


def check_placements(top, parts, abstracts):
    """Compare the serialized GDS placements with every occurrence in the routed DEF."""
    expected = Counter(
        (master.removesuffix("_kelvin"), x, y, orient)
        for master, x, y, orient in parts.values()
    )
    actual = Counter()
    for inst in top.each_inst():
        name = inst.cell.name
        if name in MARKS:
            continue
        if inst.is_regular_array() or inst.is_complex():
            raise ValueError(f"Unexpected GDS placement for {name}")
        # The four MIM GDS masters and controller use their actual outline.
        # Pads and standard cells use the LEF origin used for DEF placement.
        if name.startswith("mim_") or name == "cryo_char_ctrl":
            box = inst.cell.bbox()
        else:
            box = abstracts[name]
        box = box.transformed(inst.trans)
        actual[
            name, box.left * 2, box.bottom * 2, ORIENT[inst.trans.to_s().split()[0]]
        ] += 1
    if actual != expected:
        raise ValueError(
            f"GDS placements differ from DEF: missing {expected - actual}, extra {actual - expected}"
        )
    return actual.total()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("frame", "routed", "inputs", "output", "report"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    frame = stream(args.frame)
    original = frame.top_cell()
    parts = parse_components(args.routed)
    layout = db.Layout()
    layout.dbu = frame.dbu
    top = layout.create_cell("chip_top")
    pool = Masters(layout)
    if original.name != top.name:
        raise ValueError("Unexpected die top")
    if original.properties():
        top.set_properties(original.properties())
    for li in [(0, 0), (81, 10)]:
        top.shapes(layout.layer(*li)).insert(original.shapes(frame.layer(*li)))
    pads = Counter()
    marks = Counter()
    bounds = {}
    for inst in original.each_inst():
        m = inst.cell.name
        if m in MARKS:
            marks[m] += 1
        elif m.startswith("gf180mcu_fd_io__"):
            if m not in bounds:
                lef = (args.routed.parent / (m + ".lef")).read_text()
                w, h = re.search(r"\bSIZE ([0-9.]+) BY ([0-9.]+) ;", lef).groups()
                bounds[m] = db.Box(0, 0, round(float(w) * 1000), round(float(h) * 1000))
            box = bounds[m].transformed(inst.trans)
            pads[
                m, box.left * 2, box.bottom * 2, ORIENT[inst.trans.to_s().split()[0]]
            ] += 1
        else:
            continue
        transfer(inst, top, pool)
    if (
        marks != Counter(MARKS)
        or pads != Counter(v for k, v in parts.items() if k.startswith("pad"))
        or sum(pads.values()) != 1140
    ):
        raise ValueError("Carrier and routed floorplan placements differ")
    library = stream(args.inputs / "standard-cells/gds/gf180mcu_fd_sc_mcu7t5v0.gds")
    controller = stream(args.inputs / "controller/flow/readout/cryo_char_ctrl.gds")
    mims = {
        f"spec_{i}": stream(args.inputs / f"mim/layout/mim/mim_{i}.gds")
        for i in range(452, 456)
    }
    abstracts = lef_sizes(lef_files(args.routed.parent))
    placed = Counter()
    for inst, (m, x, y, orientation) in parts.items():
        if inst.startswith("pad"):
            continue
        if x % 2 or y % 2 or orientation != "N":
            raise ValueError(f"Unexpected device transform {inst}")
        x, y = x // 2, y // 2
        if inst in mims or inst == "ctrl":
            cell = controller.top_cell() if inst == "ctrl" else mims[inst].top_cell()
            if m not in (cell.name, cell.name + "_kelvin"):
                raise ValueError(f"Macro {inst} has no matching GDS master")
            box = outline(cell, abstracts, m)
            x -= box.left
            y -= box.bottom
        else:
            cell = library.cell(m)
            if cell is None or not m.endswith(("__tiel", "__tieh", "__filltie")):
                raise ValueError(f"Unhandled core instance {inst}, {m}")
        place(cell, top, db.Trans(x, y), pool)
        placed[m] += 1
    if len(parts) != sum(pads.values()) + sum(placed.values()) or len(parts) != 1449:
        raise ValueError("The complete routed component list was not streamed")
    masks = route_masks(args.routed, args.inputs / "technology/gf180mcu.lyt")
    physical = {}
    for name, region in masks.items():
        if region.is_empty():
            continue
        smaller = on_stream_grid(name, region)
        top.shapes(layout.layer(STACK[name], 0)).insert(smaller)
        physical[name] = {"shapes": smaller.count(), "area_nm2": smaller.area()}
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    options.select_cell(top.cell_index())
    layout.write(str(args.output), options)
    result = dict(
        frame_sha256=digest(args.frame),
        routed_sha256=digest(args.routed),
        gds_sha256=digest(args.output),
        bbox=top.bbox().to_s(),
        frame_instances=sum(pads.values()),
        shuttle_marks=sorted(marks),
        devices=dict(placed),
        routing=physical,
        via_cuts={
            name: item["shapes"]
            for name, item in physical.items()
            if name.startswith("Via")
        },
    )
    args.report.write_text(json.dumps(result, indent=2) + "\n")
    print(result)


if __name__ == "__main__":
    main()
