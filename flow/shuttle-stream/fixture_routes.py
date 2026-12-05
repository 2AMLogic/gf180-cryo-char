"""Prepare, record and install one staged group of signal routes on chip_top.

`prepare` writes the router input: the full placement, blockages and fixed
special wiring with the stage's open nets and every net fixed before it.
`routes` checks the router's output and saves its NETS section with a record of
what the router was given. `apply` fixes those routes into the full DEF and
streams them. Every command refuses a parent other than the committed record of
the stage before it: the receiver stage for the 250 pad controls, and the
pad-control stage for the oscillator signals, alone or together with the Kelvin
signals. Those two groups share escapes at one selector bank, so the die takes
them from one route. The four connections of Kelvin site 481 stay open: the
router finds no path out of their selector pins that clears the blockages."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re

import klayout.db as db

from assemble import STACK, digest, stream
from check_members import match
from place_specimens import blockages
from prepare_carrier import section, write_section
from probe_carrier import placements
from route_receiver import blockage_block
from stream_carrier import add_carrier_routes

ROUTING = re.compile(r"\s+\+ (FIXED|ROUTED) ")
PIN = re.compile(r"\( (\S+) (\S+) \)")
HERE = Path(__file__).parent
PARENT = HERE / "device-carrier/receiver-routing.json"
PAD_CONTROLS = HERE / "pad-control-routing/routing.json"
# Each stage's committed parent record and the banks whose open nets it routes.
STAGES = {
    "pad-controls": (PARENT, ()),
    "oscillators": (PAD_CONTROLS, ("dut_ro_bank",)),
    "oscillators-and-kelvin": (PAD_CONTROLS, ("dut_ro_bank", "dut_meander_via_bank")),
}
# Selector bank 30 leaves no exit from the four pins of address 481 once the
# inherited keepouts and the VSS strap beside them are in the DEF. The record
# of the attempt is meander-routing/site-481.json.
UNROUTED = {"oscillators-and-kelvin": {f"{pin}_481" for pin in ("F1", "S1", "F2", "S2")}}
# The DEF counts half-nanometres and the stream counts nanometres.
DEF_UNITS = db.ICplxTrans(2.0)


def parent_record(stage, record=None):
    return Path(record) if record is not None else STAGES[stage][0]


def check_parent(definition, physical=None, record=PARENT):
    """Refuse a parent DEF or GDS other than the committed stage before this one."""
    expected = json.loads(Path(record).read_text())
    if digest(definition) != expected["def_sha256"]:
        raise ValueError("Stale parent DEF: not the committed parent stage")
    if physical is not None and digest(physical) != expected["gds_sha256"]:
        raise ValueError("Stale parent GDS: not the committed parent stage")
    return expected


def selected(nets, stage="pad-controls"):
    """The stage's nets and every net fixed before it."""
    banks = STAGES[stage][1]

    def routed_here(name, entry):
        if name in UNROUTED.get(stage, ()):
            return False
        if not banks:
            return name.startswith("static_")
        return any(cell in banks for cell, _ in PIN.findall(entry.split(" + USE ")[0]))

    return {
        name: entry
        for name, entry in nets.items()
        if "+ FIXED " in entry or routed_here(name, entry)
    }


def install(nets, routes, stage="pad-controls"):
    expected = selected(nets, stage)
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


def router_input(text, stage="pad-controls"):
    return write_section(text, "NETS", selected(section(text, "NETS"), stage))


