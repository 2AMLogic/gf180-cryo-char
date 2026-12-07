"""Route one array stage on the opened carrier together with the decoder's member enables.

Its parent is the opened carrier of `mim_exits.py`, GDS SHA-256 `bea4d28c…` and
DEF `ff404ecc…`, and every command refuses another. On that carrier the three array
stages the operator's ruling of 2026-12-07 names were measured alone
(`device-carrier/mim-exits-carrier.json`): the native NMOS array closes 105 of 120
nets, the thick-oxide NMOS array 157 of 168 and the thick-oxide PMOS array 214 of
224, and a second pass closes none of the rest. What stays open ends on the north
contact rows of selector banks where the decoder, routed before, drew its member
enables on Metal2 and Metal3. Each of the 32 (`member_enable[0..15]` and
`member_enable_b[0..15]`) connects the controller to 21–26 of the 29 selector
banks, and the decoder drew their trunks along those rows, around the contacts.

`stage` is the committed array trial's own run of one stage (`array_trial.py`) on
the opened carrier with every member enable ripped up and routed in the same run.
Its router input is the committed trial driver's (`trial_route.py`) for the stage's
open nets and the member enables without their routes: every other fixed net, a
blockage on its metal, the committed trial script and the image the routing stages
pin. With `--after`, a run folder of this driver, the run starts from the state
that run ended on: its closed nets fixed, the member enables ripped up again. So
the ruled stages chain on one another, and a second pass of a stage follows its
own run. Each run saves the DEF it started from and the digests of the LEFs in
its routing snapshot beside its router input. `record` checks those digests and
rebuilds the chain from the opened carrier.

The runs are evidence about the stream and not routes to install: a routing stage
builds on this parent."""

import argparse
from collections import Counter
from contextlib import contextmanager
import json
from pathlib import Path
import re
from shutil import copyfile
import subprocess
from tempfile import TemporaryDirectory
import time

import array_trial
from fixture_routes import check_parent
from isofet_exits import build
from mim_exits import ABSTRACT, BANK, inside, require_finished
from prepare_carrier import section, write_section
from trial_route import OPENROAD, ROUTING, SCRIPT, STAGES, collect, digest, fixed_metal, findings, protect_fixed

HERE = Path(__file__).resolve().parent
DEVICE = HERE / "device-carrier"
PARENT = DEVICE / "mim-exits-carrier.json"
RECORD = DEVICE / "array-members.json"
SCHEMA = "gf180-cryo-char.flow/carrier-array-members/1"
# The three stages the ruling names, in the order the routing stage would take them.
RULED = ("array-nnative", "array-nthick", "array-pthick")
# The decoder's member enables: every decoder net of this family.
FAMILY = "member_enable"
FIXED = array_trial.FIXED
THREADS = array_trial.THREADS
ITERATIONS = array_trial.ITERATIONS
AGAIN = "-again"
START = "start.def"
EVIDENCE = ("exit_status", "lef_sha256")
KEPT = ("routed", "left_open", "first_findings", "ends", "stage_routed", "member_routed",
        "member_wire_by_region_um")


def members(nets):
    """The decoder's member enables: every net of the family the decoder stage routes.

    Refuses a carrier that declares none, and one that declares a net of the family
    the decoder stage does not route."""
    found = tuple(sorted(name for name in nets if name.startswith(FAMILY)))
    if not found:
        raise ValueError("The carrier declares no member enable")
    if any(not STAGES["decoder"](name, nets[name]) for name in found):
        raise ValueError("The carrier declares a member enable the decoder stage does not route")
    return found


def ripped(text, family):
    """The carrier DEF with the routes of the member enables taken out.

    Each keeps its terminals and its use. Refuses a member the DEF does not declare
    and one named twice."""
    nets = section(text, "NETS")
    if len(set(family)) != len(family):
        raise ValueError("A member enable is named twice")
    for name in family:
        if name not in nets:
            raise ValueError(f"The carrier declares no net {name}")
        if "+ FIXED " in nets[name]:
            nets[name] = ROUTING.split(nets[name], maxsplit=1)[0]
    return write_section(text, "NETS", nets)


def carried(nets, stage, family):
    """The nets the run is given: every fixed net, the stage's open nets and the
    member enables, routed or not."""
    return {
        name: entry
        for name, entry in nets.items()
        if "+ FIXED " in entry or STAGES[stage](name, entry) or name in family
    }


