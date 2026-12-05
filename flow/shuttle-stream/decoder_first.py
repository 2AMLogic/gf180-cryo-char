"""Trial-route the decoder and the isolated FETs in either order, corridor closed.

The committed trial (`trial_route.py`) routes the isolated FETs before the
decoder, and on the exits 30 of their 64 nets leave the specimen row through the
corridor between the two large MIM specimens, where the decoder's escapes to
the selector banks above `spec_452` and `spec_453` pass as well. The operator's
route of 2026-12-05 on issue #330 found the decoder closing only with the
north-edge Metal2 and Metal3 dummy of `spec_452` cut back 2 µm, and the isolated
FETs closing only after the decoder and with their global routes kept out of
that corridor. Neither setting is in the committed trial, whose records bind
its driver and router script by digest.

This driver routes every stage with the committed driver's own input and
readback. The four stages before run from the committed placement with the
exits. The decoder then runs as the placement carries `spec_452` and again with
its two north keepouts cut as a rebuild in `selection_power.py` would carry them
(`mim_452_cut`), and the isolated FETs run before either or after either, with
or without a keepout closed to their global routes. `record` reads the stage
folders back, checks that each router input is the one prepared here from the
stage before it, and writes the record.

A keepout is closed by a region adjustment that takes all of its routing
capacity on Metal1 to Metal5 (`keepout`). A share below 1 raised the keepout's
resources on OpenROAD 26Q3-1510-g6cb3f2b704 instead of lowering them.

A trial is evidence about the placement, not a route to install."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

from layout.lef import parse_macro
from place_specimens import KEEPOUT, blockages, exits_placement
from prepare_carrier import section, write_section
from trial_route import OPENROAD, ROUTING, collect, digest, router_input
from specimen_banks import EXITS, write_views

HERE = Path(__file__).resolve().parent
DEVICE = HERE / "device-carrier"
SCRIPT = DEVICE / "decoder-first.tcl"
IMAGE = "openroad/orfs@sha256:bb7f31697fb8466ab61852fc796376cc16d9df38f762ccb733218b8a5e55824b"
PLACED = re.compile(r"(spec_45[2-5]) (\S+) \+ FIXED \( (\d+) (\d+) \) N")
POINT = re.compile(r"\( (\S+) (\S+)(?: \d+)? \)")
RECT = re.compile(r"RECT \( (-?\d+) (-?\d+) (-?\d+) (-?\d+) \)")
BEFORE = ("pad-controls", "oscillators-and-kelvin", "passives", "package")
ORDER = (*BEFORE, "decoder", "isolated-fets")
DECODERS = {"decoder": False, "decoder-mim-452-cut": True}
CHAINS = {
    "before-decoder": None,
    **{f"after-{name}": name for name in DECODERS},
}

CLOSED = 1.0


def outline(text, lefs, name):
    """A placed MIM specimen's outline in DEF units, from its placement and abstract."""
    master, x, y = PLACED.fullmatch(section(text, "COMPONENTS")[name]).groups()[1:]
    width, height = parse_macro(lefs / "mim.lef", master)["size_nm"]
    x, y = int(x), int(y)
    return x, y, x + 2 * width, y + 2 * height


def large(text, lefs):
    """The outlines of the two large MIM specimens, west and east, in DEF units."""
    west, east = (outline(text, lefs, name) for name in ("spec_454", "spec_455"))
    if west[2] >= east[0] or west[1] >= east[3] or east[1] >= west[3]:
        raise ValueError("The two large MIM specimens leave no corridor")
    return west, east


def corridor(text, lefs):
    """The open rectangle between the two large MIM specimens, in micrometres."""
    west, east = large(text, lefs)
    return [
        v / 2000
        for v in (west[2], min(west[1], east[1]), east[0], max(west[3], east[3]))
    ]


def keepout(text, lefs):
    """The rectangle global routing gives up to keep a stage out of the corridor, in
    micrometres: the corridor with the two specimens that bound it, so that every
    routing cell that touches the channel lies within it."""
    west, east = large(text, lefs)
    return [
        v / 2000
        for v in (west[0], min(west[1], east[1]), east[2], max(west[3], east[3]))
    ]


def mim_452_cut(definition, lefs):
    """The routing input a rebuild carries that cuts MIM 452's north-edge Metal2 and
    Metal3 dummy back 2 µm.

    The dummy reaches the specimen's north outline, and the 2 µm clearance the
    placement keeps around it ends 1.2 µm below selector bank 02, which sits
    3.2 µm above. A rebuild that cuts the dummy moves that clearance, so here
    each of the two keepouts that ends 2 µm above the outline ends on it.
    Returns the DEF and, by metal, each keepout before and after, in micrometres."""
    left, bottom, right, top = outline(definition, lefs, "spec_452")
    cut = {}

    def replace(found):
        metal, a, b, c, d = found[1], *map(int, found.group(2, 3, 4, 5))
        if (
            metal in ("Metal2", "Metal3")
            and d == top + 4000
            and a <= left + 4000
            and c >= right
            and bottom < b < top
        ):
            cut[metal] = [
                [v / 2000 for v in (a, b, c, d)],
                [v / 2000 for v in (a, b, c, top)],
            ]
            return found[0].replace(f"( {c} {d} )", f"( {c} {top} )", 1)
        return found[0]

    text, _ = re.subn(KEEPOUT, replace, definition)
    if set(cut) != {"Metal2", "Metal3"}:
        raise ValueError(
            f"Expected one keepout of spec_452 to end at its north clearance per metal, found {sorted(cut)}"
        )
    return text, cut


