"""Route the decoder on the repaired carrier with the north dummy of MIM 452 cut back, and fix it into the stream.

Its parent is the windowed carrier of `isofet_windows.py`, GDS SHA-256 `16d44738…`
and DEF `1e750bcd…`, and every command refuses another. The decoder's escapes to
the selector banks above `spec_452` pass through the 3.2 µm between that specimen
and selector bank 02. The specimen's dummy metal reaches its north outline, and
the 2 µm of clearance the placement keeps around it closes the channel. The
decoder trial of `decoder_first.py` closes only with the two north keepouts of
the specimen cut back 2 µm (`mim_452_cut`), and this stage makes that cut on the
installed carrier: in the router input, and in the stream, where `apply` takes
the same 2 µm off the specimen's dummy Metal2 and Metal3, so that the routes
keep 2 µm from the dummy that remains.

`control` is the control for the cut: the committed trial driver's decoder stage
on the parent as placed, recorded with what it left open. `route` cuts the
keepouts, prepares the committed trial driver's own input for the decoder and
runs the stage's route script (`device-carrier/decoder-route.tcl`) on it. A
pass that leaves a net open or named in a finding does not end the stage: the
nets that closed are fixed, and the rest are routed once more on the state the
pass ended on. A last pass that leaves any is refused. The archive holds every
net the router was given, each decoder net as the pass that closed it drew it.
`apply` fixes those routes into the carrier's DEF, cuts the dummy and streams
both. `record` assembles the committed record from the stage's directory, the
native metal, via, antenna and dummy metal decks and the carrier probe: it
refuses a marker on the metal, via and dummy metal decks and keeps the antenna
deck's with the nets under each rule, so a stage that is routed and not clean
on the native deck is recorded as that."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile

import klayout.db as db

import carrier_repair
import decoder_first
import fixture_routes
from assemble import STACK, digest, on_stream_grid, route_masks, stream
from decoder_first import IMAGE, mim_452_cut
from fixture_routes import check_parent
from isofet_exits import changes
from isofet_routes import deck_report
from layout.carrier import lef_files_in
from layout.selection import landing
from prepare_carrier import section, write_section
from route_receiver import blockage_block
from trial_route import OPENROAD, STAGES, collect, router_input

HERE = Path(__file__).resolve().parent
DEVICE = HERE / "device-carrier"
SCRIPT = DEVICE / "decoder-route.tcl"
WINDOWED = DEVICE / "isofet-windows.json"
SCHEMA = "gf180-cryo-char.flow/carrier-decoder-routes/1"
STAGE = "decoder"
ARCHIVE = "routes.def.gz"
ROUTE = "route.json"
BUILD = "build.json"
CONTROL = "decoder-uncut-control.json"
CONTROL_SCHEMA = "gf180-cryo-char.flow/carrier-decoder-uncut-control/1"
OUTPUTS = ("candidate.def", "candidate.gds")
THREADS = 2
PASSES = 2
ITERATIONS = 64
NETS = 90
FIXED = 582
# The two north keepouts of `spec_452` before and after the cut, in micrometres,
# as the decoder trial recorded them (`device-carrier/decoder-first-trial.json`).
CUT = {
    "Metal2": [[1785.0, 3665.8, 2075.8, 3707.8], [1785.0, 3665.8, 2075.8, 3705.8]],
    "Metal3": [[1787.8, 3664.8, 2075.8, 3707.8], [1787.8, 3664.8, 2075.8, 3705.8]],
}
SPECIMEN = "mim_452"
FILL = SPECIMEN + "__density_fill"
# GDS Metal2 and Metal3: the two layers whose dummy the cut takes 2 µm from.
LAYERS = {"Metal2": 36, "Metal3": 42}
DUMMY = 4
BACK = 2000
CLEARANCE = 2000
DECKS = [f"{kind}{n}" for kind, last in (("metal", 5), ("via", 4)) for n in range(1, last + 1)]
CATEGORIES = 52
ANTENNA = 24
DUMMY_DECKS = [f"dummy_metal{n}" for n in range(1, 6)]
DUMMY_CATEGORIES = 15


def cut_definition(definition, lefs):
    """The carrier DEF with the two north keepouts of `spec_452` cut back 2 µm.

    Refuses a cut other than the one the decoder trial recorded."""
    text, cut = mim_452_cut(definition, lefs)
    if cut != CUT:
        raise ValueError(f"The keepouts of {SPECIMEN} are not the ones the decoder trial cut: {cut}")
    return text, cut


def carried(nets):
    """The nets the stage's router is given: those it opens and every net fixed before it."""
    return {name: entry for name, entry in nets.items() if "+ FIXED " in entry or STAGES[STAGE](name, entry)}