def router_input(text, stage, family, lefs, tech):
    """The committed trial driver's router input for `stage`, with the member enables
    among the nets it opens.

    Equals `trial_route.router_input` on a carrier where no member enable is open."""
    chosen = carried(section(text, "NETS"), stage, family)
    new = [name for name, entry in chosen.items() if "+ FIXED " not in entry]
    subset = write_section(text, "NETS", chosen)
    return protect_fixed(subset, fixed_metal(subset, lefs, tech)), new


def member_wire(entry, table):
    """The micrometres of wire one route draws in each region the floorplan makes, by metal."""
    found = {}
    for name, box in table:
        wire = inside(entry, [2000 * v for v in box])
        if wire:
            found[name] = {layer: round(length, 3) for layer, length in sorted(wire.items())}
    return found


def read_result(text, stage, out, lefs, family, subset, new):
    """Read one run back as the committed driver reads it, with what it was given.

    `text` is the DEF the run started from, `out` its run, `subset` and `new` the
    input prepared from it and the nets it opens. Refuses a run that did not read
    that input. The row is the committed array trial's for the stage's own nets,
    with the member enables' result apart and their wire by region. Returns the row
    and the nets of the DEF the run ended on."""
    out = Path(out)
    if not (out / "input.def").is_file():
        raise ValueError(f"The {stage} run saved no router input")
    if (out / "input.def").read_text() != subset:
        raise ValueError(f"The {stage} router input is not the one prepared here")
    if not (out / "run.json").is_file() or not (out / "route.log").is_file():
        raise ValueError(f"The {stage} run left no run.json and route.log")
    settings = json.loads((out / "run.json").read_text())
    if settings["nets"] != len(new):
        raise ValueError(f"The {stage} run was given another set of nets")
    row, nets = collect(text, stage, out, new)
    row.update({key: value for key, value in settings.items() if key not in EVIDENCE}, openroad=build(out))
    row["mode"] = array_trial.DETAILED
    plan = array_trial.floorplan(text, lefs)
    table = array_trial.regions(plan)
    declared = section(text, "NETS")
    own = [name for name in new if name not in family]
    theirs = [name for name in new if name in family]
    routed = set(row["routed"])
    row.update(
        members=theirs,
        stage_nets=len(own),
        member_nets=len(theirs),
        stage_routed=sorted(set(own) & routed),
        stage_left_open=[name for name in row["left_open"] if name not in family],
        member_routed=sorted(set(theirs) & routed),
        member_left_open=[name for name in row["left_open"] if name in family],
    )
    if own:
        row["ends"] = array_trial.ends(declared, own, lefs, plan)
    row["global_route_congestion"] = array_trial.congestion((out / "route.log").read_text())
    if (out / "congestion.rpt").is_file():
        report = (out / "congestion.rpt").read_text()
        amounts = [int(v) for v in array_trial.HOT.findall(report)]
        if len(amounts) != report.count("violation type:"):
            raise ValueError("Unreadable congestion report")
        row["global_route_hot_spots"] = array_trial.binned(findings(report), table, amounts)
    elif any(metal["total"] for metal in row["global_route_congestion"].values()):
        raise ValueError(f"The {stage} global route reports overflow and left no congestion report")
    if row["detailed_routed"]:
        if own:
            banks = {name: bank for name, bank, _ in array_trial.contacts(declared, own, plan)}
            row["stage_left_open_by_bank"] = dict(
                sorted(Counter(banks[name] for name in row["stage_left_open"]).items())
            )
        row["detail_findings_by_region"] = array_trial.binned(
            findings((out / "detail.drc").read_text()), table
        )
        block = re.search(r"^NETS \d+ ;\n.*?^END NETS\n", (out / "routed.def").read_text(), re.M | re.S)[0]
        drawn = section(block, "NETS")
        row["member_wire_by_region_um"] = {
            name: member_wire(drawn[name], table) for name in row["member_routed"]
        }
    return row, nets


def read_run(text, stage, out, lefs, tech, lef_hashes, family):
    """Verify a completed run against its routing LEFs and re-create its router input."""
    out = Path(out)
    if not (out / "run.json").is_file():
        raise ValueError(f"The {stage} run left no run.json and route.log")
    settings = json.loads((out / "run.json").read_text())
    if any(key not in settings for key in EVIDENCE):
        raise ValueError(f"The run under {out.name} lacks routing LEF digests or exit status; rerun it")
    if settings["lef_sha256"] != lef_hashes:
        raise ValueError(f"The run under {out.name} has different routing LEF digests")
    if settings["exit_status"] != 0:
        raise ValueError(f"The router exited with status {settings['exit_status']} in the run under {out.name}")
    require_finished(out, array_trial.DETAILED)
    subset, new = router_input(text, stage, family, lefs, tech)
    return read_result(text, stage, out, lefs, family, subset, new)