def crosses(entry, box):
    """Whether the wires of a routed net enter `box`, in DEF units.

    Each path of the route is read alone: its centreline segments and its end
    rectangle enter when they meet the box. A path that only carries a via has
    no segment."""
    for path in ROUTING.split(entry, maxsplit=1)[2].split("NEW "):
        points = []
        for x, y in POINT.findall(path):
            if not points and "*" in (x, y):
                raise ValueError("A route point repeats a point that is not there")
            last = points[-1] if points else None
            points.append(
                (
                    last[0] if x == "*" else int(x),
                    last[1] if y == "*" else int(y),
                )
            )
        if any(meets(span(a, b), box) for a, b in zip(points, points[1:])):
            return True
        for a, b, c, d in RECT.findall(path):
            if not points:
                raise ValueError("An end rectangle without a point")
            x, y = points[-1]
            a, b, c, d = int(a), int(b), int(c), int(d)
            if meets(span((x + a, y + b), (x + c, y + d)), box):
                return True
    return False


def span(one, other):
    """The rectangle given by two of its opposite corners."""
    return (
        (min(one[0], other[0]), min(one[1], other[1])),
        (max(one[0], other[0]), max(one[1], other[1])),
    )


def meets(rectangle, box):
    """Whether a rectangle given by its corners meets `box`."""
    (a, b), (c, d) = rectangle
    return c >= box[0] and a <= box[2] and d >= box[1] and b <= box[3]


def through_corridor(nets, row, box):
    """The nets one stage routed whose wires enter the corridor."""
    units = [2000 * v for v in box]
    return sorted(name for name in row.get("routed", []) if crosses(nets[name], units))


def run_stage(
    state, stage, out, following, lefs, tech, threads, iterations, closed=None
):
    """Route one stage; `closed` is the share of the keepout's capacity that its
    global routes give up."""
    text = state.read_text()
    subset, new = router_input(text, stage, lefs, tech)
    out.mkdir(parents=True, exist_ok=True)
    (out / "input.def").write_text(subset)
    box = corridor(text, lefs)
    environment = {
        "CARRIER_INPUT": f"{out.resolve()}/input.def",
        "CARRIER_LEFS": str(lefs.resolve()),
        "CARRIER_OUTPUT": str(out.resolve()),
        "TRIAL_THREADS": str(threads),
        "TRIAL_ITERS": str(iterations),
    }
    if closed is not None:
        environment.update(
            TRIAL_CORRIDOR=" ".join(str(v) for v in keepout(text, lefs)),
            TRIAL_CORRIDOR_ADJUSTMENT=str(closed),
        )
    mounts = []
    for path in (out, lefs, SCRIPT.parent):
        mounts += ["-v", f"{path.resolve()}:{path.resolve()}"]
    command = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--platform",
        "linux/amd64",
        *mounts,
        *(
            part
            for name, value in environment.items()
            for part in ("-e", f"{name}={value}")
        ),
        IMAGE,
        OPENROAD,
        "-no_init",
        "-exit",
        str(SCRIPT.resolve()),
    ]
    start = time.time()
    with (out / "route.log").open("w") as log:
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False)
    (out / "run.json").write_text(
        json.dumps(
            {
                "runtime_s": round(time.time() - start),
                "threads": threads,
                "iteration_limit": iterations,
                "corridor_adjustment": closed,
            }
        )
    )
    row, nets = collect(text, stage, out, new)
    row["through_corridor"] = through_corridor(nets, row, box)
    following.write_text(write_section(text, "NETS", nets))
    return row


def read_stage(state, stage, out, lefs, tech):
    """One routed stage as the committed driver reads it, from the DEF text it started
    from, after checking its input."""
    subset, new = router_input(state, stage, lefs, tech)
    if subset != (out / "input.def").read_text():
        raise ValueError(f"The {stage} router input is not the one prepared here")
    row, nets = collect(state, stage, out, new)
    row.update(json.loads((out / "run.json").read_text()))
    row["through_corridor"] = through_corridor(nets, row, corridor(state, lefs))
    applied = re.search(
        r"^TRIAL_CORRIDOR_APPLIED( [\d.]+){4} -adjustment [\d.]+$",
        (out / "route.log").read_text(),
        re.M,
    )
    if applied:
        row["keepout_um"] = [float(v) for v in applied[0].split()[1:5]]
    elif row["corridor_adjustment"] is not None:
        raise ValueError(
            f"The {stage} router was not given the corridor it was to keep out of"
        )
    return row, write_section(state, "NETS", nets)