def install(nets, routes):
    """Fix the stage's routed nets into `nets`, refusing any other change the router made."""
    return fixture_routes.install(nets, routes, expected=carried(nets))


def read_log(log):
    """What one pass's log says: the OpenROAD build, the iterations and the global route's overflow."""
    iterations = re.findall(
        r"Start (\d+)(?:st|nd|rd|th) (?:optimization|stubborn tiles|guides tiles) iteration", log
    )
    overflow = re.findall(
        r"^Total\s+\d+\s+\d+\s+[\d.]+%\s+(\d+)\s*/\s*(\d+)\s*/\s*(\d+)", log, re.M
    )
    read = {
        "openroad": next(line.split()[1] for line in log.splitlines() if line.startswith("OpenROAD ")),
        "detailed_route_iterations": int(iterations[-1]) if iterations else 0,
    }
    if overflow:
        read["global_route_overflow_h_v_total"] = [int(v) for v in overflow[-1]]
    return read


def read_pass(text, folder, subset, new, threads):
    """Read one pass's run back: its row as the committed driver reads it, with what it was given.

    `text` is the DEF the pass started from, `folder` its run and `subset` and
    `new` the input prepared from it and the nets it opens. Refuses a run that
    did not read that input, moved a component, dropped a blockage or did not
    complete."""
    if (folder / "input.def").read_bytes() != subset.encode():
        raise ValueError("The router did not read the input prepared from the carrier")
    count, _ = blockage_block(subset)
    routed, findings = (folder / "routed.def").read_bytes(), (folder / "detail.drc").read_bytes()
    expected, actual = section(subset, "COMPONENTS"), section(routed.decode(), "COMPONENTS")
    if actual.keys() != expected.keys():
        raise ValueError("Router changed the component names")
    for name, placement in expected.items():
        if actual[name].split() != placement.split():
            raise ValueError(f"Router changed the placement of {name}")
    if blockage_block(routed.decode())[0] != count:
        raise ValueError("The router dropped a blockage")
    sums = (
        f"{sha256(subset.encode()).hexdigest()}  input.def\n"
        f"{sha256(routed).hexdigest()}  routed.def\n"
        f"{sha256(findings).hexdigest()}  detail.drc\n"
    )
    checksums = folder / "run.sha256"
    if not checksums.is_file() or checksums.read_text() != sums:
        raise ValueError(
            "The snapshot, routed DEF and DRC report must match run.sha256 "
            "from a completed OpenROAD run"
        )
    row, nets = collect(text, STAGE, folder, new)
    row.update(read_log((folder / "route.log").read_text()), threads=threads)
    return row, nets


def run_pass(text, folder, lefs, tech, threads):
    """Prepare the committed trial driver's input for the open decoder nets of `text`, run one
    pass of the stage's route script on it and read the run back.

    The input is prepared before this process reads any stream: once it has,
    KLayout returns the merged metal of the fixed routes in another order, and
    the prepared blockages are the same but their bytes differ."""
    subset, new = router_input(text, STAGE, lefs, tech)
    if not new:
        raise ValueError("No decoder net is open")
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        raise ValueError("Use a fresh stage directory for each route")
    prepared = folder / "prepared.def"
    prepared.write_text(subset)
    environment = {
        "CARRIER_INPUT": str(prepared.resolve()),
        "CARRIER_LEFS": str(Path(lefs).resolve()),
        "CARRIER_OUTPUT": str(folder.resolve()),
        "CARRIER_THREADS": str(threads),
    }
    mounts = []
    for path in (folder, Path(lefs), SCRIPT.parent):
        mounts += ["-v", f"{path.resolve()}:{path.resolve()}"]
    command = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--platform",
        "linux/amd64",
        *mounts,
        *(part for name, value in environment.items() for part in ("-e", f"{name}={value}")),
        IMAGE,
        OPENROAD,
        "-no_init",
        "-exit",
        str(SCRIPT.resolve()),
    ]
    with (folder / "route.log").open("w") as log:
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False)
    prepared.unlink()
    if not (folder / "run.sha256").is_file():
        raise ValueError("The route script did not finish its run; see route.log")
    return read_pass(text, folder, subset, new, threads)


