"""Trial-route every signal of a placement in the order the routing stages take them.

`init` adds the receiver stage's cells and nets, unrouted, to a placement DEF.
`stage` routes one group of nets with every earlier group fixed and writes the
DEF the next stage starts from. A net named in a detailed-router finding is left
open; the others are fixed. `record` reads the stage folders back, checks that
each router input is the one this script prepares from the stage before it, and
writes the record kept with the placement.

A trial is evidence about the placement, not a route to install: it runs the
router with more threads than the routing stages do and caps the iterations of
the stages that do not converge. The routing stages rebuild their own routes."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

from prepare_carrier import section, write_section

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "device-carrier/trial-route.tcl"
IMAGE = "sha256:80baaa1948a240f8d394f03d80ff1762e86dd3810205dac2b9ce41896df94774"
OPENROAD = "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad"
PIN = re.compile(r"\( (\S+) (\S+) \)")
ROUTING = re.compile(r"\s+\+ (FIXED|ROUTED) ")
FINDING = re.compile(
    r"violation type: (.+)\n\s+srcs: (.*)\n(?:.*\n)*?\s+bbox = \(\s*([\d.]+), ([\d.]+)\s*\) - "
    r"\(\s*([\d.]+), ([\d.]+)\s*\) on Layer (\S+)"
)
RECEIVER = {"ro_read", "ro_read_b"} | {
    f"static_pad802_{pin}" for pin in ("IE", "PD", "OE", "PU", "A", "CS", "SL")
}
ARRAYS = ("nnative", "nthick", "pthick", "nthin", "pthin")


def instances(entry):
    return {inst for inst, _ in PIN.findall(entry.split(" + USE ")[0])}


def touches(*names):
    return lambda net, entry: bool(instances(entry) & set(names))


def between(first, second):
    def chosen(net, entry):
        found = instances(entry)
        return first in found and any(name.startswith(second) for name in found)

    return chosen


# Each stage takes the nets its rule names that no earlier stage has fixed.
STAGES = {
    "receiver": lambda net, entry: net in RECEIVER,
    "pad-controls": lambda net, entry: net.startswith("static_"),
    "oscillators-and-kelvin": touches("dut_ro_bank", "dut_meander_via_bank"),
    "passives": touches("dut_moscap_bank", "dut_pres_bank", "dut_area_diode_bank"),
    "package": between("ctrl", "pad"),
    "isolated-fets": touches("dut_isofet_bank"),
    "decoder": between("ctrl", "sw_bank_"),
    **{f"array-{kind}": touches(f"dut_array_{kind}") for kind in ARRAYS},
}


def selected(nets, stage):
    """The nets the stage's router is given, in DEF order: those it opens and every net fixed before it."""
    return {name: entry for name, entry in nets.items() if "+ FIXED " in entry or STAGES[stage](name, entry)}


# The trial blocks the exact metal of the routes already fixed in every stage,
# as the routing stages do from the passive banks on.


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def init(candidate, receiver, state):
    """Add the receiver stage's retyped ties, inverter and two nets, unrouted."""
    text = candidate.read_text()
    reference = receiver.read_text()
    cells, nets = section(text, "COMPONENTS"), section(text, "NETS")
    for name, entry in section(reference, "COMPONENTS").items():
        if cells.get(name) != entry:
            cells[name] = entry
    declared = section(reference, "NETS")
    for name in sorted(RECEIVER):
        nets[name] = ROUTING.split(declared[name], maxsplit=1)[0]
    state.write_text(
        write_section(write_section(text, "COMPONENTS", cells), "NETS", nets)
    )
    return len(cells), len(nets)


def findings(report):
    """Router findings as type, the nets named, layer and box in micrometres."""
    rows = [
        {
            "type": kind.strip(),
            "nets": sorted(set(re.findall(r"net:(\S+)", sources))),
            "obstructions": sources.count("obstruction:"),
            "layer": layer,
            "box_um": [float(v) for v in (x1, y1, x2, y2)],
        }
        for kind, sources, x1, y1, x2, y2, layer in FINDING.findall(report)
    ]
    if len(rows) != report.count("violation type:"):
        raise ValueError("Unreadable detailed-router finding")
    return rows