def version(out):
    """The OpenROAD build a stage's log names on its first line."""
    return (out / "route.log").read_text().splitlines()[0].split()[1]


def record(args):
    """Rebuild every stage's input from the stage before it and summarize the outputs."""
    bank, layers = next(iter(EXITS.items()))
    committed = gzip.decompress((DEVICE / "input.def.gz").read_bytes())
    placement = json.loads((DEVICE / "placement.json").read_text())
    if sha256(committed).hexdigest() != placement["def_sha256"]:
        raise ValueError("The committed placement DEF is not the one recorded")
    with tempfile.TemporaryDirectory() as scratch:
        here = Path(scratch)
        views = write_views(here / "views.gds", here / "lef")[bank]
        opened = write_views(here / "exits.gds", here / "exit-lef", exits=True)[bank]
        state, removed = exits_placement(
            committed.decode(),
            bank,
            views,
            opened,
            placement["placements_nm"][bank][:2],
        )
        views_digest = digest(here / "exits.gds")
    if sha256(state.encode()).hexdigest() != digest(args.placement):
        raise ValueError(
            "The first state is not the committed placement with the exits"
        )
    lefs, tech, work = args.lefs, args.tech, args.work
    rows, text, folders = {}, state, []
    for stage in BEFORE:
        rows[stage], text = read_stage(text, stage, work / stage, lefs, tech)
        folders.append(work / stage)
    decoders, starts, cuts = {}, {"before-decoder": text}, {}
    for name, cut in DECODERS.items():
        if (work / name).is_dir():
            parent, cuts[name] = mim_452_cut(text, lefs) if cut else (text, None)
            decoders[name], starts[f"after-{name}"] = read_stage(
                parent, "decoder", work / name, lefs, tech
            )
            folders.append(work / name)
    if not decoders:
        raise ValueError("No decoder was routed")
    runs = {}
    for chain, decoder in CHAINS.items():
        for out in sorted(
            (work / (chain if decoder is None else decoder)).glob("isolated-fets-*")
        ):
            row, _ = read_stage(starts[chain], "isolated-fets", out, lefs, tech)
            runs.setdefault(chain, {})[out.name.removeprefix("isolated-fets-")] = row
            folders.append(out)
    builds = {version(out) for out in folders}
    if len(builds) != 1:
        raise ValueError(
            f"The stages ran on more than one OpenROAD build: {sorted(builds)}"
        )
    return {
        "placement_def_sha256": placement["def_sha256"],
        "exits": list(layers),
        "exits_placement_def_sha256": digest(args.placement),
        "keepouts_removed": removed,
        "specimen_views_sha256": views_digest,
        "lef_sha256": {
            name: digest(lefs / name) for name in ("dut_isofet_bank.lef", "mim.lef")
        },
        "blockages": blockages(state)[0],
        "corridor_um": corridor(state, lefs),
        "keepout_um": keepout(state, lefs),
        "mim_452_cut_um": {name: cuts[name] for name in sorted(cuts)},
        "router_image": IMAGE,
        "openroad": builds.pop(),
        "driver_sha256": digest(HERE / "trial_route.py"),
        "route_script_sha256": digest(DEVICE / "trial-route.tcl"),
        "order_driver_sha256": digest(__file__),
        "order_script_sha256": digest(SCRIPT),
        "stage_order": list(ORDER),
        "stages_before": {stage: rows[stage] for stage in BEFORE},
        "decoders": decoders,
        "isolated_fets": runs,
    }


def brief(row):
    return json.dumps(
        {
            k: v
            for k, v in row.items()
            if k not in ("routed", "first_findings", "through_corridor")
        }
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    first = subs.add_parser("cut")
    for name in ("state", "output", "lefs"):
        first.add_argument(name, type=Path)
    one = subs.add_parser("stage")
    one.add_argument("state", type=Path)
    one.add_argument("stage", choices=ORDER)
    for name in ("out", "following", "lefs", "tech"):
        one.add_argument(name, type=Path)
    one.add_argument("--threads", type=int, default=2)
    one.add_argument("--iterations", type=int, default=64)
    one.add_argument("--corridor", type=float, default=None)
    summary = subs.add_parser("record")
    for name in ("placement", "work", "lefs", "tech", "output"):
        summary.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.command == "cut":
        text, cut = mim_452_cut(args.state.read_text(), args.lefs)
        args.output.write_text(text)
        print(json.dumps(cut))
    elif args.command == "stage":
        print(
            brief(
                run_stage(
                    args.state,
                    args.stage,
                    args.out,
                    args.following,
                    args.lefs,
                    args.tech,
                    args.threads,
                    args.iterations,
                    args.corridor,
                )
            )
        )
    else:
        args.output.write_text(json.dumps(record(args), indent=1) + "\n")