def archive(folders, rows):
    """The NETS section every pass was given, each decoder net as the pass that closed it drew it."""
    drawn, block = {}, None
    for folder, row in zip(folders, rows):
        block = re.search(
            r"^NETS \d+ ;\n.*?^END NETS\n", (folder / "routed.def").read_text(), re.M | re.S
        )[0]
        drawn.update({name: entry for name, entry in section(block, "NETS").items() if name in row["routed"]})
    return write_section(block, "NETS", {**section(block, "NETS"), **drawn})


def route(parent, lefs, tech, out, threads=THREADS):
    """Cut the keepouts in the router input, route the decoder in passes and save its routes under `out`.

    The stage directory keeps each pass's run folder, the routes archive and its
    record. The archive's routes fix the same nets the passes fixed, and that is
    read back before anything is saved."""
    check_parent(parent, record=WINDOWED)
    if (out / ROUTE).exists():
        raise ValueError("Use a fresh stage directory for each route")
    cut, _ = cut_definition(parent.read_text(), lefs)
    text, rows, folders = cut, [], []
    for number in range(1, PASSES + 1):
        folder = out / f"pass-{number}"
        row, nets = run_pass(text, folder, lefs, tech, threads)
        row["pass"] = number
        rows.append(row)
        folders.append(folder)
        text = write_section(text, "NETS", nets)
        if not row["left_open"]:
            break
        if not row["routed"]:
            raise ValueError("A pass closed no decoder net")
    last = rows[-1]
    if last["left_open"] or last["router_drc_findings"]:
        raise ValueError(
            f"The last pass left {len(last['left_open'])} decoder nets open with "
            f"{last['router_drc_findings']} router findings"
        )
    builds = {row["openroad"] for row in rows}
    if len(builds) != 1:
        raise ValueError(f"The passes ran on more than one OpenROAD build: {sorted(builds)}")
    block = archive(folders, rows)
    nets = section(cut, "NETS")
    new = install(nets, section(block, "NETS"))
    if len(new) != NETS or write_section(cut, "NETS", nets) != text:
        raise ValueError("The archive does not fix the routes the passes fixed")
    routes = out / ARCHIVE
    with open(routes, "wb") as raw, gzip.GzipFile("", "wb", 9, raw, 0) as f:
        f.write(block.encode())
    fresh = "\n".join(entry.split(" + ROUTED ", 1)[1] for name, entry in section(block, "NETS").items() if name in new)
    result = {
        "parent_def_sha256": digest(parent),
        "cut_keepouts_um": CUT,
        "router_image": IMAGE,
        "route_script_sha256": digest(SCRIPT),
        "threads": threads,
        "blockages": blockage_block(cut)[0],
        "routed_nets": len(new),
        "fixed_nets_kept": len(section(block, "NETS")) - len(new),
        "router_drc_findings": 0,
        "openroad": builds.pop(),
        "passes": [brief(row, folder) for row, folder in zip(rows, folders)],
        "routing_layers": sorted(set(re.findall(r"(Metal\d) \(", fresh))),
        "vias": sorted(set(re.findall(r"\) (Via\d\S*)", fresh))),
        "routes_sha256": digest(routes),
    }
    (out / ROUTE).write_text(json.dumps(result, indent=2) + "\n")
    return result