def save_routes(parent, router, out, routes, image, record=None, stage="pad-controls"):
    """Save the routed nets and record what the router was given and reported."""
    check_parent(parent, record=parent_record(stage, record))
    prepared = router.read_bytes()
    source = prepared.decode()
    if source != router_input(parent.read_text(), stage):
        raise ValueError("The router input is not the one prepared from the parent")
    count, _ = blockage_block(source)
    routed = (out / "routed.def").read_bytes()
    text = routed.decode()
    expected = section(source, "COMPONENTS")
    actual = section(text, "COMPONENTS")
    if actual.keys() != expected.keys():
        raise ValueError("Router changed the component names")
    for name, placement in expected.items():
        if actual[name].split() != placement.split():
            raise ValueError(f"Router changed the placement of {name}")
    if blockage_block(text)[0] != count:
        raise ValueError("The router dropped a blockage")
    findings = out / "detail.drc"
    if not findings.is_file() or (drc := findings.read_bytes()):
        raise ValueError("The detailed router left design-rule findings")
    block = re.search(r"^NETS \d+ ;\n.*?^END NETS\n", text, re.M | re.S)[0]
    new = install(section(source, "NETS"), section(block, "NETS"), stage)
    # Verify the same bytes we parsed against the successful route.tcl run.
    checksums = out / "run.sha256"
    input_hash = sha256(prepared).hexdigest()
    expected_sums = (
        f"{input_hash}  input.def\n"
        f"{sha256(routed).hexdigest()}  routed.def\n"
        f"{sha256(drc).hexdigest()}  detail.drc\n"
    )
    if not checksums.is_file() or checksums.read_text() != expected_sums:
        raise ValueError(
            "The prepared DEF, routed DEF and DRC report must match run.sha256 "
            "from a completed OpenROAD run"
        )
    # No name or time in the header, so the same routes give the same archive.
    with open(routes, "wb") as raw, gzip.GzipFile("", "wb", 9, raw, 0) as f:
        f.write(block.encode())
    fresh = "\n".join(
        entry.split(" + ROUTED ", 1)[1]
        for name, entry in section(block, "NETS").items()
        if name in new
    )
    return {
        "parent_def_sha256": digest(parent),
        "router_input_sha256": input_hash,
        "router_image": image,
        "blockages": count,
        "routed_nets": len(new),
        "fixed_nets_kept": len(section(block, "NETS")) - len(new),
        "router_drc_findings": 0,
        "routing_layers": sorted(set(re.findall(r"(Metal\d) \(", fresh))),
        "vias": sorted(set(re.findall(r"\) (Via\d\S*)", fresh))),
        "routes_sha256": digest(routes),
    }


def top_metal(layout):
    top = layout.top_cell()
    return {
        metal: db.Region(top.shapes(layout.layer(number, 0)))
        for metal, number in sorted(STACK.items())
        if metal.startswith("Metal")
    }


def blocked_overlap(before, after, definition):
    """Area of the added top-level routing metal inside the DEF's blockages."""
    count, blocked = blockages(definition)
    overlap = {}
    for metal, drawn in after.items():
        added = (drawn - before[metal]).transformed(DEF_UNITS)
        overlap[metal] = (added & blocked[metal]).area() if metal in blocked else 0
    return count, overlap


def build(args, record=None):
    check_parent(args.source_def, args.source_gds, parent_record(args.stage, record))
    text = args.source_def.read_text()
    nets = section(text, "NETS")
    with gzip.open(args.routes, "rt") as f:
        new = install(nets, section(f.read(), "NETS"), args.stage)
    args.output_def.write_text(write_section(text, "NETS", nets))
    layout = stream(args.source_gds)
    outline = layout.top_cell().bbox()
    before = placements(layout, layout.top_cell(), args.source_def, args.lefs)
    source_metal = top_metal(layout)
    saved, added = add_carrier_routes(
        layout, args.source_def, args.output_def, args.lefs, args.tech, args.output_gds
    )
    after = placements(saved, saved.top_cell(), args.output_def, args.lefs)
    if set(before) != set(after) or saved.top_cell().bbox() != outline:
        raise ValueError("Carrier outline or placements changed")
    for name, inst in before.items():
        if after[name].trans != inst.trans or after[name].cell.name != inst.cell.name:
            raise ValueError(f"Placement changed for {name}")
    for master in {i.cell.name for i in before.values()}:
        match(saved.cell(master), layout.cell(master))
    count, overlap = blocked_overlap(source_metal, top_metal(saved), text)
    if any(overlap.values()):
        raise ValueError(f"New routes enter a routing blockage: {overlap}")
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
        "blockages": count,
        "added_metal_inside_blockages": overlap,
    }
    args.report.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    prepare = subs.add_parser("prepare")
    for name in ("source_def", "subset_def"):
        prepare.add_argument(name, type=Path)
    finish = subs.add_parser("routes")
    for name in ("source_def", "router_def", "router_output", "routes", "record"):
        finish.add_argument(name, type=Path)
    finish.add_argument("--image", required=True, help="router container image ID")
    apply = subs.add_parser("apply")
    for name in ("source_def", "source_gds", "lefs", "tech", "routes", "output_def", "output_gds", "report"):
        apply.add_argument(name, type=Path)
    # The stage alone selects the parent record. No option substitutes another.
    for command in (prepare, finish, apply):
        command.add_argument("--stage", choices=sorted(STAGES), default="pad-controls")
    args = parser.parse_args()
    if args.command == "prepare":
        check_parent(args.source_def, record=parent_record(args.stage))
        args.subset_def.write_text(
            router_input(args.source_def.read_text(), args.stage)
        )
    elif args.command == "routes":
        result = save_routes(
            args.source_def, args.router_def, args.router_output, args.routes,
            args.image, stage=args.stage,
        )
        args.record.write_text(json.dumps(result, indent=2) + "\n")
    else:
        build(args)
