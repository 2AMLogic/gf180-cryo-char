"""Open the isolated-FET bank on the installed carrier, as a rebuild with `--exits` carries it.

Every terminal of the bank is a Metal3 pad under the bank's own dummy metal,
and the committed placement seals all 64 of them. The views builder opens them
by giving up the dummy of two layers through the bank (`EXITS`), which also
removes the keepouts their clearance casts beyond its outline. Rebuilding the
placement on that view gives every stream after it new bytes and every stage
before this one a new route record and probe, for a change that touches one
macro's fill and seven blockages. This stage makes the change on the installed
carrier instead. Its parent is the committed antenna-repair stream, the routes
fixed before it are not touched, and their records stand.

Metal2 and Metal3 are the layers. On the trial recorded in
`device-carrier/isofet-exits-order.json` they are the pair on which the
isolated FETs and the decoder both close in the order the stages route them.
`open` refuses another parent, drops the bank's dummy of both layers inside its
outline as the exit view does, removes the keepouts the placement appended for
them, and reads the saved stream back against the exit view, refusing any other
difference from the parent. `record` assembles the committed record from the
stage's directory, the carrier probe, the native metal and via decks and, from
a run folder, the committed trial driver's isolated-FET stage routed on the
opened carrier with the corridor keepout. That trial is evidence about the
stream and not a route to install: the routing stage builds on this parent.

Nothing is routed here."""

import argparse
import json
from pathlib import Path
import tempfile

import klayout.db as db

from assemble import digest, stream
from check_members import match
from decoder_first import IMAGE, SCRIPT, read_stage
from fixture_routes import check_parent
from layout.gds import write_gds
from place_specimens import BLOCKAGES, blockages, exits_placement
from prepare_carrier import section
from probe_carrier import placements
from repair_carrier_antenna import native_report
from specimen_banks import EXITS, METALS, drop_dummy, pin_labels, write_views

HERE = Path(__file__).resolve().parent
DEVICE = HERE / "device-carrier"
PARENT = DEVICE / "antenna-repair.json"
BANK = next(iter(EXITS))
SOURCE = BANK.removeprefix("dut_")
# GDS Metal2 and Metal3: one horizontal and one vertical routing layer.
LAYERS = (36, 42)
SCHEMA = "gf180-cryo-char.flow/carrier-isofet-exits/1"
BUILD = "open.json"
RECORD = "isofet-exits-carrier.json"
DECKS = [f"{kind}{n}" for kind, last in (("metal", 5), ("via", 4)) for n in range(1, last + 1)]
CATEGORIES = 52
STAGE = "isolated-fets"


def build(out):
    """The OpenROAD build a stage's log names, below any line its launcher printed."""
    return next(
        line.split()[1]
        for line in (out / "route.log").read_text().splitlines()
        if line.startswith("OpenROAD ")
    )


def measured(state, out, lefs, tech):
    """The trial driver's isolated-FET stage on the opened carrier, read back as it ended.

    `state` is the opened carrier's DEF text and `out` the run folder
    `decoder_first.py stage` wrote on it. The committed driver reads the stage
    back: it prepares the router input again from the state and refuses one
    that differs from the one the router was given."""
    row, _ = read_stage(state, STAGE, out, lefs, tech)
    return {
        "router_image": IMAGE,
        "openroad": build(out),
        "driver_sha256": digest(HERE / "trial_route.py"),
        "route_script_sha256": digest(DEVICE / "trial-route.tcl"),
        "order_driver_sha256": digest(HERE / "decoder_first.py"),
        "order_script_sha256": digest(SCRIPT),
        **row,
    }


def views(here):
    """The bank's committed and exit views, built beside each other under `here`.

    Returns each view layout's path with the bank's pin record."""
    committed = write_views(here / "views.gds", here / "lef")[BANK]
    opened = write_views(here / "exits.gds", here / "exit-lef", exits=True, layers=LAYERS)[BANK]
    return (here / "views.gds", committed), (here / "exits.gds", opened)


def abstracts(directory, record=None):
    """Write the eleven specimen abstracts as the exit views publish them.

    The routing stage after this one reads the carrier abstracts with the
    bank's from this folder in place of the committed one."""
    expected = json.loads(Path(record or DEVICE / RECORD).read_text())
    with tempfile.TemporaryDirectory() as scratch:
        write_views(Path(scratch) / "exits.gds", directory, exits=True, layers=LAYERS)
    lef = digest(directory / (BANK + ".lef"))
    if lef != expected["exit_lef_sha256"]:
        raise ValueError("The bank's abstract is not the one the record names")
    return lef


