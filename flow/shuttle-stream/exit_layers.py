"""Trial-route the isolated FETs and the decoder with the exits on chosen layers, either first.

`decoder_first.py` measures both stages on `EXITS`, the layers committed in
`specimen_banks.py`, and its record binds that driver by digest. On those layers
the isolated FETs close before the decoder only with their global routes kept
out of the MIM corridor, the decoder closes only with the two north keepouts of
`spec_452` cut, and after either decoder the isolated FETs do not close. The
decoder after the isolated FETs is not measured there, and neither stage was
measured with the bank giving up another pair of layers.

This driver changes none of that. `place` builds the views with the layers it is
given and the placement DEF a rebuild carries with them. `stage` and `cut` are
the committed order driver's own. `record` reads one folder per pair of layers,
named `L1-L2`, each holding the placement DEF `place` wrote, the staged abstracts
in `lefs` and the stage folders of two chains, `isolated-fets-first` and
`decoder-first`. It rebuilds each placement from the committed one, checks that
each router input is the one prepared from the stage before it, and writes one
record. In the first chain the isolated FETs follow the package stage and every
decoder follows its isolated FETs named in `FIRST`; in the second the one
decoder follows the package stage and the isolated FETs follow it. A pair
without the second chain's folder is recorded with the first alone, and a chain
folder with a suffix, as `isolated-fets-first-4-threads`, records that chain run
again on its own.

A trial is evidence about the placement, not a route to install."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile

from decoder_first import (
    BEFORE,
    DECODERS,
    IMAGE,
    ORDER,
    corridor,
    keepout,
    mim_452_cut,
    read_stage,
    run_stage,
)
from place_specimens import blockages, exits_placement
from specimen_banks import EXITS, METALS, write_views
from trial_route import digest

HERE = Path(__file__).resolve().parent
DEVICE = HERE / "device-carrier"
BANK = next(iter(EXITS))
# The isolated-FET run of the first chain that the decoders of that chain follow.
FIRST = "isolated-fets-closed"
CHAINS = ("isolated-fets-first", "decoder-first")
# The stages of each chain, in the order it routes them.
ORDER_OF = {
    "isolated-fets-first": ("isolated-fets", "decoder"),
    "decoder-first": ("decoder", "isolated-fets"),
}
# A run folder ending so repeats the run it names: the second route of the nets the
# stage left open, with its other nets fixed.
AGAIN = "-again"
PLACEMENT = "exits-placement.def"
FOLDER = re.compile(r"(\d\d)-(\d\d)")


def placed(definition, layers, destination=None, directory=None):
    """The committed placement DEF as a rebuild carries it when the bank gives up
    `layers`, and what the views record of them. Given `destination` and
    `directory`, the exit views and their abstracts are written there as well."""
    with tempfile.TemporaryDirectory() as scratch:
        here = Path(scratch)
        committed = write_views(here / "views.gds", here / "lef")[BANK]
        if destination is None:
            destination, directory = here / "exits.gds", here / "exit-lef"
        opened = write_views(destination, directory, exits=True, layers=layers)[BANK]
        origin = json.loads((DEVICE / "placement.json").read_text())["placements_nm"][
            BANK
        ][:2]
        state, removed = exits_placement(definition, BANK, committed, opened, origin)
        facts = {
            "keepouts_removed": removed,
            "dummy_dropped_for_exits_nm2": opened["dummy_dropped_for_exits_nm2"],
            "specimen_views_sha256": digest(destination),
            "lef_sha256": {BANK + ".lef": digest(directory / (BANK + ".lef"))},
        }
    return state, facts


def build(out):
    """The OpenROAD build a stage's log names, below any line its launcher printed."""
    lines = (out / "route.log").read_text().splitlines()
    return next(line.split()[1] for line in lines if line.startswith("OpenROAD "))


def named(folder):
    """The record's name of a pair of layers, from its folder `L1-L2`."""
    return "_and_".join(METALS[int(n)].lower() for n in layers(folder))