def brief(row, folder):
    """One pass without the nets it closed and the findings it kept, with the digests of its run."""
    kept = {k: v for k, v in row.items() if k not in ("routed", "first_findings")}
    return {
        **kept,
        "closed": len(row["routed"]),
        "routed_def_sha256": digest(folder / "routed.def"),
        "detail_drc_sha256": digest(folder / "detail.drc"),
    }


def origin(inst):
    """The translation of one plain placement, refusing an array or a turned instance."""
    if inst.is_regular_array() or inst.size() != 1 or inst.trans.rot != 0 or inst.trans.is_mirror():
        raise ValueError(f"Unexpected placement of {inst.cell.name}")
    return inst.trans.disp


def dummy_shapes(layout):
    """The specimen's dummy Metal2 and Metal3 under the carrier, its north outline in the stream
    and the translation from the fill cell to the stream.

    Refuses a specimen or a fill cell that is not placed once, and a layer whose
    dummy does not reach the specimen's north outline."""
    placed = [i for i in layout.top_cell().each_inst() if i.cell.name == SPECIMEN]
    if len(placed) != 1 or len(list(placed[0].cell.each_parent_inst())) != 1:
        raise ValueError(f"{SPECIMEN} and {FILL} are not each placed once")
    (specimen,) = placed
    fills = [i for i in specimen.cell.each_inst() if i.cell.name == FILL]
    if len(fills) != 1 or len(list(fills[0].cell.each_parent_inst())) != 1:
        raise ValueError(f"{SPECIMEN} and {FILL} are not each placed once")
    (fill,) = fills
    if len(list(fill.cell.each_parent_inst())) != 1:
        raise ValueError(f"{SPECIMEN} and {FILL} are not each placed once")
    shapes = {name: fill.cell.shapes(layout.layer(n, DUMMY)) for name, n in LAYERS.items()}
    to_fill = db.Trans(origin(specimen) + origin(fill))
    outline = specimen.cell.bbox().top + origin(specimen).y
    if any(db.Region(shape).bbox().top + to_fill.disp.y != outline for shape in shapes.values()):
        raise ValueError(f"The dummy of {FILL} does not reach the north outline of {SPECIMEN}")
    return shapes, outline, to_fill


def cut_dummy(layout):
    """Cut the specimen's dummy Metal2 and Metal3 back 2 µm from its north outline.

    Returns the dummy before and after the cut, in the fill cell's coordinates,
    and the translation from that cell to the stream. A piece the band cuts below
    the floor `landing.sturdy` keeps for a dummy goes whole; every other change
    lies in the band."""
    shapes, outline, to_fill = dummy_shapes(layout)
    before = {name: db.Region(shape) for name, shape in shapes.items()}
    frame = (before["Metal2"] + before["Metal3"]).bbox()
    top = outline - to_fill.disp.y
    strip = db.Region(db.Box(frame.left, top - BACK, frame.right, top))
    after = {name: landing.sturdy(region - strip, layout.dbu) for name, region in before.items()}
    for name, region in after.items():
        if (region & strip) or region.bbox().top + BACK != top:
            raise ValueError(f"The cut of {name} is not the {BACK / 1000} µm below the north outline of {FILL}")
    for name, shape in shapes.items():
        shape.clear()
        shape.insert(after[name])
    return before, after, to_fill


def changed(layer, old, new):
    """Mask area the stage adds to and removes from one route layer. Refuses any other change.

    The routes only add metal: nothing of the parent's may move or leave."""
    gain, loss = new - old, old - new
    if not loss.is_empty():
        raise ValueError(f"The stage removed {layer} from the carrier")
    return gain.area(), 0