def opened_definition(definition, committed, opened, origin):
    """The carrier DEF without the keepouts the placement appended for the exit layers.

    `committed` and `opened` are the bank's pin records and `origin` its
    placement origin in nanometres. Returns the DEF and, by layer, the number
    of keepouts removed. Nothing but the blockages may differ from the parent."""
    before, _ = blockages(definition)
    text, removed = exits_placement(definition, BANK, committed, opened, origin)
    after, _ = blockages(text)
    if set(removed) != {METALS[n] for n in LAYERS} or after != before - sum(removed.values()):
        raise ValueError(
            f"Expected the {BANK} keepouts of {sorted(removed)} to leave the carrier's blockages"
        )
    if BLOCKAGES.sub("", text) != BLOCKAGES.sub("", definition):
        raise ValueError("Opening the bank changed the carrier beyond its blockages")
    return text, removed


def check_opened(layout, view, data):
    """The placed bank must be the exit view: its wrap, its labels and its source mask."""
    c = layout.cell(BANK)
    instances = list(c.each_inst())
    if (
        len(instances) != 1
        or instances[0].cell.name != SOURCE
        or c.bbox() != db.Box(*data["drawn_nm"])
        or not db.Region(c.shapes(layout.layer(36, 0))).is_empty()
    ):
        raise ValueError(f"Unexpected serialized hierarchy in {BANK}")
    match(instances[0].cell, view.cell(SOURCE))
    actual = pin_labels(c)
    for pin, p in data["pins"].items():
        if actual[p["layer"], *p["center_nm"]] != {pin}:
            raise ValueError(f"{BANK}.{pin} lost its serialized contact label")


def texts(shapes):
    return sorted(
        (s.text.string, s.text.x, s.text.y, s.text.size) for s in shapes.each() if s.is_text()
    )


def order(info):
    return info.layer, info.datatype


def changes(parent, saved):
    """Where two streams differ: every cell and layer whose shapes differ.

    Both must hold the same cells, the same layer table and the same instances."""
    names = {c.name for c in parent.each_cell()}
    if names != {c.name for c in saved.each_cell()}:
        raise ValueError("The saved stream does not hold the parent's cells")
    if sorted(parent.layer_infos(), key=order) != sorted(saved.layer_infos(), key=order):
        raise ValueError("The saved stream does not hold the parent's layer table")
    found = set()
    for name in sorted(names):
        a, b = parent.cell(name), saved.cell(name)
        if [(i.cell.name, i.cplx_trans) for i in a.each_inst()] != [
            (i.cell.name, i.cplx_trans) for i in b.each_inst()
        ]:
            raise ValueError(f"The saved stream changed an instance of {name}")
        for index in parent.layer_indexes():
            one, two = a.shapes(index), b.shapes(saved.layer(parent.get_info(index)))
            if texts(one) != texts(two):
                raise ValueError(
                    f"The saved stream changed a label of {name} on {parent.get_info(index)}"
                )
            if not (db.Region(one) ^ db.Region(two)).is_empty():
                info = parent.get_info(index)
                found.add((name, f"{info.layer}/{info.datatype}"))
    return sorted(found)