def layers(folder):
    """The pair of exit layers a folder `L1-L2` names, as GDS layer numbers."""
    return FOLDER.fullmatch(folder.name).groups()


def chain_of(name):
    """The chain a stage folder routes, `isolated-fets-first` or `decoder-first`, or
    None. A folder named after a chain with a suffix routes that chain on its own."""
    return next(
        (chain for chain in CHAINS if name == chain or name.startswith(chain + "-")),
        None,
    )


def decoder_input(name, text, lefs):
    """The state a decoder run starts from, with MIM 452 cut when its name says so."""
    return mim_452_cut(text, lefs) if DECODERS[name] else (text, None)


def run_of(name):
    """The stage a run folder routes, that name without `AGAIN`, and whether it repeats
    the run it names."""
    base = name.removesuffix(AGAIN)
    if base.startswith("decoder"):
        if base not in DECODERS:
            raise ValueError(f"Unknown decoder run {name}")
        return "decoder", base, base != name
    if base.startswith("isolated-fets"):
        return "isolated-fets", base, base != name
    raise ValueError(f"Unknown run folder {name}")


def read_chain(chain, kind, after, lefs, tech, cuts):
    """One chain's runs, each read back from the state it starts from, and their
    folders. The chain's first stage follows the package stage, a decoder there with
    MIM 452 cut as its name says. Its second stage follows the isolated FETs named in
    `FIRST`, or the chain's one decoder. A run repeated with `AGAIN` follows the run
    it repeats, on a state that already carries the cut."""
    runs, states = {}, {}
    folders = sorted(path for path in chain.iterdir() if path.is_dir())
    first, second = ORDER_OF[kind]
    stages = {path.name: run_of(path.name) for path in folders}
    if not any(stage == first for stage, _, _ in stages.values()):
        raise ValueError(f"{chain} routes no {first}")
    for stage_to_read in (first, second):
        follow = None
        if stage_to_read == second and any(
            stage == second for stage, _, _ in stages.values()
        ):
            if kind == "isolated-fets-first":
                if FIRST not in states:
                    raise ValueError(f"{chain} does not route the isolated FETs as {FIRST}")
                follow = states[FIRST]
            else:
                (lead,) = [name for name in states if not name.endswith(AGAIN)]
                follow = states[lead]
        for out in folders:
            stage, base, again = stages[out.name]
            if stage != stage_to_read:
                continue
            if again:
                if base not in states:
                    raise ValueError(f"{out.name} repeats a run routed after it, or none")
                parent, cuts[f"{chain.name}/{out.name}"] = states[base], None
            elif stage == "decoder":
                text = after if follow is None else follow
                parent, cuts[f"{chain.name}/{out.name}"] = decoder_input(base, text, lefs)
            else:
                parent = after if follow is None else follow
            runs[out.name], states[out.name] = read_stage(parent, stage, out, lefs, tech)
    return runs, [chain / name for name in runs]


def measured(folder, definition, tech):
    """One pair of layers: its placement, the stages before and both chains, read back
    from `folder` and checked against the committed placement."""
    pair = tuple(int(n) for n in layers(folder))
    state, facts = placed(definition, pair)
    placement = folder / PLACEMENT
    if state != placement.read_text():
        raise ValueError(f"{placement} is not the committed placement with these exits")
    lefs = folder / "lefs"
    if digest(lefs / (BANK + ".lef")) != facts["lef_sha256"][BANK + ".lef"]:
        raise ValueError(
            f"The staged {BANK}.lef of {folder.name} is not the one these exits build"
        )
    rows, folders, text = {}, [], state
    for stage in BEFORE:
        rows[stage], text = read_stage(text, stage, folder / stage, lefs, tech)
        folders.append(folder / stage)
    after, chains, cuts = text, {}, {}
    chains_here = [
        path for path in folder.iterdir() if path.is_dir() and chain_of(path.name)
    ]
    for chain in sorted(
        chains_here, key=lambda path: (CHAINS.index(chain_of(path.name)), path.name)
    ):
        runs, found = read_chain(
            chain, chain_of(chain.name), after, lefs, tech, cuts
        )
        if runs:
            chains[chain.name] = runs
            folders += found
    if not chains:
        raise ValueError(f"No stage was routed under {folder}")
    return (
        {
            "exits": list(pair),
            **facts,
            "exits_placement_def_sha256": digest(placement),
            "blockages": blockages(state)[0],
            "mim_452_cut_um": cuts,
            "stages_before": {stage: rows[stage] for stage in BEFORE},
            "chains": chains,
        },
        folders,
        state,
    )