def fixed_metal(text, lefs, tech):
    """Boxes, in DEF units by layer, of the metal and cuts of the fixed signal routes."""
    import klayout.db as db
    from assemble import route_masks

    fixed = {n: e for n, e in section(text, "NETS").items() if "+ FIXED " in e}
    with tempfile.TemporaryDirectory() as scratch:
        source = Path(scratch) / "fixed.def"
        source.write_text(
            write_section(write_section(text, "SPECIALNETS", {}), "NETS", fixed)
        )
        masks = route_masks(source, tech, lefs=sorted(lefs.glob("*.lef")))
    boxes = {}
    for layer, region in masks.items():
        parts = [p.bbox() for p in region.merged().decompose_trapezoids_to_region().each()]
        if parts:
            boxes[layer] = [(b.left, b.bottom, b.right, b.top) for b in parts]
    return boxes


def blocked_metal(placement, routed, lefs, tech):
    """Area of the fixed trial routes inside the placement's blockages, by metal."""
    import klayout.db as db
    from place_specimens import blockages

    _, blocked = blockages(placement)
    inside = {}
    for layer, boxes in sorted(fixed_metal(routed, lefs, tech).items()):
        if layer in blocked:
            wires = db.Region()
            for box in boxes:
                wires.insert(db.Box(*box))
            inside[layer] = (wires & blocked[layer]).area() // 4
    return inside


def protect_fixed(text, boxes):
    """Add a router blockage on each box of already fixed route metal."""
    rows = [
        f"- LAYER {layer}\n  RECT ( {a} {b} ) ( {c} {d} ) ;"
        for layer, found in boxes.items()
        for a, b, c, d in found
    ]
    text, count = re.subn(
        r"^BLOCKAGES (\d+) ;$",
        lambda m: f"BLOCKAGES {int(m[1]) + len(rows)} ;",
        text,
        flags=re.M,
    )
    if count != 1 or text.count("END BLOCKAGES") != 1:
        raise ValueError("Expected a single BLOCKAGES section")
    return text.replace("END BLOCKAGES", "\n".join([*rows, "END BLOCKAGES"]))


def router_input(text, stage, lefs, tech):
    """The stage's open nets with every fixed net, and the nets it opens."""
    chosen = selected(section(text, "NETS"), stage)
    new = [name for name, entry in chosen.items() if "+ FIXED " not in entry]
    subset = write_section(text, "NETS", chosen)
    subset = protect_fixed(subset, fixed_metal(subset, lefs, tech))
    return subset, new


def collect(text, stage, out, new):
    """Read one stage's router output; return its row and the nets with their new routes."""
    nets = section(text, "NETS")
    log = (out / "route.log").read_text()
    row = {
        "stage": stage,
        "nets": len(new),
        "fixed_nets_before": sum("+ FIXED " in e for e in nets.values()),
        "router_input_sha256": digest(out / "input.def"),
    }
    overflow = re.findall(
        r"^Total\s+\d+\s+\d+\s+[\d.]+%\s+(\d+)\s*/\s*(\d+)\s*/\s*(\d+)", log, re.M
    )
    if overflow:
        row["global_route_overflow_h_v_total"] = [int(v) for v in overflow[-1]]
    if not (out / "routed.def").is_file():
        row["detailed_routed"] = False
        return row, nets
    rows = findings((out / "detail.drc").read_text())
    block = re.search(
        r"^NETS \d+ ;\n.*?^END NETS\n", (out / "routed.def").read_text(), re.M | re.S
    )[0]
    routed = section(block, "NETS")
    named = {name for finding in rows for name in finding["nets"]}
    opened = []
    for name in new:
        fields = ROUTING.split(routed[name], maxsplit=1)
        if name in named or len(fields) != 3:
            opened.append(name)
        else:
            nets[name] += "\n      + FIXED " + fields[2]
    for name, entry in section(text, "NETS").items():
        if "+ FIXED " in entry:
            kept = ROUTING.split(routed[name], maxsplit=1)
            if kept[1] != "FIXED" or kept[2].split() != ROUTING.split(entry, maxsplit=1)[2].split():
                raise ValueError(f"The router changed the fixed net {name}")
    kinds = {}
    for finding in rows:
        key = f"{finding['type']} {finding['layer']}"
        kinds[key] = kinds.get(key, 0) + 1
    iterations = re.findall(r"Start (\d+)(?:st|nd|rd|th) (?:optimization|stubborn tiles|guides tiles) iteration", log)
    row.update(
        detailed_routed=True,
        detailed_route_iterations=int(iterations[-1]) if iterations else 0,
        router_drc_findings=len(rows),
        findings_by_type_and_layer=dict(sorted(kinds.items())),
        routed=sorted(set(new) - set(opened)),
        left_open=sorted(opened),
        first_findings=rows[:12],
    )
    return row, nets


