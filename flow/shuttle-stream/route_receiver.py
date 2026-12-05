"""Prepare the nine-net receiver route for OpenROAD and save its result.

`input` writes the full placement, blockages and fixed special wiring with only
the nine receiver nets left to route. `routes` checks the router's output, saves
the routed NETS section that `receiver_mode.py` fixes into the full DEF and
records the input, blockage count and result."""

import argparse
import json
from pathlib import Path
import re

from assemble import digest, lef_sizes, parse_components, stream
from prepare_carrier import section, write_section
from probe_carrier import placements
from receiver_mode import CONTROLS, INVERTER, MODE_NETS, PAD, ties_and_inverter

RECEIVER_NETS = (*MODE_NETS, *(f"static_{PAD}_{pin}" for pin in CONTROLS))


def router_input(physical, definition, lefs, output):
    layout = stream(physical)
    top = layout.top_cell()
    placed = placements(layout, top, definition, lefs)
    text = definition.read_text()
    cells, nets = (section(text, name) for name in ("COMPONENTS", "NETS"))
    if INVERTER in placed:
        raise ValueError("The source DEF already contains the receiver inverter")
    ties_and_inverter(
        layout,
        top,
        cells,
        parse_components(definition),
        nets,
        placed,
        lef_sizes(sorted(lefs.glob("*.lef"))),
    )
    open_nets = {name: nets[name] for name in sorted(RECEIVER_NETS)}
    if any(" + ROUTED " in net or " + FIXED " in net for net in open_nets.values()):
        raise ValueError("A receiver net is already routed in the source DEF")
    text = write_section(write_section(text, "COMPONENTS", cells), "NETS", open_nets)
    output.write_text(text)
    return len(cells), len(open_nets)


def blockage_block(text):
    block = re.search(r"^BLOCKAGES (\d+) ;\n.*?^END BLOCKAGES$", text, re.M | re.S)
    if not block:
        raise ValueError("Missing DEF blockages")
    return int(block[1]), block[0]


def save_routes(parent, router, out, routes, image):
    """Save the routed nets and record what the router was given and reported."""
    source = router.read_text()
    count, keepouts = blockage_block(source)
    if keepouts != blockage_block(parent.read_text())[1]:
        raise ValueError("The router input changed the parent's blockages")
    text = (out / "routed.def").read_text()
    if blockage_block(text)[0] != count:
        raise ValueError("The router dropped a blockage")
    nets = section(text, "NETS")
    if set(nets) != set(RECEIVER_NETS) or not all(
        " + ROUTED " in net for net in nets.values()
    ):
        raise ValueError("Expected nine routed receiver nets from the router")
    findings = out / "detail.drc"
    if not findings.is_file() or findings.stat().st_size:
        raise ValueError("The detailed router left design-rule findings")
    block = re.search(r"^NETS \d+ ;\n.*?^END NETS\n", text, re.M | re.S)[0]
    routes.write_text(block)
    layers = sorted(set(re.findall(r"(?:ROUTED|NEW) (\S+) ", block)))
    return {
        "parent_def_sha256": digest(parent),
        "router_input_sha256": digest(router),
        "router_image": image,
        "blockages": count,
        "routed_nets": len(nets),
        "router_drc_findings": 0,
        "routing_layers": layers,
        "vias": sorted(set(re.findall(r"\) (Via\d\S*)", block))),
        "routes_sha256": digest(routes),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("input")
    for name in ("parent_gds", "parent_def", "lefs", "router_def"):
        start.add_argument(name, type=Path)
    finish = commands.add_parser("routes")
    for name in ("parent_def", "router_def", "router_output", "routes", "record"):
        finish.add_argument(name, type=Path)
    finish.add_argument("--image", required=True, help="router container image ID")
    args = parser.parse_args()
    if args.command == "input":
        print(*router_input(args.parent_gds, args.parent_def, args.lefs, args.router_def))
    else:
        result = save_routes(
            args.parent_def, args.router_def, args.router_output, args.routes, args.image
        )
        args.record.write_text(json.dumps(result, indent=2) + "\n")
