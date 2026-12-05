"""Prepare, record and install one staged group of signal routes on chip_top.

`prepare` writes the router input: the full placement, blockages and fixed
special wiring with the stage's open nets and every net fixed before it.
`routes` checks the router's output and saves its NETS section with a record of
what the router was given. `apply` fixes those routes into the full DEF and
streams them. Every command refuses a parent other than the committed record of
the stage before it: the receiver stage for the 250 pad controls, and the
pad-control stage for the oscillator signals, alone or together with the Kelvin
signals. Those two groups share escapes at one selector bank, so the die takes
them from one route. The passive banks follow on that joint stream, and their
router input also blocks the exact metal and cuts of every route fixed before,
so `prepare` and `routes` need the carrier LEFs and the KLayout technology."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile

import klayout.db as db

from assemble import STACK, digest, route_masks, stream
from check_members import match
from layout.carrier import lef_files_in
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
JOINT = HERE / "meander-routing/routing.json"
PASSIVE_BANKS = ("dut_moscap_bank", "dut_pres_bank", "dut_area_diode_bank")
# Each stage's committed parent record and the banks whose open nets it routes.
STAGES = {
    "pad-controls": (PARENT, ()),
    "oscillators": (PAD_CONTROLS, ("dut_ro_bank",)),
    "oscillators-and-kelvin": (PAD_CONTROLS, ("dut_ro_bank", "dut_meander_via_bank")),
    "passives": (JOINT, PASSIVE_BANKS),
}
# Stages whose router input blocks the drawn metal of the routes fixed before.
# The router kept the FIXED records of the passive stage's parent on a first
# attempt and still drew new wires across them.
PROTECTED = {"passives"}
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
        if not banks:
            return name.startswith("static_")
        return any(cell in banks for cell, _ in PIN.findall(entry.split(" + USE ")[0]))

    return {
        name: entry
        for name, entry in nets.items()
        if "+ FIXED " in entry or routed_here(name, entry)
    }


def protect_fixed(text, lefs, tech):
    """Add router blockages on the exact signal metal and via cuts already installed."""
    lefs, tech = Path(lefs), Path(tech)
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


def install(nets, routes, stage="pad-controls", expected=None):
    expected = selected(nets, stage) if expected is None else expected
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


def router_input(text, stage="pad-controls", protect=None):
    """The stage's router input. `protect` is the carrier LEF folder and technology file."""
    if (stage in PROTECTED) != (protect is not None):
        raise ValueError(
            f"The {stage} stage requires the carrier LEFs and technology to block its fixed routes"
            if stage in PROTECTED
            else f"The {stage} stage is recorded without fixed-route blockages"
        )
    subset = write_section(text, "NETS", selected(section(text, "NETS"), stage))
    return protect_fixed(subset, *protect) if protect else subset


def save_routes(parent, router, out, routes, image, record=None, stage="pad-controls",
                protect=None):
    """Save the routed nets and record what the router was given and reported."""
    check_parent(parent, record=parent_record(stage, record))
    prepared = router.read_bytes()
    source = prepared.decode()
    if source != router_input(parent.read_text(), stage, protect):
        raise ValueError("The router input is not the one prepared from the parent")
    count, _ = blockage_block(source)
    added = count - blockage_block(parent.read_text())[0]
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
        **({"fixed_route_blockages": added} if stage in PROTECTED else {}),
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


def build(args, record=None, expected=None):
    check_parent(args.source_def, args.source_gds, parent_record(args.stage, record))
    text = args.source_def.read_text()
    nets = section(text, "NETS")
    with gzip.open(args.routes, "rt") as f:
        new = install(nets, section(f.read(), "NETS"), args.stage, expected)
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
    for command in (prepare, finish):
        command.add_argument("--protect-fixed", nargs=2, type=Path, metavar=("LEFS", "TECH"))
    args = parser.parse_args()
    if args.command != "apply":
        # Refuse before any output: a protected stage without its blockages, or
        # an earlier stage with blockages its record was not routed with.
        if args.stage in PROTECTED and not args.protect_fixed:
            parser.error(f"the {args.stage} stage requires --protect-fixed LEFS TECH")
        if args.stage not in PROTECTED and args.protect_fixed:
            parser.error(f"the {args.stage} stage does not take --protect-fixed")
    if args.command == "prepare":
        check_parent(args.source_def, record=parent_record(args.stage))
        subset = router_input(args.source_def.read_text(), args.stage, args.protect_fixed)
        args.subset_def.write_text(subset)
    elif args.command == "routes":
        result = save_routes(
            args.source_def, args.router_def, args.router_output, args.routes,
            args.image, stage=args.stage, protect=args.protect_fixed,
        )
        args.record.write_text(json.dumps(result, indent=2) + "\n")
    else:
        build(args)
