"""Route the 64 isolated-FET nets on the opened carrier and fix them into its stream.

Its parent is the opened carrier of `isofet_exits.py`, GDS SHA-256 `813b2c12…`
and DEF `f02ac327…`, and every command refuses another. The router input is the
committed trial driver's own for this stage, the 64 open nets with the 428 fixed
before them and a blockage on the exact metal of each, so the stage routes from
the bytes the trial closed on (`isofet-exits-carrier.json`). The corridor between
the two large MIM specimens is closed to the stage's global routes by its own
route script (`device-carrier/isofet-route.tcl`), where the trial closed it
through `decoder-first.tcl`. The script takes the committed stages' flow: a
fresh output directory, the input snapshot, and an error on an open or
DRC-failing route. It reads `CARRIER_INPUT`, `CARRIER_LEFS` and
`CARRIER_OUTPUT` as they do, the router's `CARRIER_THREADS`, and the keepout as
`CARRIER_KEEPOUT` ("x1 y1 x2 y2" in micrometres) with the share of its routing
capacity global routing gives up, `CARRIER_KEEPOUT_ADJUSTMENT`.

`route` prepares the input from the opened carrier, runs that script and reads
the run back: it refuses a net left open or named in a router finding, a fixed
route the router moved, a blockage it dropped and an output other than the one
`run.sha256` names, and saves the routed NETS section with a record of what the
router was given. `apply` fixes those routes into the carrier's DEF and streams
them. `record` assembles the committed record from the stage's directory, the
native metal, via and antenna decks and the carrier probe: it refuses a marker
on the metal and via decks and keeps the antenna deck's with the nets under
each rule, so a stage that is routed and not clean on the native deck is
recorded as that."""

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from types import SimpleNamespace

import fixture_routes
from assemble import digest
from decoder_first import CLOSED, IMAGE, corridor, keepout, through_corridor
from fixture_routes import check_parent
from isofet_exits import BANK, CATEGORIES, DECKS, RECORD
from prepare_carrier import section
from repair_carrier_antenna import native_report
from route_receiver import blockage_block
from trial_route import OPENROAD, STAGES, router_input

HERE = Path(__file__).resolve().parent
DEVICE = HERE / "device-carrier"
SCRIPT = DEVICE / "isofet-route.tcl"
OPENED = DEVICE / RECORD
SCHEMA = "gf180-cryo-char.flow/carrier-isofet-routes/1"
STAGE = "isolated-fets"
ARCHIVE = "routes.def.gz"
ROUTE = "route.json"
BUILD = "build.json"
NATIVE = [*DECKS, "antenna"]
ANTENNA = 24
THREADS = 2


def kept(box):
    """The keepout as the route script reads it."""
    return " ".join(str(v) for v in box)


def carried(nets):
    """The nets the stage's router is given: those it opens and every net fixed before it."""
    return {name: entry for name, entry in nets.items() if "+ FIXED " in entry or STAGES[STAGE](name, entry)}


def install(nets, routes):
    """Fix the stage's routed nets into `nets`, refusing any other change the router made."""
    return fixture_routes.install(nets, routes, expected=carried(nets))


def check_opened(definition, lefs, record=OPENED):
    """Refuse a parent other than the opened carrier and an abstract other than the one it published."""
    opened = check_parent(definition, record=record)
    abstract = Path(lefs) / (BANK + ".lef")
    if not abstract.is_file() or digest(abstract) != opened["exit_lef_sha256"]:
        raise ValueError("The router did not read the bank's abstract the exits record names")
    return opened


def input_for(text, lefs, tech, opened):
    """The trial driver's router input for the stage and the nets it opens.

    Refuses an input other than the one the recorded trial closed on."""
    subset, new = router_input(text, STAGE, lefs, tech)
    trial = opened["isolated_fets_trial"]
    if sorted(new) != trial["routed"]:
        raise ValueError(
            f"Expected the {len(trial['routed'])} open isolated-FET nets of the record, found {len(new)}"
        )
    if sha256(subset.encode()).hexdigest() != trial["router_input_sha256"]:
        raise ValueError("The router input is not the one the recorded trial closed on")
    return subset, new