def open_carrier(parent_def, parent_gds, lefs, out, record=PARENT):
    """Refuse another parent, open the bank in its DEF and stream, and save both under `out`."""
    check_parent(parent_def, parent_gds, record)
    if (parent_def.resolve() == (out / "exits.def").resolve()
            or parent_gds.resolve() == (out / "exits.gds").resolve()):
        raise ValueError("Choose an output directory separate from the parent carrier")
    out.mkdir(parents=True, exist_ok=True)
    definition = parent_def.read_text()
    with tempfile.TemporaryDirectory() as scratch:
        here = Path(scratch)
        (_, committed), (exits_path, opened) = views(here)
        origin = json.loads((DEVICE / "placement.json").read_text())["placements_nm"][BANK][:2]
        text, removed = opened_definition(definition, committed, opened, origin)
        layout, exits = stream(parent_gds), stream(exits_path)
        top = layout.top_cell()
        placed = placements(layout, top, parent_def, lefs)
        source = layout.cell(SOURCE)
        if source.parent_cells() != 1 or layout.cell(BANK).parent_cells() != 1:
            raise ValueError(f"{SOURCE} is not placed once, through {BANK}")
        fill = {i.cell.name for n in LAYERS for i in source.each_inst()
                if not i.cell.shapes(layout.layer(n, 4)).is_empty()}
        if len(fill) != 1 or layout.cell(next(iter(fill))).parent_cells() != 1:
            raise ValueError(f"The dummy of {SOURCE} does not lie in one cell of its own")
        # The committed view already cut its dummy back at crowded pins, so the
        # carrier holds less to drop than the exit view records.
        cut = committed.get("dummy_removed_at_pins_nm2", {})
        dropped = drop_dummy(source, LAYERS)
        if dropped != {m: v - cut.get(m, 0) for m, v in opened["dummy_dropped_for_exits_nm2"].items()}:
            raise ValueError(f"The carrier's {SOURCE} is not the view the exits were built from")
        write_gds(layout, out / "exits.gds", cell=top)
        lef, view_sha = digest(here / "exit-lef" / (BANK + ".lef")), digest(exits_path)
    (out / "exits.def").write_text(text)
    saved = stream(out / "exits.gds")
    st = saved.top_cell()
    expected = sorted((next(iter(fill)), f"{n}/4") for n in LAYERS)
    if changes(stream(parent_gds), saved) != expected:
        raise ValueError(f"The saved stream differs from its parent beyond {expected}")
    check_opened(saved, exits, opened)
    if st.bbox() != top.bbox():
        raise ValueError("The saved stream changed the carrier's outline")
    after = placements(saved, st, out / "exits.def", lefs)
    if set(after) != set(placed) or any(
        after[n].trans != placed[n].trans or after[n].cell.name != placed[n].cell.name
        for n in placed
    ):
        raise ValueError("The saved stream or its DEF changed a placement")
    return {
        "schema": SCHEMA,
        "parent_def_sha256": digest(parent_def),
        "parent_gds_sha256": digest(parent_gds),
        "def_sha256": digest(out / "exits.def"),
        "gds_sha256": digest(out / "exits.gds"),
        "exits": list(LAYERS),
        "bank_origin_nm": origin,
        "keepouts_removed": removed,
        "dummy_dropped_nm2": dropped,
        "dummy_cut_at_pins_in_parent_nm2": cut,
        "exit_view_sha256": view_sha,
        "exit_lef_sha256": lef,
        "blockages": {"before": blockages(definition)[0], "after": blockages(text)[0]},
        "fixed_nets": sum("+ FIXED " in e for e in section(definition, "NETS").values()),
        "signal_nets": len(section(definition, "NETS")),
    }


def record(out, interfaces, decks, lefs, tech, klayout, pdk, trial=None):
    """Assemble the committed record from one stage directory and the checks on its stream.

    `trial` is the run folder of the trial driver's isolated-FET stage on the
    opened carrier, if it was routed; the abstracts it read are `lefs`."""
    built = json.loads((out / BUILD).read_text())
    if (digest(out / "exits.gds") != built["gds_sha256"]
            or digest(out / "exits.def") != built["def_sha256"]):
        raise ValueError("The stage directory does not hold the streams of its build record")
    probe = json.loads(Path(interfaces).read_text())
    native = native_report(decks, out / "exits.gds")
    if probe["gds_sha256"] != built["gds_sha256"]:
        raise ValueError("The probe describes another stream")
    if native["categories"] != CATEGORIES or native["markers"]:
        raise ValueError(
            f"The native metal and via decks report {native['markers']} on the opened carrier"
        )
    opened = {}
    if trial is not None:
        if digest(lefs / (BANK + ".lef")) != built["exit_lef_sha256"]:
            raise ValueError("The trial did not read the bank's abstract this record names")
        opened["isolated_fets_trial"] = measured((out / "exits.def").read_text(), trial, lefs, tech)
        if opened["isolated_fets_trial"]["fixed_nets_before"] != built["fixed_nets"]:
            raise ValueError("The trial did not start from the opened carrier's fixed nets")
    return {
        **built,
        "native_drc": {
            "version": klayout,
            "pdk": pdk,
            "variant": "D",
            "mode": "deep",
            "decks": DECKS,
            "opened": native,
        },
        "physical_interfaces": probe,
        **opened,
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
    summary = subs.add_parser("record")
    for name in ("out", "interfaces", "decks", "lefs", "tech", "output"):
        summary.add_argument(name, type=Path)
    summary.add_argument("--trial", type=Path, default=None)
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
    else:
        output = args.pop("output")
        output.write_text(json.dumps(record(**args), indent=2) + "\n")
