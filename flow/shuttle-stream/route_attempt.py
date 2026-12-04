"""Record a detailed-route attempt on the nets a stage leaves open.

`input` writes the stage's parent with its fixed nets and only the stage's
unrouted nets left to route. `record` saves what the router then reported, so a
net stays open on the strength of a repeatable finding and not of a note."""

import argparse
import json
from pathlib import Path
import re

from assemble import digest
from fixture_routes import STAGES, UNROUTED, check_parent
from prepare_carrier import section, write_section
from route_receiver import blockage_block

FINDING = re.compile(
    r"violation type: (.+)\n\s+srcs: (.*)\n\s+bbox = \(\s*([\d.]+), ([\d.]+)\s*\) - "
    r"\(\s*([\d.]+), ([\d.]+)\s*\) on Layer (\S+)"
)


def attempt_input(text, stage):
    nets = section(text, "NETS")
    names = UNROUTED[stage]
    if not names <= set(nets) or any("+ FIXED " in nets[name] for name in names):
        raise ValueError("An unrouted net is missing from the parent or already fixed")
    kept = {n: e for n, e in nets.items() if "+ FIXED " in e or n in names}
    return write_section(text, "NETS", kept)


def findings(report):
    """Router findings as type, the nets named, layer and box in micrometres."""
    rows = []
    for kind, sources, x1, y1, x2, y2, layer in FINDING.findall(report):
        rows.append(
            {
                "type": kind.strip(),
                "nets": sorted(set(re.findall(r"net:(\S+)", sources))),
                "obstructions": sources.count("obstruction:"),
                "layer": layer,
                "box_um": [float(v) for v in (x1, y1, x2, y2)],
            }
        )
    if len(rows) != report.count("violation type:"):
        raise ValueError("Unreadable detailed-router finding")
    return rows


def record(parent, router, out, image, stage):
    check_parent(parent, record=STAGES[stage][0])
    source = router.read_text()
    if source != attempt_input(parent.read_text(), stage):
        raise ValueError("The router input is not the one prepared from the parent")
    count, _ = blockage_block(source)
    if blockage_block((out / "routed.def").read_text())[0] != count:
        raise ValueError("The router dropped a blockage")
    rows = findings((out / "detail.drc").read_text())
    return {
        "parent_def_sha256": digest(parent),
        "router_input_sha256": digest(router),
        "router_image": image,
        "blockages": count,
        "nets": sorted(UNROUTED[stage]),
        "fixed_nets_kept": len(section(source, "NETS")) - len(UNROUTED[stage]),
        "router_drc_findings": len(rows),
        "findings": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    prepare = subs.add_parser("input")
    for name in ("source_def", "subset_def"):
        prepare.add_argument(name, type=Path)
    finish = subs.add_parser("record")
    for name in ("source_def", "router_def", "router_output", "record"):
        finish.add_argument(name, type=Path)
    finish.add_argument("--image", required=True, help="router container image ID")
    for command in (prepare, finish):
        command.add_argument("--stage", choices=sorted(UNROUTED), required=True)
    args = parser.parse_args()
    if args.command == "input":
        check_parent(args.source_def, record=STAGES[args.stage][0])
        args.subset_def.write_text(
            attempt_input(args.source_def.read_text(), args.stage)
        )
    else:
        result = record(
            args.source_def, args.router_def, args.router_output, args.image, args.stage
        )
        args.record.write_text(json.dumps(result, indent=2) + "\n")