def read_log(log, box):
    """What the route script's log says it was given and found.

    Refuses a run whose global routes were not kept out of the corridor `box`, in
    micrometres, and one that left the design open."""
    applied = re.search(r"^STAGE_KEEPOUT( [\d.]+){4} -adjustment ([\d.]+)$", log, re.M)
    if not applied or [float(v) for v in applied[0].split()[1:5]] != box or float(applied[2]) != CLOSED:
        raise ValueError(f"The router was not given the corridor keepout {box} closed at {CLOSED}")
    if not re.search(r"^STAGE_DETAILED_ROUTED 1$", log, re.M):
        raise ValueError("The router left the design open")
    iterations = re.findall(
        r"Start (\d+)(?:st|nd|rd|th) (?:optimization|stubborn tiles|guides tiles) iteration", log
    )
    overflow = re.findall(r"^Total\s+\d+\s+\d+\s+[\d.]+%\s+(\d+)\s*/\s*(\d+)\s*/\s*(\d+)", log, re.M)
    read = {
        "openroad": next(line.split()[1] for line in log.splitlines() if line.startswith("OpenROAD ")),
        "detailed_route_iterations": int(iterations[-1]) if iterations else 0,
    }
    if overflow:
        read["global_route_overflow_h_v_total"] = [int(v) for v in overflow[-1]]
    return read


def save_routes(parent, subset, out, routes, box, corridor_um, threads):
    """Save one run's routed nets and record what the router was given and reported.

    `parent` is the opened carrier's DEF, `subset` the router input prepared from
    it and `out` the route script's run folder."""
    if (out / "input.def").read_bytes() != subset.encode():
        raise ValueError("The router did not read the input prepared from the opened carrier")
    count, _ = blockage_block(subset)
    routed = (out / "routed.def").read_bytes()
    text = routed.decode()
    expected, actual = section(subset, "COMPONENTS"), section(text, "COMPONENTS")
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
    nets = section(subset, "NETS")
    new = install(nets, section(block, "NETS"))
    checksums = out / "run.sha256"
    input_hash = sha256(subset.encode()).hexdigest()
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
        "router_image": IMAGE,
        "route_script_sha256": digest(SCRIPT),
        "threads": threads,
        "blockages": count,
        "routed_nets": len(new),
        "fixed_nets_kept": len(section(block, "NETS")) - len(new),
        "router_drc_findings": 0,
        **read_log((out / "route.log").read_text(), box),
        "keepout_um": list(box),
        "corridor_adjustment": CLOSED,
        "through_corridor": through_corridor(nets, {"routed": new}, corridor_um),
        "routing_layers": sorted(set(re.findall(r"(Metal\d) \(", fresh))),
        "vias": sorted(set(re.findall(r"\) (Via\d\S*)", fresh))),
        "routes_sha256": digest(routes),
    }


def route(parent, lefs, tech, out, threads=THREADS):
    """Prepare the router input from the opened carrier, run the stage's route script and read the run back.

    The routes archive and its record are written under `out`, the stage's
    directory. The input is prepared before this process reads any stream: once
    a process has read the opened carrier's GDS, KLayout returns the merged
    metal of the fixed routes in another order, and the prepared blockages are
    the same but their bytes differ."""
    opened = check_opened(parent, lefs)
    text = parent.read_text()
    subset, _ = input_for(text, lefs, tech, opened)
    box = keepout(text, lefs)
    if box != opened["isolated_fets_trial"]["keepout_um"]:
        raise ValueError("The corridor keepout is not the one the recorded trial closed")
    out.mkdir(parents=True, exist_ok=True)
    run = out / "router"
    if run.exists() and any(run.iterdir()):
        raise ValueError("Use a fresh stage directory for each route")
    run.mkdir(exist_ok=True)
    prepared = run / "prepared.def"
    prepared.write_text(subset)
    environment = {
        "CARRIER_INPUT": str(prepared.resolve()),
        "CARRIER_LEFS": str(Path(lefs).resolve()),
        "CARRIER_OUTPUT": str(run.resolve()),
        "CARRIER_THREADS": str(threads),
        "CARRIER_KEEPOUT": kept(box),
        "CARRIER_KEEPOUT_ADJUSTMENT": str(CLOSED),
    }
    mounts = []
    for path in (run, Path(lefs), SCRIPT.parent):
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
    with (run / "route.log").open("w") as log:
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False)
    if not (run / "run.sha256").is_file():
        raise ValueError("The route script did not finish its run; see route.log")
    result = save_routes(parent, subset, run, out / ARCHIVE, box, corridor(text, lefs), threads)
    prepared.unlink()
    (out / ROUTE).write_text(json.dumps(result, indent=2) + "\n")
    return result


