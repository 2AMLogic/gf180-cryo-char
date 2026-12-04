"""Prepare a signal group for detailed routing and install its routes on chip_top."""

import argparse
import gzip
import json
from pathlib import Path
import re
import tempfile

from assemble import digest, route_masks, stream
from check_members import match
from layout.carrier import lef_files_in
from prepare_carrier import section, write_section
from probe_carrier import placements
from stream_carrier import add_carrier_routes

ROUTING = re.compile(r"\s+\+ (FIXED|ROUTED) ")
PIN = re.compile(r"\( (\S+) (\S+) \)")


STAGES = ("pad-controls", "oscillators", "fixture-and-kelvin", "passives")
PASSIVE_BANKS = {"dut_moscap_bank", "dut_pres_bank", "dut_area_diode_bank"}


def selected(nets, stage="pad-controls", names=()):
    explicit = set(names)
    missing = explicit - nets.keys()
    if missing:
        raise ValueError(f"Unknown requested carrier signals: {sorted(missing)}")

    def include(name, entry):
        if "+ FIXED " in entry:
            return True
        if explicit:
            return name in explicit
        if stage == "pad-controls":
            return name.startswith("static_")
        if stage == "oscillators":
            return "( dut_ro_bank " in entry
        if stage == "fixture-and-kelvin":
            return (name.startswith("static_") or "( dut_ro_bank " in entry
                    or "( dut_meander_via_bank " in entry)
        if stage == "passives":
            return any(instance in PASSIVE_BANKS for instance, _ in PIN.findall(entry))
        raise ValueError(f"Unknown routing stage {stage}")

    return {name: entry for name, entry in nets.items() if include(name, entry)}


def protect_fixed(text, lefs, tech):
    """Add router blockages on the exact signal metal and via cuts already installed."""
    if not tech.is_file():
        raise ValueError(f"Missing KLayout technology file: {tech}")
    if not (lefs / "tech.lef").is_file():
        raise ValueError(f"Missing carrier technology LEF: {lefs / 'tech.lef'}")
    if not re.search(r"^UNITS DISTANCE MICRONS 2000 ;$", text, re.M):
        raise ValueError("Fixed-route protection requires the carrier's 0.5 nm DEF grid")
    fixed = {name: entry for name, entry in section(text, "NETS").items() if "+ FIXED " in entry}
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "fixed.def"
        source.write_text(write_section(write_section(text, "SPECIALNETS", {}), "NETS", fixed))
        masks = route_masks(source, tech.resolve(), lefs=lef_files_in(lefs.resolve()))
    boxes = []
    for layer, region in masks.items():
        for polygon in region.merged().each():
            for part in polygon.decompose_trapezoids():
                box = part.bbox()
                if part.area() != box.area():
                    raise ValueError(f"Nonrectangular route blockage on {layer}")
                boxes.append(f"- LAYER {layer}\n  RECT ( {box.left} {box.bottom} ) "
                             f"( {box.right} {box.top} ) ;")
    text, count = re.subn(r"^BLOCKAGES (\d+) ;$",
                          lambda m: f"BLOCKAGES {int(m[1]) + len(boxes)} ;", text, flags=re.M)
    if count != 1 or text.count("END BLOCKAGES") != 1:
        raise ValueError("Expected a single BLOCKAGES section in the carrier DEF")
    return text.replace("END BLOCKAGES", "\n".join([*boxes, "END BLOCKAGES"]))


def install(nets, routes, stage="pad-controls", names=()):
    expected = selected(nets, stage, names)
    if set(routes) != set(expected):
        raise ValueError("Router output differs from the selected fixture nets")
    fixed = []
    for name, entry in routes.items():
        fields = ROUTING.split(entry, maxsplit=1)
        if len(fields) != 3:
            raise ValueError(f"No route on {name}")
        declaration, kind, geometry = fields
        parent = ROUTING.split(nets[name], maxsplit=1)
        a, b = declaration.split(" + USE "), parent[0].split(" + USE ")
        if a[1:] != b[1:] or sorted(PIN.findall(a[0])) != sorted(PIN.findall(b[0])):
            raise ValueError(f"Router changed the terminals or use of {name}")
        if len(parent) > 1:
            if kind != "FIXED" or parent[1] != "FIXED":
                raise ValueError(f"Router released an existing route on {name}")
            if geometry.split() != parent[2].split():
                raise ValueError(f"Router changed fixed geometry on {name}")
            continue
        if kind != "ROUTED":
            raise ValueError(f"Expected new router geometry on {name}")
        nets[name] += "\n      + FIXED " + geometry
        fixed.append(name)
    return sorted(fixed)


def build(args):
    text = args.source_def.read_text()
    nets = section(text, "NETS")
    with gzip.open(args.routes, "rt") as f:
        new = install(nets, section(f.read(), "NETS"), args.stage, getattr(args, "net", ()))
    args.output_def.write_text(write_section(text, "NETS", nets))
    layout = stream(args.source_gds)
    before = placements(layout, layout.top_cell(), args.source_def, args.lefs)
    saved, added = add_carrier_routes(
        layout, args.source_def, args.output_def, args.lefs, args.tech, args.output_gds
    )
    after = placements(saved, saved.top_cell(), args.output_def, args.lefs)
    if set(before) != set(after) or saved.top_cell().bbox() != layout.top_cell().bbox():
        raise ValueError("Carrier outline or placements changed")
    for name, inst in before.items():
        if after[name].trans != inst.trans or after[name].cell.name != inst.cell.name:
            raise ValueError(f"Placement changed for {name}")
    for master in {i.cell.name for i in before.values()}:
        match(saved.cell(master), layout.cell(master))
    result = {
        "parent_gds_sha256": digest(args.source_gds),
        "parent_def_sha256": digest(args.source_def),
        "gds_sha256": digest(args.output_gds),
        "def_sha256": digest(args.output_def),
        "routes_sha256": digest(args.routes),
        "new_fixed_nets": len(new),
        "total_fixed_nets": sum("+ FIXED " in entry for entry in nets.values()),
        "total_signal_nets": len(nets),
        "added_mask_area_nm2": added,
    }
    args.report.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    prepare = subs.add_parser("prepare")
    for name in ("source_def", "subset_def"):
        prepare.add_argument(name, type=Path)
    prepare.add_argument("--protect-fixed", nargs=2, type=Path, metavar=("LEFS", "TECH"))
    apply = subs.add_parser("apply")
    for name in ("source_def", "source_gds", "lefs", "tech", "routes", "output_def", "output_gds", "report"):
        apply.add_argument(name, type=Path)
    for subcommand in (prepare, apply):
        group = subcommand.add_mutually_exclusive_group()
        group.add_argument("--stage", choices=STAGES, default="pad-controls")
        group.add_argument("--net", action="append", default=[], help="route one named signal, repeat for more")
    args = parser.parse_args()
    if args.command == "prepare":
        if (args.stage == "passives" or args.net) and not args.protect_fixed:
            parser.error("passive or named-signal routing requires --protect-fixed LEFS TECH")
        text = args.source_def.read_text()
        subset = write_section(text, "NETS", selected(section(text, "NETS"), args.stage, args.net))
        if args.protect_fixed:
            subset = protect_fixed(subset, *args.protect_fixed)
        args.subset_def.write_text(subset)
    else:
        build(args)
