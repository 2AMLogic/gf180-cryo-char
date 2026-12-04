"""Connect the oscillator receiver's independent RO_READ package control."""

import argparse
from pathlib import Path
import re

import klayout.db as db

from assemble import (
    STACK,
    digest,
    lef_sizes,
    on_stream_grid,
    parse_components,
    route_masks,
    stream,
)
from check_members import match
from layout.selection import route
from prepare_carrier import section, write_section
from probe_carrier import placements

SC = "gf180mcu_fd_sc_mcu7t5v0__"
PAD = "pad802"
INVERTER = "ro_mode_inv"
MODE_NETS = {
    "ro_read": [(PAD, "Y"), (INVERTER, "I"), ("dut_ro_bank", "read")],
    "ro_read_b": [(INVERTER, "ZN"), ("dut_ro_bank", "read_b")],
}
CONTROLS = {"IE": 1, "PD": 1, "OE": 0, "PU": 0, "A": 0, "CS": 0, "SL": 0}


def ties_and_inverter(layout, top, cells, components, signals, placed, sizes):
    high = layout.cell(SC + "tieh")
    inv = layout.cell(SC + "inv_1")
    if high is None or inv is None:
        raise ValueError(
            "Missing GF180 high tie or 7-track inverter in the source hierarchy"
        )
    for pin, value in CONTROLS.items():
        name = f"tie_{PAD}_{pin}"
        net = f"static_{PAD}_{pin}"
        master, x, y, orientation = components[name]
        expected = f"{net} ( {name} ZN ) ( {PAD} {pin} ) + USE SIGNAL"
        if master != SC + "tiel" or orientation != "N" or signals[net] != expected:
            raise ValueError(f"Unexpected source tie for {PAD}.{pin}")
        if value:
            placed[name].cell_index = high.cell_index()
            cells[name] = f"{name} {high.name} + FIXED ( {x} {y} ) N"
            signals[net] = f"{net} ( {name} Z ) ( {PAD} {pin} ) + USE SIGNAL"

    # The pad802 tap occupies one 1.12 µm site group. The adjacent site to
    # its east lies under both of its already connected Metal1 followpins.
    tap_name = f"tap_{PAD}"
    tap, x, y, orientation = components[tap_name]
    if tap != SC + "filltie" or orientation != "N":
        raise ValueError("Unexpected pad802 tap placement")
    x += 2 * sizes[tap].width()
    transform = db.Trans(x // 2, y // 2)
    site = sizes[inv.name].transformed(transform)
    if any(
        site.overlaps(sizes[master].transformed(placed[name].trans))
        for name, (master, _, _, _) in components.items()
        if not master.startswith(("dut_", "mim_", "sw_bank_"))
        and master != "cryo_char_ctrl"
    ):
        raise ValueError("The inverter would overlap an I/O or standard-cell site")
    if any(
        site.overlaps(i.bbox())
        for i in placed.values()
        if i.cell.name.startswith(("dut_", "mim_", "sw_bank_"))
        or i.cell.name == "cryo_char_ctrl"
    ):
        raise ValueError("The site beside the pad802 tap is occupied")
    cells[INVERTER] = f"{INVERTER} {inv.name} + FIXED ( {x} {y} ) N"
    top.insert(db.CellInstArray(inv.cell_index(), transform))
    for name, pins in MODE_NETS.items():
        if name in signals:
            raise ValueError(f"Source DEF already declares {name}")
        terms = " ".join(f"( {inst} {pin} )" for inst, pin in pins)
        signals[name] = f"{name} {terms} + USE SIGNAL"


def fix_receiver_routes(nets, paths):
    routes = section(paths.read_text(), "NETS")
    expected = set(MODE_NETS) | {f"static_{PAD}_{pin}" for pin in CONTROLS}
    if set(routes) != expected:
        raise ValueError("Expected two receiver routes and seven pad-control routes")
    for name, routed in routes.items():
        declaration, geometry = re.split(r"\s+\+ ROUTED ", routed, maxsplit=1)
        if declaration != nets[name]:
            raise ValueError(f"Router terminals differ on {name}")
        nets[name] = declaration + "\n      + FIXED " + geometry
    return len(routes)


def build(physical, definition, lefs, output, routed, paths, tech):
    layout = stream(physical)
    top = layout.top_cell()
    placed = placements(layout, top, definition, lefs)
    text = definition.read_text()
    cells, nets = (section(text, name) for name in ("COMPONENTS", "NETS"))
    if INVERTER in placed or placed[PAD].cell.name != "gf180mcu_fd_io__bi_24t":
        raise ValueError(
            "Expected the original south bidirectional pad in the full carrier"
        )
    sizes = lef_sizes(sorted(lefs.glob("*.lef")))
    ties_and_inverter(
        layout, top, cells, parse_components(definition), nets, placed, sizes
    )
    count = fix_receiver_routes(nets, paths)
    text = write_section(write_section(text, "COMPONENTS", cells), "NETS", nets)
    routed.write_text(text)
    libraries = [
        lefs / "tech.lef",
        *sorted(p for p in lefs.glob("*.lef") if p.name != "tech.lef"),
    ]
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
    if not all(added[n] for n in ("Metal1", "Via1", "Metal2")):
        raise ValueError("Missing receiver routing masks")
    options = route.options()
    options.select_cell(top.cell_index())
    layout.write(str(output), options)
    saved = stream(output)
    actual = placements(saved, saved.top_cell(), routed, lefs)
    if set(actual) != set(placed) | {INVERTER} or saved.top_cell().bbox() != top.bbox():
        raise ValueError("Changed package boundary or unexpected component population")
    # Compare every source master, including both retyped ties and the
    # inverter reused from the controller, after serializing the layout.
    for name in {i.cell.name for i in actual.values()}:
        match(saved.cell(name), layout.cell(name))
    for name in sorted(after):
        number = STACK[name]
        result = db.Region(saved.top_cell().shapes(saved.layer(number, 0)))
        if not (result ^ on_stream_grid(name, after[name])).is_empty():
            raise ValueError(f"Routed {name} changed on GDS readback")
    for name, cell in placed.items():
        other = actual[name]
        if cell.trans != other.trans or cell.cell.name != other.cell.name:
            raise ValueError(f"Changed {name} on readback")
    return {
        "parent_gds_sha256": digest(physical),
        "parent_def_sha256": digest(definition),
        "gds_sha256": digest(output),
        "def_sha256": digest(routed),
        "routes_sha256": digest(paths),
        "receiver_routed_nets": count,
        "added_mask_area_nm2": added,
        "placements": len(actual),
        "signal_nets": len(nets),
    }


if __name__ == "__main__":
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "parent_gds",
        "parent_def",
        "lefs",
        "output_gds",
        "output_def",
        "report",
    ):
        parser.add_argument(name, type=Path)
    parser.add_argument(
        "--routes",
        type=Path,
        default=Path(__file__).parent / "device-carrier/receiver-routes.def",
    )
    parser.add_argument("--tech", type=Path, required=True)
    args = parser.parse_args()
    result = build(
        args.parent_gds,
        args.parent_def,
        args.lefs,
        args.output_gds,
        args.output_def,
        args.routes,
        args.tech,
    )
    args.report.write_text(json.dumps(result, indent=2) + "\n")