def ended(text, stage, out, lefs, tech, lef_hashes, family):
    """The DEF a detailed run of `stage` ended on, and its row: the nets it closed are
    fixed in the DEF it started from. Refuses a run that is not this driver's own on that DEF."""
    row, nets = read_run(text, stage, out, lefs, tech, lef_hashes, family)
    return write_section(text, "NETS", nets), row


def lef_digests(lefs):
    """Digest every LEF available to OpenROAD and fixed-metal extraction."""
    return {path.name: digest(path) for path in sorted(lefs.glob("*.lef"))}


@contextmanager
def snapshot_lefs(lefs, expected_abstract):
    """Use the same LEF bytes for geometry and digest verification."""
    with TemporaryDirectory(prefix="array-members-") as directory:
        snapshot = Path(directory).resolve()
        for path in Path(lefs).glob("*.lef"):
            copyfile(path, snapshot / path.name)
        lef_hashes = lef_digests(snapshot)
        if lef_hashes.get(ABSTRACT) != expected_abstract:
            raise ValueError("The LEF directory does not hold the opened abstract this carrier names")
        if BANK not in lef_hashes:
            raise ValueError(f"The LEF directory is missing {BANK}")
        yield snapshot, lef_hashes


def stage_of(folder):
    """The stage a run folder was made for: its name without a second pass's suffix."""
    name = Path(folder).name
    return name.removesuffix(AGAIN) if name.endswith(AGAIN) else name


def trial_stage(state, stage, out, lefs, tech, threads=THREADS, iterations=ITERATIONS, after=None):
    """One run of `stage` on the opened carrier with every member enable routed with it.

    With `after`, a run folder of this driver, the run starts from the state that run
    ended on with the member enables ripped up again; without it, from the opened
    carrier. The DEF the run starts from is saved beside its router input."""
    expected = check_parent(state, record=PARENT)
    lefs = Path(lefs)
    with snapshot_lefs(lefs, expected["mim_lef_sha256"]) as (snapshot, lef_hashes):
        if after is None:
            start = state.read_text()
            family = members(section(start, "NETS"))
        else:
            before = Path(after)
            if not (before / START).is_file():
                raise ValueError(f"The run under {before.name} saved no {START}")
            start = (before / START).read_text()
            family = members(section(start, "NETS"))
            start, _ = ended(start, stage_of(before), before, snapshot, tech, lef_hashes, family)
        start = ripped(start, family)
        subset, new = router_input(start, stage, family, snapshot, tech)
        if not new:
            raise ValueError(f"No {stage} net and no member enable is open")
        out.mkdir(parents=True, exist_ok=True)
        if any(out.iterdir()):
            raise ValueError("Use a fresh stage directory for each route")
        (out / START).write_text(start)
        (out / "input.def").write_text(subset)
        environment = {
            "CARRIER_INPUT": f"{out.resolve()}/input.def",
            "CARRIER_LEFS": str(snapshot),
            "CARRIER_OUTPUT": str(out.resolve()),
            "TRIAL_THREADS": str(threads),
            "TRIAL_ITERS": str(iterations),
        }
        command = [
            "docker", "run", "--rm", "-i", "--platform", "linux/amd64",
            "-v", f"{out.resolve()}:{out.resolve()}",
            "-v", f"{snapshot}:{snapshot}:ro",
            "-v", f"{SCRIPT.parent.resolve()}:{SCRIPT.parent.resolve()}",
            *(part for name, value in environment.items() for part in ("-e", f"{name}={value}")),
            array_trial.IMAGE, OPENROAD, "-no_init", "-exit", str(SCRIPT.resolve()),
        ]
        begin = time.time()
        with (out / "route.log").open("w") as log:
            status = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False).returncode
        runtime = round(time.time() - begin)
        if status:
            raise ValueError(f"The router exited with status {status}; see {out / 'route.log'}")
        if lef_digests(snapshot) != lef_hashes or lef_digests(lefs) != lef_hashes:
            raise ValueError("The routing LEFs changed while the router ran")
        require_finished(out, array_trial.DETAILED)

        # The reader needs the settings file. Publish the evidence that makes it
        # a recordable run only after that reader validates it.
        settings = {"runtime_s": runtime, "threads": threads, "iteration_limit": iterations, "nets": len(new),
                    "after": Path(after).name if after is not None else None}
        metadata = out / "run.json"
        metadata.write_text(json.dumps(settings))
        result, _ = read_result(start, stage, out, snapshot, family, subset, new)
        validated = metadata.with_suffix(".tmp")
        validated.write_text(json.dumps({**settings, "exit_status": status, "lef_sha256": lef_hashes}))
        validated.replace(metadata)
        return result


