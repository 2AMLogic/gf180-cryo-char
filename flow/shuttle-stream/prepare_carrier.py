"""Prepare a GF180D carrier DEF with fixed analog buses and the powered compact selection block."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

import klayout.db as db

from carrier_ties import MOVES, move_cells, supply_wires
from assemble import digest, parse_components, stream
from layout.selection import route
from selection_power import LAYERS, RAILS, STACK, bank_labels

NAMES = dict(
    zip(
        LAYERS,
        (
            "Metal1",
            "Via1",
            "Metal2",
            "Via2",
            "Metal3",
            "Via3",
            "Metal4",
            "Via4",
            "Metal5",
        ),
    )
)
CUTS = {38: (36, 42), 40: (42, 46), 41: (46, 81)}


def section(definition, name):
    pattern = rf"^{name} (\d+) ;\n(.*?)^END {name}$"
    block = re.search(pattern, definition, re.M | re.S)
    if not block:
        raise ValueError(f"Missing DEF section {name}")
    entries = [
        part.strip().removesuffix(";").rstrip()
        for part in re.split(r"^    - ", block[2], flags=re.M)[1:]
    ]
    items = {entry.split()[0]: entry for entry in entries}
    if len(items) != int(block[1]) or len(items) != len(entries):
        raise ValueError(f"Invalid DEF section {name}")
    return items


def write_section(definition, name, entries):
    body = "".join(f"    - {item} ;\n" for item in entries.values())
    return re.sub(
        rf"^{name} \d+ ;\n.*?^END {name}$",
        lambda _: f"{name} {len(entries)} ;\n{body}END {name}",
        definition,
        flags=re.M | re.S,
    )


def via_definitions():
    definitions = {}
    for cut, (below, above) in CUTS.items():
        name = "cryo_fixed_" + NAMES[cut]
        # The surrounding parent wires carry their original larger metal enclosures.
        definitions[name] = (
            f"{name} + RECT {NAMES[below]} ( -380 -380 ) ( 380 380 )"
            f" + RECT {NAMES[cut]} ( -260 -260 ) ( 260 260 )"
            f" + RECT {NAMES[above]} ( -380 -380 ) ( 380 380 )"
        )
    return definitions


def rectangle(number, box):
    if number in CUTS:
        if (box.width(), box.height()) != (260, 260):
            raise ValueError(f"Unsupported fixed cut on {NAMES[number]} at {box}")
        p = box.center()
        return f"+ ROUTED {NAMES[CUTS[number][0]]} 0 + SHAPE STRIPE ( {2 * p.x} {2 * p.y} ) cryo_fixed_{NAMES[number]}"
    return f"+ RECT {NAMES[number]} ( {2 * box.left} {2 * box.bottom} ) ( {2 * box.right} {2 * box.top} )"


def physical_rectangles(top, number):
    layout = top.layout()
    for polygon in (
        db.Region(top.shapes(layout.layer(number, 0)))
        .decompose_trapezoids_to_region()
        .each()
    ):
        box = polygon.bbox()
        if polygon.area() != box.area():
            raise ValueError(f"{top.name} has diagonal geometry on {NAMES[number]}")
        yield box


def analog_routes(top):
    layout = top.layout()
    graph = db.LayoutToNetlist("fixed_analog", layout.dbu)
    metal = {n: db.Region(top.shapes(layout.layer(n, 0))).merged() for n in STACK}
    for number, region in metal.items():
        graph.register(region, NAMES[number])
        graph.connect(region)
    for a, b in zip(STACK, STACK[1:]):
        graph.connect(metal[a], metal[b])
    graph.extract_netlist()
    by_id = {}
    for shape in top.shapes(layout.layer(36, 10)).each():
        if not shape.is_text():
            continue
        label = shape.text
        net = graph.probe_net(metal[36], db.Point(label.x, label.y))
        if net is None or net.cluster_id in by_id:
            raise ValueError(f"Conflicting or disconnected analog label {label.string}")
        by_id[net.cluster_id] = label.string
    routes = defaultdict(list)
    for number in STACK:
        for box in physical_rectangles(top, number):
            net = graph.probe_net(metal[number], box.center())
            if net is None or net.cluster_id not in by_id:
                raise ValueError(f"Unassigned analog wire on {NAMES[number]} at {box}")
            routes[by_id[net.cluster_id]].append(rectangle(number, box))
    return routes


def control_net(bank, pin):
    if m := re.fullmatch(r"ben(_b)?", pin):
        return f"bank_enable{m[1] or ''}[{int(bank[-2:])}]"
    if m := re.fullmatch(r"men(_b)?(\d\d)", pin):
        return f"member_enable{m[1] or ''}[{int(m[2])}]"
    return None


def reference_connections(top, components):
    layout = top.layout()
    floor = json.loads(route.RECORD.read_text())["floorplan"]
    catalog = {p["bus"]: p for p in floor["pads"]}
    fixed = {}
    for bus, pad in catalog.items():
        coords = (2 * pad["x0_nm"], 2 * floor["pad_y0_nm"])
        matches = [
            name
            for name, (cell, x, y, orient) in components.items()
            if cell == "gf180mcu_fd_io__asig_5p0"
            and (x, y) == coords
            and orient == "FS"
        ]
        if len(matches) != 1:
            raise ValueError(f"Missing carrier package pad for {bus}")
        fixed[bus] = [(matches[0], "ASIG5V")]
    controls = defaultdict(list)
    labels = bank_labels(layout, top)
    for bank, pin, _ in labels:
        if name := control_net(bank, pin):
            controls[name].append((bank, pin))
        elif pin in catalog:
            fixed[pin].append((bank, pin))
        elif bank == "sw_bank_28" and (m := re.fullmatch(r"F([12])_(45[2-5])", pin)):
            fixed[pin] = [
                (bank, pin),
                (f"spec_{m[2]}", f"F{m[1]}"),
                (f"spec_{m[2]}", f"S{m[1]}"),
            ]
    controller = layout.cell("cryo_char_ctrl")
    ctrl_labels = {
        s.text.string
        for s in controller.shapes(layout.layer(36, 10)).each()
        if s.is_text()
    }
    if (
        set(controls) - ctrl_labels
        or len(controls) != 90
        or sum(map(len, controls.values())) != 822
    ):
        raise ValueError(
            "The 90 control nets must have one controller source and 822 bank inputs"
        )
    for name, loads in controls.items():
        loads.insert(0, ("ctrl", name))
    if len(fixed) != 17:
        raise ValueError(
            "Expected nine pad buses and eight capacitor plate connections"
        )
    return fixed, controls


def core_mesh_wire(shape):
    return bool(
        re.match(r"Metal[45] (?:10000|50000) \+ SHAPE (?:RING|STRIPE)\b", shape)
        or re.match(r"Metal4 0 \+ SHAPE (?:RING|STRIPE) .* via4_5_", shape)
    )


def wires(entry):
    head, *lines = entry.splitlines()
    return head, [re.sub(r"^(\+ ROUTED|NEW) ", "", line.strip()) for line in lines]


def terminals(pins):
    return " ".join(f"( {inst} {name} )" for inst, name in pins)


def bank_keepouts(top, bank_names):
    layout = top.layout()
    # Hard routing keepouts include 2 µm around the surviving bank dummy metal.
    # The sourced LEFs contain each bank's functional obstructions and the four capacitor footprints.
    keepouts = []
    for inst in top.each_inst():
        if inst.cell.name not in bank_names:
            continue
        for n in LAYERS[::2]:
            local = (
                db.Region(inst.cell.begin_shapes_rec(layout.layer(n, 4)))
                .sized(2000)
                .merged()
            )
            for poly in local.decompose_trapezoids_to_region().each():
                box = poly.bbox().transformed(inst.trans)
                keepouts.append(
                    f"- LAYER {NAMES[n]}\n  RECT ( {2 * box.left} {2 * box.bottom} ) ( {2 * box.right} {2 * box.top} ) ;"
                )
    return keepouts


def prepare(baseline, grid, powered, output):
    layout = stream(powered)
    top = layout.top_cell()
    if top.name != "powered_selection":
        raise ValueError("Expected the powered selection hierarchy")
    original = baseline.read_text()
    grid_def = grid.read_text()
    for text in (original, grid_def):
        if (
            "UNITS DISTANCE MICRONS 2000 ;" not in text
            or "DIEAREA ( 0 0 ) ( 7864000 10244000 ) ;" not in text
        ):
            raise ValueError("Unexpected carrier units or slot outline")
    if "\nBLOCKAGES " in original:
        raise ValueError("Existing carrier routing blockages must be preserved")
    baseline_members = parse_components(baseline)
    fixed, controls = reference_connections(top, baseline_members)
    parts = section(original, "COMPONENTS")
    parts.update(section(grid_def, "COMPONENTS"))
    moved_ties = move_cells(baseline_members, parts)
    bank_names = []
    for inst in top.each_inst():
        name = inst.cell.name
        if name.startswith("sw_bank_"):
            if (
                inst.is_regular_array()
                or inst.is_complex()
                or inst.trans.is_mirror()
                or inst.trans.angle
            ):
                raise ValueError(f"Unsupported placement of {name}")
            p = inst.trans.disp
            parts[name] = f"{name} {name} + FIXED ( {2 * p.x} {2 * p.y} ) N"
            bank_names.append(name)
    if len(bank_names) != 29 or len(parts) != len(baseline_members) + 29:
        raise ValueError("Lost a carrier instance or selection bank")
    grid_parts = parse_components(grid)
    for inst in top.each_inst():
        if inst.cell.name == "cryo_char_ctrl" or re.fullmatch(
            r"mim_45[2-5]", inst.cell.name
        ):
            name = (
                "ctrl"
                if inst.cell.name == "cryo_char_ctrl"
                else "spec_" + inst.cell.name[-3:]
            )
            _, x, y, ori = grid_parts[name]
            if (x, y, ori) != (inst.bbox().left * 2, inst.bbox().bottom * 2, "N"):
                raise ValueError(f"The grid and physical placement of {name} differ")
    vias = section(original, "VIAS")
    for name, entry in (section(grid_def, "VIAS") | via_definitions()).items():
        if name in vias and vias[name] != entry:
            raise ValueError(f"Incompatible via {name}")
        vias[name] = entry
    power = section(original, "SPECIALNETS")
    new_mesh = section(grid_def, "SPECIALNETS")
    for rail in RAILS:
        head, old = wires(power[rail])
        grid_head, new = wires(new_mesh[rail])
        if head != grid_head:
            raise ValueError(
                f"Unexpected supply declaration in the core grid for {rail}"
            )
        # The pad straps, static tie supplies and taps remain the carrier's.
        original_pad_routes = [s for s in old if not core_mesh_wire(s)]
        mesh_metal4 = db.Region(
            layout.cell("core_mesh_" + rail).shapes(layout.layer(46, 0))
        )
        new.extend(
            supply_wires(original_pad_routes, rail, baseline_members, mesh_metal4)
        )
        head = head.replace(
            " + USE ",
            " " + terminals((b, rail.lower()) for b in sorted(bank_names)) + " + USE ",
        )
        supply = layout.cell("bank_supply_" + rail)
        joined = [head, "+ ROUTED " + new[0], *("NEW " + s for s in new[1:])]
        joined.extend(
            rectangle(n, box) for n in STACK for box in physical_rectangles(supply, n)
        )
        power[rail] = "\n      ".join(joined)
    analog = analog_routes(top)
    if set(analog) != set(fixed):
        raise ValueError(
            "The fixed analog routes differ from the declared package and DUT connections"
        )
    for name, pins in fixed.items():
        power[name] = "\n      ".join(
            [f"{name} {terminals(pins)} + USE SIGNAL", *analog[name]]
        )
    signal = section(original, "NETS")
    for name, item in signal.items():
        head = item.splitlines()[0]
        if not head.endswith(" + USE SIGNAL"):
            raise ValueError(f"Unexpected carrier signal declaration for {name}")
        signal[name] = head
    for name, pins in controls.items():
        if name in signal or name in power:
            raise ValueError(f"Unexpected existing controller route {name}")
        signal[name] = f"{name} {terminals(pins)} + USE SIGNAL"
    output_text = original
    for name, entries in (
        ("VIAS", vias),
        ("COMPONENTS", parts),
        ("SPECIALNETS", power),
        ("NETS", signal),
    ):
        output_text = write_section(output_text, name, entries)
    keepouts = bank_keepouts(top, bank_names)
    output_text = output_text.replace(
        "END COMPONENTS",
        "END COMPONENTS\n"
        + f"BLOCKAGES {len(keepouts)} ;\n"
        + "\n".join(keepouts)
        + "\nEND BLOCKAGES",
    )
    output.write_text(output_text)
    return {
        "routed_baseline_sha256": digest(baseline),
        "compact_mesh_def_sha256": digest(grid),
        "powered_selection_sha256": digest(powered),
        "carrier_input_def_sha256": digest(output),
        "components": len(parts),
        "moved_tie_groups": sorted(MOVES),
        "moved_tie_cells_and_taps": moved_ties,
        "fixed_analog_nets": len(analog),
        "analog_endpoints": sum(map(len, fixed.values())),
        "fixed_supply_nets": len(RAILS),
        "control_nets": len(controls),
        "bank_control_inputs": sum(len(q) - 1 for q in controls.values()),
        "carrier_signal_nets": len(signal) - len(controls),
        "dummy_keepouts": len(keepouts),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("baseline", "grid", "powered", "output", "report"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    result = prepare(args.baseline, args.grid, args.powered, args.output)
    args.report.write_text(json.dumps(result, indent=2) + "\n")
