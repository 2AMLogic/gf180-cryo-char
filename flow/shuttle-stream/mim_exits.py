"""Open Metal1 and Metal2 under the two perimeter MIM specimens on the installed carrier.

Its parent is the repaired carrier of `mesh_islands.py`, GDS SHA-256
`d44e0430…` and DEF `0c9836cf…`, and every command refuses another. That record
keeps no antenna and no dummy metal deck, so `record` reads the parent's two as
a control and holds only the opened carrier's to its own record.

Every array net runs from its array bank, in the specimen row south of the two
large MIM specimens, to a selector bank north of them. The two specimens close
the way on all five metals: each holds dummy metal on every layer from Metal1 to
Metal5, its abstract obstructs them all, and the placement reserves 2 µm around
the dummy. On that floorplan no array stage closes
(`device-carrier/array-trial.json`), and the operator ruled on 2026-12-07 that
the two specimens give up their Metal1 and Metal2 dummy, so that the three array
stages the trial of 2026-12-05 shows can close may route.

The MIM capacitor is a Metal4 bottom plate under a FuseTop top plate reached on
Metal5; nothing of it is drawn on Metal1 or on Metal2, and the option-B deck
restricts the via below the bottom plate alone (`MIMTM.10`). `open` refuses
another parent, drops the dummy Metal1 and Metal2 inside the two specimens'
outlines, removes from the placement the keepouts their clearance cast and reads
the saved stream back against its parent, refusing any other difference.
`abstracts` opens the carrier's `mim.lef` where it lies: Metal1, the via above
it and Metal2 stop obstructing the two specimens. `stage` is the committed array
trial's own input, script and readback (`array_trial.py`) for one stage on the
opened carrier, once on the opened carrier and, with `--again`, once more on the
state the first run ended on. `record` assembles the committed record from the stage's
directory, the carrier probe, the native metal, via, antenna and dummy metal
decks and, from a work directory, the trial runs. The trials are evidence about
the stream and not routes to install: the routing stages build on this parent.

Nothing is routed here."""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
from shutil import copyfile
import subprocess
from tempfile import TemporaryDirectory
import time

import klayout.db as db

import array_trial
from assemble import digest, stream
from carrier_record import antenna_decks, checked_stage, dummy_decks
from decoder_first import outline
from fixture_routes import check_parent
from isofet_exits import changes
from layout.gds import write_gds
from place_specimens import BLOCKAGES, blockages
from prepare_carrier import section, write_section
from probe_carrier import placements
from specimen_banks import METALS, drop_dummy
from trial_route import OPENROAD, ROUTING, SCRIPT, collect, router_input

HERE = Path(__file__).resolve().parent
DEVICE = HERE / "device-carrier"
PARENT = DEVICE / "mesh-islands.json"
RECORD = DEVICE / "mim-exits-carrier.json"
SCHEMA = "gf180-cryo-char.flow/carrier-mim-exits/1"
BUILD = "build.json"
OUTPUTS = ("candidate.def", "candidate.gds")
SPECIMENS = ("mim_454", "mim_455")
# The abstract's macros, as the placement names the specimens' masters.
KELVIN = {name: name + "_kelvin" for name in SPECIMENS}
FILL = "__density_fill"
# GDS Metal1 and Metal2: one horizontal and one vertical routing layer.
LAYERS = (34, 36)
# The abstract's obstructions on them, with the via between.
OBSTRUCTED = ("Metal1", "Via1", "Metal2")
ABSTRACT = "mim.lef"
BANK = "dut_isofet_bank.lef"
# The four Kelvin capacitor abstracts the carrier's routing input staged.
COMMITTED = "885586bdedc93ed69ae53b7a75a382317edf2ce7d913fc5492858c5f505466a0"
DUMMY = 4
CLEARANCE = 2000
DECKS = [f"{kind}{n}" for kind, last in (("metal", 5), ("via", 4)) for n in range(1, last + 1)]
DUMMY_DECKS = [f"dummy_metal{n}" for n in range(1, 6)]
STAGES = array_trial.STAGES
FIXED = array_trial.FIXED
MACRO = re.compile(r"^(MACRO (\S+)\n.*?^END \2)$", re.M | re.S)
OBSTRUCTIONS = re.compile(r"^  OBS\n(.*?)^  END\n", re.M | re.S)
LAYER = re.compile(r"^    LAYER (\S+) ;\n((?:    RECT [^\n]+\n)+)", re.M)
RECT = re.compile(r"^    RECT (\S+) (\S+) (\S+) (\S+) ;$", re.M)
POINT = re.compile(r"\( (\S+) (\S+)(?: \d+)? \)")