def one_build(runs, again):
    """The OpenROAD build every first and second-pass run names, refusing runs made on more than one."""
    builds = {row["openroad"] for row in (*runs.values(), *again.values())}
    if len(builds) != 1:
        raise ValueError(f"The runs were made on more than one OpenROAD build: {sorted(builds)}")
    return builds.pop()


def record(parent, work, lefs, tech, stages=RULED):
    """Read the runs back from the opened carrier, check them and write the record.

    Each requested stage needs its first-pass folder. A `<stage>-again` folder holds
    an optional second pass. Each run is read against the state rebuilt
    for it: the opened carrier, or the state the run it names in its `run.json`
    ended on with the member enables ripped up again. That state must equal the
    `start.def` the run saved, and the run it follows must come before it here."""
    expected = check_parent(parent, record=PARENT)
    text = parent.read_text()
    parent_nets = section(text, "NETS")
    if sum("+ FIXED " in entry for entry in parent_nets.values()) != FIXED:
        raise ValueError(f"Expected the {FIXED} fixed nets of the opened carrier")
    family = members(parent_nets)
    work = Path(work)
    runs, again, chain, ended_states = {}, {}, [], {None: text}
    with snapshot_lefs(lefs, expected["mim_lef_sha256"]) as (snapshot, lef_hashes):
        for stage in stages:
            for suffix, kept in (("", runs), (AGAIN, again)):
                folder = work / f"{stage}{suffix}"
                if not folder.is_dir():
                    if suffix:
                        continue
                    raise ValueError(f"Missing first-pass run for {stage}")
                if not (folder / "run.json").is_file():
                    raise ValueError(f"The run under {folder.name} left no run.json and route.log")
                follows = json.loads((folder / "run.json").read_text()).get("after")
                if follows not in ended_states:
                    raise ValueError(f"The run under {folder.name} follows no run read before it")
                if suffix and follows != stage:
                    raise ValueError(f"The second pass under {folder.name} does not follow the run of its stage")
                start = ripped(ended_states[follows], family)
                if not (folder / START).is_file() or (folder / START).read_text() != start:
                    raise ValueError(f"{folder.name} did not start from the state rebuilt for it")
                state, row = ended(start, stage, folder, snapshot, tech, lef_hashes, family)
                ended_states[folder.name] = state
                kept[stage] = row
                chain.append(folder.name)
        plan = array_trial.floorplan(text, snapshot)
    regions = array_trial.regions(plan)
    return {
        "schema": SCHEMA,
        "parent_def_sha256": digest(parent),
        "parent_gds_sha256": expected["gds_sha256"],
        "blockages": int(re.search(r"^BLOCKAGES (\d+) ;$", text, re.M)[1]),
        "fixed_nets": FIXED,
        "router_image": array_trial.IMAGE,
        "openroad": one_build(runs, again),
        "driver_sha256": digest(HERE / "trial_route.py"),
        "route_script_sha256": digest(SCRIPT),
        "trial_driver_sha256": digest(HERE / "array_trial.py"),
        "exit_driver_sha256": digest(HERE / "mim_exits.py"),
        "member_driver_sha256": digest(__file__),
        "lef_sha256": lef_hashes,
        "members": list(family),
        # The member enables as the decoder routed them, for the runs to be read against.
        "member_wire_on_parent_um": {name: member_wire(parent_nets[name], regions) for name in family},
        "floorplan_um": plan,
        "regions_um": regions,
        "chain": chain,
        "stages": runs,
        "second_passes": again,
    }


def brief(row):
    """A run's row without the nets it closed, opened or was reported on."""
    return json.dumps({k: v for k, v in row.items() if k not in KEPT})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    one = subs.add_parser("stage")
    one.add_argument("state", type=Path)
    one.add_argument("stage", choices=RULED)
    for name in ("out", "lefs", "tech"):
        one.add_argument(name, type=Path)
    one.add_argument("--threads", type=int, default=THREADS)
    one.add_argument("--iterations", type=int, default=ITERATIONS)
    one.add_argument("--after", type=Path, default=None)
    summary = subs.add_parser("record")
    for name in ("parent", "work", "lefs", "tech", "output"):
        summary.add_argument(name, type=Path)
    summary.add_argument("stages", nargs="*", choices=RULED)
    args = vars(parser.parse_args())
    command = args.pop("command")
    if command == "stage":
        row = trial_stage(**args)
        print(brief(row))
    else:
        output = args.pop("output")
        args["stages"] = args["stages"] or RULED
        output.write_text(json.dumps(record(**args), indent=2) + "\n")