def stream_stage(parent_def, parent_gds, lefs, tech, routes, work):
    """Fix the routes into the carrier's DEF with the cut keepouts, cut the dummy and stream both
    into `work`.

    The added metal must lie clear of the cut carrier's blockages; what lies in the
    two keepouts the cut moved is what the cut bought the routes, and is measured."""
    cut, keepouts = cut_definition(parent_def.read_text(), lefs)
    nets = section(cut, "NETS")
    with gzip.open(routes, "rt") as f:
        new = install(nets, section(f.read(), "NETS"))
    if len(new) != NETS:
        raise ValueError(f"Expected the {NETS} decoder nets in the archive, found {len(new)}")
    if sum("+ FIXED " in entry for entry in nets.values()) != FIXED:
        raise ValueError(f"Expected the {FIXED} fixed nets of the routed carrier")
    routed = work / "candidate.def"
    routed.write_text(write_section(cut, "NETS", nets))
    # Read the parent stream before the DEF masks. Read after them, the merged
    # metal comes out in another order and the stream has another digest.
    layout = stream(parent_gds)
    before_fill, after_fill, to_fill = cut_dummy(layout)
    libs = lef_files_in(Path(lefs).resolve())
    before = route_masks(parent_def, Path(tech).resolve(), lefs=libs)
    after = route_masks(routed, Path(tech).resolve(), lefs=libs)
    # The keepouts the router was given end no higher than the clearance of the dummy that remains.
    clearance = {name: (region.bbox().top + CLEARANCE + to_fill.disp.y) / 1000 for name, region in after_fill.items()}
    for name, edge in clearance.items():
        if edge > keepouts[name][1][3]:
            raise ValueError(f"The {name} dummy keeps its clearance to {edge} µm, past the keepout at "
                             f"{keepouts[name][1][3]} µm")
    # A Region does not compare by geometry: two are the same when their difference is empty.
    rewritten = {name for name in after
                 if not (on_stream_grid(name, before[name]) ^ on_stream_grid(name, after[name])).is_empty()}
    source_metal = fixture_routes.top_metal(layout)
    gds = work / "candidate.gds"
    added, removed = carrier_repair.install(
        layout, before, after, gds, changed, lambda layer: layer in rewritten
    )
    saved = stream(gds)
    # The saved stream differs from its parent in the top's changed route masks and
    # in the specimen's dummy Metal2 and Metal3, and in nothing else among its cells.
    expected = sorted({(FILL, f"{n}/{DUMMY}") for n in LAYERS.values()}
                      | {(layout.top_cell().name, f"{STACK[layer]}/0") for layer in rewritten})
    if changes(stream(parent_gds), stream(gds)) != expected:
        raise ValueError(f"The saved stream differs from its parent beyond {expected}")
    count, overlap = fixture_routes.blocked_overlap(source_metal, fixture_routes.top_metal(saved), cut)
    if any(overlap.values()):
        raise ValueError(f"New routes enter a routing blockage: {overlap}")
    _, bought = fixture_routes.blocked_overlap(source_metal, fixture_routes.top_metal(saved), parent_def.read_text())
    return {
        "parent_def_sha256": digest(parent_def), "parent_gds_sha256": digest(parent_gds),
        "def_sha256": digest(routed), "gds_sha256": digest(gds),
        "routes_sha256": digest(routes),
        "cut_keepouts_um": keepouts,
        "dummy_removed_nm2": {f"{LAYERS[name]}/{DUMMY}": int((before_fill[name] - after_fill[name]).area())
                              for name in LAYERS},
        "dummy_clearance_edge_um": clearance,
        "new_fixed_nets": len(new),
        "total_fixed_nets": sum("+ FIXED " in entry for entry in nets.values()),
        "total_signal_nets": len(nets),
        "added_mask_area_nm2": added, "removed_mask_area_nm2": removed,
        "blockages": count,
        "added_metal_inside_blockages": overlap,
        "added_metal_in_the_cut_keepouts_um2": {layer: area / 4_000_000 for layer, area in bought.items()},
    }


def apply(source_def, source_gds, lefs, tech, routes, recorded, output_def, output_gds):
    """Fix the stage's routed nets into the windowed carrier, cut the specimen's dummy and stream both.

    `routes` is the stage's archive and `recorded` the path of its record; the
    build record is written beside `output_def`."""
    windowed = check_parent(source_def, source_gds, record=WINDOWED)
    recorded = json.loads(Path(recorded).read_text())
    if recorded["parent_def_sha256"] != windowed["def_sha256"] or recorded["routes_sha256"] != digest(routes):
        raise ValueError("The routes are not the ones the stage recorded on this parent")
    if digest(SCRIPT) != recorded["route_script_sha256"]:
        raise ValueError("The route script changed since the stage ran")
    out = output_def.parent
    if source_def.resolve() == output_def.resolve() or source_gds.resolve() == output_gds.resolve():
        raise ValueError("Choose an output directory separate from the parent carrier")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as directory:
        work = Path(directory)
        built = stream_stage(source_def, source_gds, lefs, tech, routes, work)
        for name in OUTPUTS:
            (work / name).replace(out / name)
    return built