def placed(layout, name):
    """A specimen placed once on the carrier, its one dummy-metal cell and the
    translation from that cell to the stream.

    Refuses an array or a turned placement, and a specimen whose dummy Metal1 and
    Metal2 do not lie in one cell at its origin."""
    found = [i for i in layout.top_cell().each_inst() if i.cell.name == name]
    if len(found) != 1 or found[0].is_regular_array() or found[0].trans.rot != 0 or found[0].trans.is_mirror():
        raise ValueError(f"Expected {name} placed once, unturned, on the carrier")
    (specimen,) = found
    fills = [
        i
        for i in specimen.cell.each_inst()
        if any(not i.cell.shapes(layout.layer(n, DUMMY)).is_empty() for n in LAYERS)
    ]
    if (
        len(fills) != 1
        or fills[0].is_regular_array()
        or fills[0].cplx_trans != db.ICplxTrans()
        or fills[0].cell.name != name + FILL
        or fills[0].cell.parent_cells() != 1
        or any(not specimen.cell.shapes(layout.layer(n, DUMMY)).is_empty() for n in LAYERS)
    ):
        raise ValueError(f"Expected one dummy-metal cell at the origin of {name}")
    a, b = specimen.trans.disp, fills[0].trans.disp
    return specimen, fills[0].cell, db.Trans(a.x + b.x, a.y + b.y)