def run_stage(state, stage, out, following, lefs, tech, threads, iterations):
    text = state.read_text()
    subset, new = router_input(text, stage, lefs, tech)
    out.mkdir(parents=True, exist_ok=True)
    (out / "input.def").write_text(subset)
    mounts = []
    for path in (out, lefs, SCRIPT.parent):
        mounts += ["-v", f"{path.resolve()}:{path.resolve()}"]
    command = [
        "docker", "run", "--rm", "-i", "--platform", "linux/amd64", *mounts,
        "-e", f"CARRIER_INPUT={out.resolve()}/input.def",
        "-e", f"CARRIER_LEFS={lefs.resolve()}",
        "-e", f"CARRIER_OUTPUT={out.resolve()}",
        "-e", f"TRIAL_THREADS={threads}",
        "-e", f"TRIAL_ITERS={iterations}",
        IMAGE, OPENROAD, "-no_init", "-exit", str(SCRIPT.resolve()),
    ]
    start = time.time()
    with (out / "route.log").open("w") as log:
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False)
    (out / "run.json").write_text(
        json.dumps(
            {"runtime_s": round(time.time() - start), "threads": threads,
             "iteration_limit": iterations}
        )
    )
    row, nets = collect(text, stage, out, new)
    following.write_text(write_section(text, "NETS", nets))
    return row


def record(args):
    """Rebuild every stage's input from the stage before it and summarize the outputs."""
    text = args.state.read_text()
    rows = []
    for stage in args.stages:
        out = args.work / stage
        subset, new = router_input(text, stage, args.lefs, args.tech)
        if subset != (out / "input.def").read_text():
            raise ValueError(f"The {stage} router input is not the one prepared here")
        row, nets = collect(text, stage, out, new)
        row.update(json.loads((out / "run.json").read_text()))
        rows.append(row)
        text = write_section(text, "NETS", nets)
    placement = json.loads((HERE / "device-carrier/placement.json").read_text())
    if digest(args.placement) != placement["def_sha256"]:
        raise ValueError("The trial was not run on the committed placement DEF")
    with tempfile.TemporaryDirectory() as scratch:
        start = Path(scratch) / "state.def"
        init(args.placement, args.receiver, start)
        if start.read_text() != args.state.read_text():
            raise ValueError("The first state is not the placement with the receiver nets")
    count = int(re.search(r"^BLOCKAGES (\d+) ;$", args.placement.read_text(), re.M)[1])
    inside = blocked_metal(args.placement.read_text(), text, args.lefs, args.tech)
    if any(inside.values()):
        raise ValueError(f"Trial routes enter a routing blockage: {inside}")
    return {
        "placement_def_sha256": placement["def_sha256"],
        "placement_gds_sha256": placement["gds_sha256"],
        "specimen_views_sha256": placement["specimen_views_sha256"],
        "receiver_reference_def_sha256": digest(args.receiver),
        "blockages": count,
        "router_image": IMAGE,
        "driver_sha256": digest(__file__),
        "route_script_sha256": digest(SCRIPT),
        "routed_metal_inside_blockages_nm2": inside,
        "stage_order": list(args.stages),
        "stages": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    first = subs.add_parser("init")
    for name in ("placement", "receiver", "state"):
        first.add_argument(name, type=Path)
    one = subs.add_parser("stage")
    one.add_argument("state", type=Path)
    one.add_argument("stage", choices=sorted(STAGES))
    for name in ("out", "following", "lefs", "tech"):
        one.add_argument(name, type=Path)
    one.add_argument("--threads", type=int, default=4)
    one.add_argument("--iterations", type=int, default=64)
    summary = subs.add_parser("record")
    for name in ("placement", "receiver", "state", "work", "lefs", "tech", "output"):
        summary.add_argument(name, type=Path)
    summary.add_argument("stages", nargs="+", choices=sorted(STAGES))
    args = parser.parse_args()
    if args.command == "init":
        print(*init(args.placement, args.receiver, args.state))
    elif args.command == "stage":
        row = run_stage(
            args.state, args.stage, args.out, args.following, args.lefs, args.tech,
            args.threads, args.iterations,
        )
        print(json.dumps({k: v for k, v in row.items() if k not in ("routed", "first_findings")}))
    else:
        args.output.write_text(json.dumps(record(args), indent=1) + "\n")