def control(parent, lefs, tech, out, output, threads=THREADS):
    """Route the decoder on the parent as placed and record what that leaves open: the control for the cut.

    The run is the committed trial driver's own (`decoder_first.run_stage`), on the
    carrier without the cut and with the same image, threads and iteration limit
    as the trial. `out` is the run folder and `output` the record."""
    check_parent(parent, record=WINDOWED)
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError("Use a fresh directory for each control")
    with tempfile.TemporaryDirectory() as scratch:
        decoder_first.run_stage(parent, STAGE, out, Path(scratch) / "after.def", lefs, tech, threads, ITERATIONS)
        row, _ = decoder_first.read_stage(parent.read_text(), STAGE, out, lefs, tech)
    found = {
        "schema": CONTROL_SCHEMA,
        "parent_def_sha256": digest(parent),
        "parent_gds_sha256": json.loads(WINDOWED.read_text())["gds_sha256"],
        "router_image": IMAGE,
        "driver_sha256": digest(HERE / "trial_route.py"),
        "route_script_sha256": digest(DEVICE / "trial-route.tcl"),
        "order_driver_sha256": digest(HERE / "decoder_first.py"),
        "order_script_sha256": digest(decoder_first.SCRIPT),
        **row,
        "detail_drc_sha256": digest(out / "detail.drc"),
        "routed_def_sha256": digest(out / "routed.def"),
        "through_spec_452": sorted(set(re.findall(
            r"net:(\S+) inst:spec_452", (out / "detail.drc").read_text()))),
    }
    output.write_text(json.dumps(found, indent=2) + "\n")
    return found


def dummy_report(decks, gds):
    """One dummy metal deck's categories and markers."""
    found = deck_report(decks, gds, "DM")
    return {key: found[key] for key in ("gds_sha256", "categories", "markers")}