def outlines(definition, lefs):
    """The two specimens' outlines in the stream, in nanometres: the size of each
    one's abstract at its placement."""
    return {
        name: db.Box(*(v // 2 for v in outline(definition, lefs, "spec_" + name[-3:])))
        for name in SPECIMENS
    }


def cast_keepouts(layout, frames):
    """The routing blockages the two specimens' dummy casts, by specimen and
    metal, in nanometres: 2 µm around its Metal1 and Metal2, as the placement
    reserves it around every dummy.

    `frames` are the specimens' outlines. Refuses a dummy that does not lie
    inside its outline: the router will draw wherever the outline lies open."""
    cast = {}
    for name in SPECIMENS:
        specimen, fill, to_top = placed(layout, name)
        if specimen.bbox() != frames[name]:
            raise ValueError(f"The drawing of {name} is not the outline of its abstract")
        outline = db.Region(frames[name])
        cast[name] = {}
        for n in LAYERS:
            dummy = db.Region(fill.shapes(layout.layer(n, DUMMY))).transformed(to_top)
            if dummy.is_empty() or not (dummy - outline).is_empty():
                raise ValueError(f"The dummy {METALS[n]} of {name} does not lie inside its outline")
            clearance = dummy.sized(CLEARANCE).merged()
            cast[name][METALS[n]] = [
                polygon.bbox() for polygon in clearance.decompose_trapezoids_to_region().each()
            ]
    return cast


def row(metal, box):
    """One routing blockage of a DEF, in its half-nanometre units."""
    return (
        f"- LAYER {metal}\n  RECT ( {2 * box.left} {2 * box.bottom} )"
        f" ( {2 * box.right} {2 * box.top} ) ;\n"
    )


def opened_definition(definition, cast):
    """The carrier DEF without the keepouts the two specimens' dummy cast.

    Each keepout is a row the placement appended, exactly as the clearance of
    the dummy writes it. Returns the DEF and, by metal, the rows removed."""
    block = BLOCKAGES.search(definition)
    if not block:
        raise ValueError("Missing DEF section BLOCKAGES")
    body, removed = block[2], defaultdict(int)
    for name in SPECIMENS:
        for metal, boxes in sorted(cast[name].items()):
            for box in boxes:
                kept = row(metal, box)
                if body.count(kept) != 1:
                    raise ValueError(f"Expected the {metal} keepout of {name} at {box} exactly once")
                body = body.replace(kept, "", 1)
                removed[metal] += 1
    count = int(block[1]) - sum(removed.values())
    text = definition.replace(block[0], f"BLOCKAGES {count} ;\n{body}END BLOCKAGES", 1)
    if BLOCKAGES.sub("", text) != BLOCKAGES.sub("", definition):
        raise ValueError("Opening the specimens changed the carrier beyond its blockages")
    return text, dict(removed)


def coverage(layout, top):
    """Drawn and dummy metal over the die, each as a share of its area, by metal."""
    die = top.bbox().area()
    found = {}
    for n in LAYERS:
        drawn = db.Region(top.begin_shapes_rec(layout.layer(n, 0)))
        dummy = db.Region(top.begin_shapes_rec(layout.layer(n, DUMMY)))
        found[METALS[n]] = {
            "drawn": drawn.merged().area() / die,
            "dummy": dummy.merged().area() / die,
            "metal": (drawn + dummy).merged().area() / die,
        }
    return found


def opened_abstract(text):
    """The carrier's abstract with Metal1, Via1 and Metal2 unobstructed in the two
    specimens.

    Returns the text and, by macro, the rectangle in micrometres each removed
    obstruction covered. Refuses an abstract that obstructs either specimen on
    one of the three layers more than once, or on fewer than all three."""
    removed = {}

    def open_specimen(found):
        macro, name = found[0], found[2]
        if name not in KELVIN.values():
            return macro
        block = OBSTRUCTIONS.search(macro)
        gone = {}

        def drop(layer):
            if layer[1] not in OBSTRUCTED:
                return layer[0]
            rects = RECT.findall(layer[2])
            if layer[1] in gone or len(rects) != 1:
                raise ValueError(f"Expected one {layer[1]} obstruction in {name}")
            gone[layer[1]] = [float(v) for v in rects[0]]
            return ""

        if not block:
            raise ValueError(f"The abstract of {name} has no obstruction block")
        body = LAYER.sub(drop, block[1])
        if sorted(gone) != sorted(OBSTRUCTED):
            raise ValueError(f"The abstract of {name} does not obstruct {sorted(OBSTRUCTED)}")
        removed[name] = gone
        return macro.replace(block[0], f"  OBS\n{body}  END\n", 1)

    text = MACRO.sub(open_specimen, text)
    if set(removed) != set(KELVIN.values()):
        raise ValueError("The abstract does not hold both specimens")
    return text, removed


def open_carrier(parent_def, parent_gds, lefs, out, record=PARENT):
    """Refuse another parent, open the two specimens in its DEF and stream, and
    save both under `out`.

    The carrier's abstract in `lefs` is the committed one: the opened abstract
    this stage publishes is recorded by its digest."""
    check_parent(parent_def, parent_gds, record)
    if any(
        source.resolve() == (out / name).resolve()
        for source in (parent_def, parent_gds)
        for name in OUTPUTS
    ):
        raise ValueError("Choose an output directory separate from the parent carrier")
    abstract = Path(lefs) / ABSTRACT
    if digest(abstract) != COMMITTED:
        raise ValueError("The carrier's abstract is not the committed one")
    out.mkdir(parents=True, exist_ok=True)
    definition = parent_def.read_text()
    layout = stream(parent_gds)
    top = layout.top_cell()
    before = coverage(layout, top)
    frames = outlines(definition, lefs)
    cast = cast_keepouts(layout, frames)
    text, removed = opened_definition(definition, cast)
    specimens = {}
    for name in SPECIMENS:
        specimen, fill, _ = placed(layout, name)
        dropped = drop_dummy(specimen.cell, LAYERS)
        if any(not fill.shapes(layout.layer(n, DUMMY)).is_empty() for n in LAYERS):
            raise ValueError(f"The dummy of {fill.name} does not lie inside the outline of {name}")
        box = frames[name]
        specimens[name] = {
            "abstract": KELVIN[name],
            "outline_nm": [box.left, box.bottom, box.right, box.top],
            "dummy_dropped_nm2": dropped,
            "keepouts_removed": {metal: len(boxes) for metal, boxes in cast[name].items()},
        }
    write_gds(layout, out / "candidate.gds", cell=top)
    (out / "candidate.def").write_text(text)
    saved = stream(out / "candidate.gds")
    st = saved.top_cell()
    expected = sorted((name + FILL, f"{n}/{DUMMY}") for name in SPECIMENS for n in LAYERS)
    if changes(stream(parent_gds), saved) != expected:
        raise ValueError(f"The saved stream differs from its parent beyond {expected}")
    if st.bbox() != top.bbox():
        raise ValueError("The saved stream changed the carrier's outline")
    was, now = placements(layout, top, parent_def, lefs), placements(saved, st, out / "candidate.def", lefs)
    if set(now) != set(was) or any(
        now[n].trans != was[n].trans or now[n].cell.name != was[n].cell.name for n in was
    ):
        raise ValueError("The saved stream or its DEF changed a placement")
    opened, obstructions = opened_abstract(abstract.read_text())
    return {
        "schema": SCHEMA,
        "parent_def_sha256": digest(parent_def),
        "parent_gds_sha256": digest(parent_gds),
        "def_sha256": digest(out / "candidate.def"),
        "gds_sha256": digest(out / "candidate.gds"),
        "exits": list(LAYERS),
        "committed_mim_lef_sha256": COMMITTED,
        "mim_lef_sha256": sha256(opened.encode()).hexdigest(),
        "obstructions_dropped_um": obstructions,
        "specimens": specimens,
        "keepouts_removed": removed,
        "dummy_dropped_nm2": {
            metal: sum(s["dummy_dropped_nm2"][metal] for s in specimens.values())
            for metal in sorted(removed)
        },
        "die_metal": {"parent": before, "opened": coverage(saved, st)},
        "blockages": {"before": blockages(definition)[0], "after": blockages(text)[0]},
        "fixed_nets": sum("+ FIXED " in e for e in section(definition, "NETS").values()),
        "signal_nets": len(section(definition, "NETS")),
    }


def abstracts(directory, record=None):
    """Open the carrier's `mim.lef` in `directory` in place, as `open` publishes it.

    The routing stage after this one reads the carrier abstracts from that
    folder. `record` names the record whose `mim_lef_sha256` the result must
    carry; by default the committed record."""
    expected = json.loads(Path(record or DEVICE / RECORD).read_text())
    path = Path(directory) / ABSTRACT
    if digest(path) != COMMITTED:
        raise ValueError("The carrier's abstract is not the committed one")
    text, _ = opened_abstract(path.read_text())
    lef = sha256(text.encode()).hexdigest()
    if lef != expected["mim_lef_sha256"]:
        raise ValueError("The specimens' abstract is not the one the record names")
    path.write_text(text)
    return lef


# What a finished run prints last, by mode: the committed script's own markers.
FINISHED = {array_trial.GLOBAL: "TRIAL_GLOBAL_ONLY done", array_trial.DETAILED: "TRIAL_DETAILED_ROUTED"}
# What `trial_stage` saves in run.json to bind a run to its abstract and its exit.
EVIDENCE = ("exit_status", "mim_lef_sha256", "bank_lef_sha256")


def require_finished(folder, mode):
    output = "route.guide" if mode == array_trial.GLOBAL else "routed.def"
    if FINISHED[mode] not in (folder / "route.log").read_text() or not (folder / output).is_file():
        raise ValueError(f"The run under {folder.name} did not finish its {mode} route")


def read_back(text, stage, folder, lefs, tech, abstract, bank, subset=None, new=None, *, expected_mode=None):
    """`array_trial.read_run` of a run folder of this module, which also refuses a
    run that read another abstract than `abstract`, the digest of the opened
    `mim.lef`, or than the isolated-FET bank abstract `bank`, a run whose router exited with a failure and a run without the
    evidence of having completed its mode: a global run's guide and last line, a
    detailed run's routed DEF and last line. A completed detailed run with router
    findings is a result. The evidence is checked here and is not part of the row."""
    row, nets = array_trial.read_run(text, stage, folder, lefs, tech, subset, new)
    folder = Path(folder)
    name = folder.name
    if any(key not in row for key in EVIDENCE):
        raise ValueError(f"The run under {name} does not record its abstract and its exit status")
    if row["mim_lef_sha256"] != abstract:
        raise ValueError(f"The run under {name} did not read the opened abstract")
    if row["bank_lef_sha256"] != bank:
        raise ValueError(f"The run under {name} did not read the bank abstract the record names")
    if row["exit_status"] != 0:
        raise ValueError(f"The router exited with status {row['exit_status']} in the run under {name}")
    mode = row["mode"]
    if expected_mode is not None and mode != expected_mode:
        raise ValueError(f"The run under {name} is not a {expected_mode} route")
    require_finished(folder, mode)
    for key in EVIDENCE:
        del row[key]
    return row, nets


def one_build(runs, again):
    """The OpenROAD build every first, global and second-pass run names."""
    return array_trial.one_build(
        {**runs, **{f"{stage}-again": {array_trial.DETAILED: row} for stage, row in again.items()}}
    )


def after_state(text, stage, folder, lefs, tech, abstract, bank):
    """The DEF a detailed run of `stage` ended on: the nets it closed are fixed in
    the DEF it started from. Refuses a run that is not the committed driver's own
    on that DEF."""
    subset, new = router_input(text, stage, lefs, tech)
    read_back(text, stage, folder, lefs, tech, abstract, bank, subset, new, expected_mode=array_trial.DETAILED)
    return write_section(text, "NETS", collect(text, stage, folder, new)[1])


def inside(entry, box):
    """The wire one route draws inside `box`, in DEF units, in micrometres by metal."""
    wire = defaultdict(float)
    route = ROUTING.split(entry, maxsplit=1)
    for path in (route[2] if len(route) == 3 else "").split("NEW "):
        lines = path.strip().splitlines()
        points = []
        for x, y in POINT.findall(path):
            last = points[-1] if points else (0, 0)
            points.append((last[0] if x == "*" else int(x), last[1] if y == "*" else int(y)))
        for (a, b), (c, d) in zip(points, points[1:]):
            if a == c and b != d and box[0] <= a <= box[2]:
                low, high = max(min(b, d), box[1]), min(max(b, d), box[3])
            elif b == d and a != c and box[1] <= b <= box[3]:
                low, high = max(min(a, c), box[0]), min(max(a, c), box[2])
            else:
                continue
            if high > low:
                wire[lines[0].split()[0]] += (high - low) / 2000
    return dict(wire)


def crossings(folder, names, boxes):
    """How the nets a detailed run closed cross the specimens: for each, the nets
    with wire inside it and the wire they draw there, in micrometres by metal."""
    block = re.search(r"^NETS \d+ ;\n.*?^END NETS\n", (folder / "routed.def").read_text(), re.M | re.S)[0]
    routed = section(block, "NETS")
    found = {}
    for name, box in boxes.items():
        nets, wire = defaultdict(set), defaultdict(float)
        for net in names:
            for layer, length in inside(routed[net], box).items():
                nets[layer].add(net)
                wire[layer] += length
        found[name] = {
            "nets": {layer: len(mine) for layer, mine in sorted(nets.items())},
            "wire_um": {layer: round(wire[layer], 3) for layer in sorted(wire)},
        }
    return found


def trial_stage(state, stage, out, lefs, tech, opened, threads=array_trial.THREADS,
                iterations=array_trial.ITERATIONS, global_only=False, again=None):
    """The committed array trial's own run of one stage on the opened carrier.

    Prepares its input from `state` with the committed driver, runs the
    committed trial script on it in the image the routing stages pin and reads
    the run back with the committed reader. `opened` is the build record of the
    stage that opened the carrier.

    With `again`, a detailed run folder of this stage on the opened carrier, the
    nets that run closed are fixed and the rest are routed once more on the state
    it ended on; that state is saved beside the run as `<stage>-after.def`."""
    if again is not None and global_only:
        raise ValueError("The second pass requires a detailed route; omit --global-only")

    expected = check_parent(state, record=opened)
    lefs = Path(lefs)
    with TemporaryDirectory(prefix="mim-exits-") as directory:
        snapshot = Path(directory).resolve() / "lefs"
        snapshot.mkdir()
        for path in lefs.glob("*.lef"):
            copyfile(path, snapshot / path.name)
        abstract = digest(snapshot / ABSTRACT)
        if abstract != expected["mim_lef_sha256"]:
            raise ValueError("The abstract in the LEF directory is not the opened one this carrier names")

        bank = digest(snapshot / BANK)
        text = state.read_text()
        if again is not None:
            text = after_state(text, stage, Path(again), snapshot, tech, abstract, bank)
        subset, new = router_input(text, stage, snapshot, tech)
        if not new:
            raise ValueError(f"No {stage} net is open")
        out.mkdir(parents=True, exist_ok=True)
        if any(out.iterdir()):
            raise ValueError("Use a fresh stage directory for each route")
        if again is not None:
            Path(again).with_name(f"{stage}-after.def").write_text(text)
        (out / "input.def").write_text(subset)

        environment = {
            "CARRIER_INPUT": f"{out.resolve()}/input.def",
            "CARRIER_LEFS": str(snapshot),
            "CARRIER_OUTPUT": str(out.resolve()),
            "TRIAL_THREADS": str(threads),
            "TRIAL_ITERS": str(iterations),
        }
        if global_only:
            environment["TRIAL_GLOBAL_ONLY"] = "1"
        command = [
            "docker",
            "run",
            "--rm",
            "-i",
            "--platform",
            "linux/amd64",
            "-v", f"{out.resolve()}:{out.resolve()}",
            "-v", f"{snapshot}:{snapshot}:ro",
            "-v", f"{SCRIPT.parent.resolve()}:{SCRIPT.parent.resolve()}",
            *(part for name, value in environment.items() for part in ("-e", f"{name}={value}")),
            array_trial.IMAGE,
            OPENROAD,
            "-no_init",
            "-exit",
            str(SCRIPT.resolve()),
        ]
        start = time.time()
        with (out / "route.log").open("w") as log:
            status = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False).returncode
        runtime = round(time.time() - start)
        if status:
            raise ValueError(f"The router exited with status {status}; see {out / 'route.log'}")
        if digest(snapshot / ABSTRACT) != abstract or digest(lefs / ABSTRACT) != abstract:
            raise ValueError("The abstract changed while the router ran")
        if digest(snapshot / BANK) != bank:
            raise ValueError("The bank abstract changed while the router ran")
        mode = array_trial.GLOBAL if global_only else array_trial.DETAILED
        require_finished(out, mode)

        # The array reader needs the settings file. Publish the evidence that
        # makes it a recordable MIM run only after that reader validates it.
        settings = {
            "runtime_s": runtime,
            "threads": threads,
            "iteration_limit": iterations,
            "global_only": global_only,
            "nets": len(new),
        }
        metadata = out / "run.json"
        metadata.write_text(json.dumps(settings))
        result = array_trial.read_run(text, stage, out, snapshot, tech, subset, new)
        validated = metadata.with_suffix(".tmp")
        validated.write_text(json.dumps({**settings, "exit_status": status, "mim_lef_sha256": abstract,
                                    "bank_lef_sha256": bank}))
        validated.replace(metadata)
        return result


def record(out, interfaces, decks, antenna, parent_gds, parent_antenna, dummy, parent_dummy,
            lefs, tech, work, klayout, pdk, stages=STAGES):
    """Assemble the committed record from the stage's directory and the checks on
    its stream.

    `parent_antenna` and `parent_dummy` are the antenna and dummy metal decks on
    the parent stream. `work` holds the trial runs: a folder named for a stage
    is its detailed route and one named `<stage>-global` its global route, read
    back against the input the committed driver prepares from the opened carrier
    with the abstracts in `lefs`. A folder named `<stage>-again` is a second run
    of the nets the detailed route left open, read back against the state that
    route ended on, `<stage>-after.def`, which must be the one rebuilt here."""
    built, gds, probe, metal = checked_stage(out, interfaces, decks, FIXED)
    ant, before = antenna_decks(antenna, parent_antenna, gds, parent_gds, built)
    now_dummy, before_dummy = dummy_decks(dummy, parent_dummy, gds, parent_gds, built, "repaired")
    lefs = Path(lefs)
    abstract, bank = digest(lefs / ABSTRACT), digest(lefs / BANK)
    if abstract != built["mim_lef_sha256"]:
        raise ValueError("The trials did not read the specimens' abstract this record names")
    text = (out / "candidate.def").read_text()
    if sum("+ FIXED " in entry for entry in section(text, "NETS").values()) != FIXED:
        raise ValueError(f"Expected the {FIXED} fixed nets of the repaired carrier")
    runs, again, after = {}, {}, {}
    for stage in stages:
        found = []
        for mode, name in ((array_trial.DETAILED, stage), (array_trial.GLOBAL, f"{stage}-global")):
            folder = work / name
            if not folder.is_dir():
                continue
            one, _ = read_back(text, stage, folder, lefs, tech, abstract, bank, expected_mode=mode)
            if mode == array_trial.DETAILED:
                after[stage] = (folder, after_state(text, stage, folder, lefs, tech, abstract, bank))
            found.append(one)
        runs[stage] = array_trial.collected(found)
    for stage in stages:
        folder, state = work / f"{stage}-again", work / f"{stage}-after.def"
        if not folder.is_dir():
            continue
        if stage not in after:
            raise ValueError(f"The second run of {stage} has no detailed route to follow")
        if not state.is_file() or state.read_text() != after[stage][1]:
            raise ValueError(f"{state.name} is not the state the detailed route of {stage} ended on")
        row, _ = read_back(
            after[stage][1], stage, folder, lefs, tech, abstract, bank, expected_mode=array_trial.DETAILED,
        )
        again[stage] = (folder, {"state_def_sha256": digest(state), **row})
    plan = array_trial.floorplan(text, lefs)
    boxes = {name: [2000 * v for v in plan["mim"]["spec_" + name[-3:]]] for name in SPECIMENS}
    for stage, (folder, _) in after.items():
        runs[stage][array_trial.DETAILED]["under_specimens"] = crossings(folder, runs[stage][array_trial.DETAILED]["routed"], boxes)
    for stage, (folder, row) in again.items():
        row["under_specimens"] = crossings(folder, row["routed"], boxes)
    return {
        "schema": SCHEMA,
        **built,
        "native_drc": {
            "version": klayout,
            "pdk": pdk,
            "variant": "D",
            "mode": "deep",
            "decks": [*DECKS, "antenna", *DUMMY_DECKS],
            "metal_and_via": metal,
            "antenna": {"parent": before, "opened": ant},
            "dummy_metal": {"parent": before_dummy, "opened": now_dummy},
        },
        "physical_interfaces": probe,
        "array_trial": {
            "router_image": array_trial.IMAGE,
            "openroad": one_build(runs, {stage: row for stage, (_, row) in again.items()}),
            "driver_sha256": digest(HERE / "trial_route.py"),
            "route_script_sha256": digest(SCRIPT),
            "trial_driver_sha256": digest(HERE / "array_trial.py"),
            "exit_driver_sha256": digest(__file__),
            "lef_sha256": {name: digest(lefs / name) for name in (ABSTRACT, BANK)},
            "floorplan_um": plan,
            "regions_um": array_trial.regions(plan),
            "stage_order": list(runs),
            "stages": runs,
            "second_passes": {stage: again[stage][1] for stage in runs if stage in again},
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    make = subs.add_parser("open")
    for name in ("parent_def", "parent_gds", "lefs", "out"):
        make.add_argument(name, type=Path)
    write = subs.add_parser("abstracts")
    write.add_argument("directory", type=Path)
    write.add_argument("--record", type=Path, default=None)
    one = subs.add_parser("stage")
    one.add_argument("state", type=Path)
    one.add_argument("stage", choices=STAGES)
    for name in ("out", "lefs", "tech"):
        one.add_argument(name, type=Path)
    one.add_argument("--opened", type=Path, required=True)
    one.add_argument("--threads", type=int, default=array_trial.THREADS)
    one.add_argument("--iterations", type=int, default=array_trial.ITERATIONS)
    one.add_argument("--global-only", action="store_true")
    one.add_argument("--again", type=Path, default=None)
    summary = subs.add_parser("record")
    for name in ("out", "interfaces", "decks", "antenna", "parent_gds", "parent_antenna", "dummy",
                 "parent_dummy", "lefs", "tech", "work", "output"):
        summary.add_argument(name, type=Path)
    summary.add_argument("stages", nargs="*", choices=STAGES)
    for name in ("--klayout", "--pdk"):
        summary.add_argument(name, required=True)
    args = vars(parser.parse_args())
    command = args.pop("command")
    if command == "open":
        result = open_carrier(**args)
        (args["out"] / BUILD).write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))
    elif command == "abstracts":
        print(abstracts(**args))
    elif command == "stage":
        row, _ = trial_stage(**args)
        print(array_trial.brief(row))
    else:
        output = args.pop("output")
        output.write_text(json.dumps(record(**args), indent=2) + "\n")