def apply(source_def, source_gds, lefs, tech, routes, recorded, output_def, output_gds):
    """Fix the stage's routed nets into the opened carrier's DEF and stream them.

    `routes` is the stage's archive and `recorded` the path of its record; the
    build record is written beside `output_def`."""
    opened = check_opened(source_def, lefs)
    recorded = json.loads(Path(recorded).read_text())
    if recorded["parent_def_sha256"] != opened["def_sha256"] or recorded["routes_sha256"] != digest(routes):
        raise ValueError("The routes are not the ones the stage recorded on this parent")
    args = SimpleNamespace(
        stage=STAGE,
        source_def=source_def,
        source_gds=source_gds,
        lefs=lefs,
        tech=tech,
        routes=routes,
        output_def=output_def,
        output_gds=output_gds,
        report=output_def.with_name(BUILD),
    )
    fixture_routes.build(args, record=OPENED, expected=carried(section(source_def.read_text(), "NETS")))
    return json.loads(args.report.read_text())


def deck_report(report, gds, prefix=""):
    """One native report's categories, markers and measured values.

    Each measured value's keys are sorted and the values are kept in order of
    their content: the deck prints an item's values in no fixed order from one
    run to the next, and the record has to read the same after a replay."""
    found = native_report(report, gds, prefix)
    for rows in found.get("measured", {}).values():
        rows[:] = sorted((dict(sorted(row.items())) for row in rows), key=lambda row: json.dumps(row))
    return found


def record(out, interfaces, decks, antenna, attributed, parent_gds, parent_antenna, klayout, pdk):
    """Assemble the committed record from the stage's directory, the native decks and the carrier probe.

    `parent_gds` and `parent_antenna` are the opened carrier and its own antenna
    report. `attributed` is `read_antenna.py`'s reading of the stage's report,
    which names the wire under each marker: the record keeps the nets of each rule."""
    built = json.loads((out / BUILD).read_text())
    run = json.loads((out / ROUTE).read_text())
    gds, definition = out / "candidate.gds", out / "candidate.def"
    if digest(gds) != built["gds_sha256"] or digest(definition) != built["def_sha256"]:
        raise ValueError("The stage directory does not hold the streams of its build record")
    if digest(out / ARCHIVE) != run["routes_sha256"] or built["routes_sha256"] != run["routes_sha256"]:
        raise ValueError("The stage directory does not hold the routes of its record")
    if digest(SCRIPT) != run["route_script_sha256"]:
        raise ValueError("The route script changed since the stage ran")
    probe = json.loads(Path(interfaces).read_text())
    if probe["gds_sha256"] != built["gds_sha256"]:
        raise ValueError("The probe describes another stream")
    if probe["signal_nets_physically_connected"] != built["total_fixed_nets"]:
        raise ValueError(
            f"The probe connects {probe['signal_nets_physically_connected']} "
            f"of the stage's {built['total_fixed_nets']} fixed nets"
        )
    metal = deck_report(decks, gds)
    if metal["categories"] != CATEGORIES or metal["markers"]:
        raise ValueError(f"The native metal and via decks report {metal['markers']} on the routed carrier")
    ant, before = deck_report(antenna, gds, "ANT."), deck_report(parent_antenna, parent_gds, "ANT.")
    if ant["categories"] != ANTENNA or before["categories"] != ANTENNA:
        raise ValueError(f"Expected the {ANTENNA}-rule antenna deck on both streams")
    if before["gds_sha256"] != built["parent_gds_sha256"]:
        raise ValueError("The parent's antenna report was not read on the opened carrier")
    read = json.loads(Path(attributed).read_text())
    if read["markers"] != ant["markers"] or read["gds_sha256"] != built["gds_sha256"]:
        raise ValueError("The antenna reader describes another stream or report")
    ant["nets"] = {
        rule: sorted({n for m in read["locations"] if m["rule"] == rule for n in m["nets"]})
        for rule in ant["markers"]
    }
    return {
        "schema": SCHEMA,
        **built,
        "route": {**run, "driver_sha256": digest(__file__)},
        "native_drc": {
            "version": klayout,
            "pdk": pdk,
            "variant": "D",
            "mode": "deep",
            "decks": NATIVE,
            "metal_and_via": metal,
            "antenna": {"parent": before, "routed": ant},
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
    summary = subs.add_parser("record")
    for name in ("out", "interfaces", "decks", "antenna", "attributed", "parent_gds", "parent_antenna", "output"):
        summary.add_argument(name, type=Path)
    for name in ("--klayout", "--pdk"):
        summary.add_argument(name, required=True)
    args = vars(parser.parse_args())
    command = args.pop("command")
    if command == "route":
        result = route(**args)
        print(json.dumps({k: v for k, v in result.items() if k != "through_corridor"}, indent=2))
    elif command == "apply":
        print(json.dumps(apply(**args), indent=2))
    else:
        output = args.pop("output")
        output.write_text(json.dumps(record(**args), indent=2) + "\n")