def record(root, tech):
    """Rebuild every placement and every stage's input from the stage before it, and
    summarize the outputs of every pair of layers under `root`."""
    committed = gzip.decompress((DEVICE / "input.def.gz").read_bytes()).decode()
    placement = json.loads((DEVICE / "placement.json").read_text())
    if sha256(committed.encode()).hexdigest() != placement["def_sha256"]:
        raise ValueError("The committed placement DEF is not the one recorded")
    folders = sorted(path for path in root.iterdir() if FOLDER.fullmatch(path.name))
    if not folders:
        raise ValueError(f"No pair of layers under {root}; name each folder L1-L2")
    sets, stages, state = {}, [], None
    for folder in folders:
        sets[named(folder)], found, state = measured(folder, committed, tech)
        stages += found
    lefs = folders[0] / "lefs"
    builds = {build(out) for out in stages}
    if len(builds) != 1:
        raise ValueError(
            f"The stages ran on more than one OpenROAD build: {sorted(builds)}"
        )
    return {
        "placement_def_sha256": placement["def_sha256"],
        "corridor_um": corridor(state, lefs),
        "keepout_um": keepout(state, lefs),
        "router_image": IMAGE,
        "openroad": builds.pop(),
        "driver_sha256": digest(HERE / "trial_route.py"),
        "route_script_sha256": digest(DEVICE / "trial-route.tcl"),
        "order_driver_sha256": digest(HERE / "decoder_first.py"),
        "order_script_sha256": digest(DEVICE / "decoder-first.tcl"),
        "exit_driver_sha256": digest(__file__),
        "stage_order": list(ORDER),
        "layers": sets,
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
    pair = dict(type=int, nargs=2, choices=sorted(METALS), required=True)
    where = subs.add_parser("place")
    where.add_argument("--layers", **pair)
    where.add_argument("--output", type=Path, required=True)
    for name in ("views", "lef"):
        where.add_argument(f"--{name}", type=Path)
    one = subs.add_parser("stage")
    one.add_argument("state", type=Path)
    one.add_argument("stage", choices=ORDER)
    one.add_argument("out", type=Path)
    one.add_argument("following", type=Path)
    for name in ("lefs", "tech"):
        one.add_argument(name, type=Path)
    one.add_argument("--threads", type=int, default=2)
    one.add_argument("--iterations", type=int, default=64)
    one.add_argument("--corridor", type=float, default=None)
    cut = subs.add_parser("cut")
    for name in ("state", "output", "lefs"):
        cut.add_argument(name, type=Path)
    summary = subs.add_parser("record")
    for name in ("root", "tech", "output"):
        summary.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.command == "place":
        if (args.views is None) != (args.lef is None):
            parser.error("--views and --lef go together")
        definition = gzip.decompress((DEVICE / "input.def.gz").read_bytes()).decode()
        state, facts = placed(definition, args.layers, args.views, args.lef)
        args.output.write_text(state)
        facts["exits"], facts["blockages"] = list(args.layers), blockages(state)[0]
        print(json.dumps(facts))
    elif args.command == "cut":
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
        args.output.write_text(json.dumps(record(args.root, args.tech), indent=1) + "\n")