def record(out, interfaces, decks, antenna, attributed, parent_gds, parent_antenna, dummy, parent_dummy,
           klayout, pdk):
    """Assemble the committed record from the stage's directory and the checks on its stream.

    `parent_antenna` and `parent_dummy` are the antenna and dummy metal decks on
    the parent stream, and `attributed` the reader's reading of the antenna deck
    on the routed stream."""
    built = json.loads((out / BUILD).read_text())
    run = json.loads((out / ROUTE).read_text())
    gds, definition = out / "candidate.gds", out / "candidate.def"
    if digest(gds) != built["gds_sha256"] or digest(definition) != built["def_sha256"]:
        raise ValueError("The stage directory does not hold the streams of its build record")
    if digest(out / ARCHIVE) != run["routes_sha256"] or built["routes_sha256"] != run["routes_sha256"]:
        raise ValueError("The stage directory does not hold the routes of its record")
    if digest(SCRIPT) != run["route_script_sha256"]:
        raise ValueError("The route script changed since the stage ran")
    for row in run["passes"]:
        folder = out / f"pass-{row['pass']}"
        if (digest(folder / "routed.def"), digest(folder / "detail.drc")) != (
            row["routed_def_sha256"], row["detail_drc_sha256"]
        ):
            raise ValueError(f"The run of pass {row['pass']} is not the one its row read")
    if run["passes"][-1]["left_open"] or run["passes"][-1]["router_drc_findings"]:
        raise ValueError("The last pass left a decoder net open or named in a finding")
    probe = json.loads(Path(interfaces).read_text())
    if probe["gds_sha256"] != built["gds_sha256"]:
        raise ValueError("The probe describes another stream")
    if probe["signal_nets_physically_connected"] != built["total_fixed_nets"]:
        raise ValueError(
            f"The probe connects {probe['signal_nets_physically_connected']} of the "
            f"{built['total_fixed_nets']} fixed nets"
        )
    metal = deck_report(decks, gds)
    if metal["categories"] != CATEGORIES or metal["markers"]:
        raise ValueError(f"The native metal and via decks report {metal['markers']} on the routed carrier")
    ant, before = deck_report(antenna, gds, "ANT."), deck_report(parent_antenna, parent_gds, "ANT.")
    if ant["categories"] != ANTENNA or before["categories"] != ANTENNA:
        raise ValueError(f"Expected the {ANTENNA}-rule antenna deck on both streams")
    if before["gds_sha256"] != built["parent_gds_sha256"]:
        raise ValueError("The parent's antenna report was not read on the windowed carrier")
    kept = json.loads(WINDOWED.read_text())["native_drc"]["antenna"]["repaired"]
    if before["markers"] != kept["markers"]:
        raise ValueError("The parent's antenna deck no longer reports what the windowed carrier's record keeps")
    before["nets"] = kept["nets"]
    read = json.loads(Path(attributed).read_text())
    if read["markers"] != ant["markers"] or read["gds_sha256"] != built["gds_sha256"]:
        raise ValueError("The antenna reader describes another stream or report")
    # The deck's markers are kept with the nets under each rule: a stage that is routed
    # and not clean on the antenna deck is recorded as that.
    ant["nets"] = {
        rule: sorted({net for m in read["locations"] if m["rule"] == rule for net in m["nets"]})
        for rule in ant["markers"]
    }
    dummy_now, dummy_before = dummy_report(dummy, gds), dummy_report(parent_dummy, parent_gds)
    if dummy_now["categories"] != DUMMY_CATEGORIES or dummy_before["categories"] != DUMMY_CATEGORIES:
        raise ValueError(f"Expected the {DUMMY_CATEGORIES}-rule dummy metal deck on both streams")
    if dummy_before["gds_sha256"] != built["parent_gds_sha256"]:
        raise ValueError("The parent's dummy metal report was not read on the windowed carrier")
    if dummy_now["markers"]:
        raise ValueError(f"The native dummy metal deck reports {dummy_now['markers']} on the routed carrier")
    return {
        "schema": SCHEMA,
        **built,
        "route": {**run, "driver_sha256": digest(__file__)},
        "native_drc": {
            "version": klayout,
            "pdk": pdk,
            "variant": "D",
            "mode": "deep",
            "decks": [*DECKS, "antenna", *DUMMY_DECKS],
            "metal_and_via": metal,
            "antenna": {"parent": before, "routed": ant},
            "dummy_metal": {"parent": dummy_before, "routed": dummy_now},
        },
        "physical_interfaces": probe,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    run = subs.add_parser("route")
    for name in ("parent", "lefs", "tech", "out"):
        run.add_argument(name, type=Path)
    run.add_argument("--threads", type=int, default=THREADS)
    fix = subs.add_parser("apply")
    for name in ("source_def", "source_gds", "lefs", "tech", "routes", "recorded", "output_def", "output_gds"):
        fix.add_argument(name, type=Path)
    uncut = subs.add_parser("control")
    for name in ("parent", "lefs", "tech", "out", "output"):
        uncut.add_argument(name, type=Path)
    uncut.add_argument("--threads", type=int, default=THREADS)
    summary = subs.add_parser("record")
    for name in ("out", "interfaces", "decks", "antenna", "attributed", "parent_gds", "parent_antenna",
                 "dummy", "parent_dummy", "output"):
        summary.add_argument(name, type=Path)
    for name in ("--klayout", "--pdk"):
        summary.add_argument(name, required=True)
    args = vars(parser.parse_args())
    command = args.pop("command")
    if command == "route":
        print(json.dumps(route(**args), indent=2))
    elif command == "control":
        found = control(**args)
        print(json.dumps({k: found[k] for k in ("left_open", "router_drc_findings", "through_spec_452")}, indent=2))
    elif command == "apply":
        result = apply(**args)
        (args["output_def"].with_name(BUILD)).write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))
    else:
        output = args.pop("output")
        output.write_text(json.dumps(record(**args), indent=2) + "\n")
