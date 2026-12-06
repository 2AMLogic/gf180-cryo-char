"""Trial-route the transistor arrays on the installed carrier and locate what stops them.

Its parent is the repaired carrier of `decoder_antenna.py`, GDS SHA-256 `e729bf65…`
and DEF `5942c437…`, with the isolated FETs and the decoder fixed, and every command
refuses another. The committed trial left the five array stages at 707 of their
1,040 nets open, each cut off at 16 iterations on the placement, before either of
the two stages before it was routed.

`stage` routes one array stage alone on the parent with the committed trial
driver's own input and readback, on the committed trial script and in the image
the routing stages pin: it never errors on findings and caps the iterations. With
`--global-only` the script stops after the global route and leaves its guides and
its congestion report; no net is drawn. `record` reads the run folders back,
checks each router input against the one the committed driver prepares from the
parent, and writes the record. Besides the row the committed driver reads, the
record says where each stage's nets end, by the place of their selector bank in
the floorplan, and where the router's reports sit, by the regions the floorplan
makes between the two large MIM specimens and the selector banks.

A trial is evidence about the stream and not a route to install."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import time

from decoder_first import IMAGE, outline
from fixture_routes import check_parent
from isofet_exits import build
from layout.lef import parse_macro
from prepare_carrier import section
from route_receiver import blockage_block
from trial_route import ARRAYS, OPENROAD, SCRIPT, collect, digest, findings, router_input

HERE = Path(__file__).resolve().parent
DEVICE = HERE / "device-carrier"
PARENT = DEVICE / "decoder-antenna.json"
RECORD = DEVICE / "array-trial.json"
SCHEMA = "gf180-cryo-char.flow/carrier-array-trial/1"
STAGES = tuple(f"array-{kind}" for kind in ARRAYS)
THREADS = 2
ITERATIONS = 64
FIXED = 582
GLOBAL = "global"
DETAILED = "detailed"
SPECIMENS = ("spec_452", "spec_453", "spec_454", "spec_455")
PLACED = re.compile(r"^(\S+) (\S+) \+ FIXED \( (\d+) (\d+) \) N$")
PIN = re.compile(r"\( (\S+) (\S+) \)")
HOT = re.compile(r"comment: capacity:\d+ usage:\d+ congestion:(\d+)")
TABLE = re.compile(
    r"^(Metal\d)\s+(\d+)\s+(\d+)\s+[\d.]+%\s+(\d+)\s*/\s*(\d+)\s*/\s*(\d+)$", re.M
)
ROW_UM = 5.0
COLUMN = "column"
COVERED = "covered"
OPEN = "open"


def floorplan(text, lefs):
    """The outlines an array net crosses, in micrometres: the four MIM specimens, the
    selector banks and the band the two large specimens make across the die."""
    mims = {name: [v / 2000 for v in outline(text, lefs, name)] for name in SPECIMENS}
    banks = {}
    for name, entry in section(text, "COMPONENTS").items():
        if name.startswith("sw_bank_"):
            found = PLACED.fullmatch(entry)
            if not found or found[2] != name:
                raise ValueError(f"{name} is not placed once, unturned, under its own name")
            width, height = parse_macro(Path(lefs) / f"{name}.lef", name)["size_nm"]
            x, y = int(found[3]) / 2000, int(found[4]) / 2000
            banks[name] = [x, y, x + width / 1000, y + height / 1000]
    west, east = mims["spec_454"], mims["spec_455"]
    die = re.search(r"^DIEAREA \( 0 0 \) \( (\d+) (\d+) \) ;$", text, re.M)
    top = max(west[3], east[3])
    if not die or not banks or not any(bank[1] >= top for bank in banks.values()):
        raise ValueError("The carrier has no die area or no selector bank above the MIM band")
    return {
        "mim": mims,
        "banks": banks,
        "band": [0.0, west[1], 0.0, top],
        "selector_top": max(bank[3] for bank in banks.values()),
        "die": [int(v) / 2000 for v in die.groups()],
    }


def regions(plan):
    """The floorplan's regions: each a name and its rectangle in micrometres.

    The first rectangle a point lies in names its region. South of the band the
    arrays sit, in the band the two large specimens leave the ways north, and
    above it the selector banks take the nets."""
    west, mid, east = (plan["mim"][name] for name in ("spec_454", "spec_452", "spec_455"))
    bottom, top, width = plan["band"][1], plan["band"][3], plan["die"][0]
    south = min(bank[1] for bank in plan["banks"].values() if bank[1] >= top)
    return [
        ("south of the MIM band", [0.0, 0.0, width, bottom]),
        ("west of spec_454", [0.0, bottom, west[0], top]),
        ("under spec_454", [west[0], bottom, west[2], top]),
        ("corridor between spec_454 and spec_452", [west[2], bottom, mid[0], top]),
        ("under spec_452 and spec_453", [mid[0], bottom, mid[2], mid[3]]),
        ("channel between spec_453 and spec_455", [mid[2], bottom, east[0], mid[3]]),
        ("north of spec_452, to spec_455", [mid[0], mid[3], east[0], top]),
        ("under spec_455", [east[0], bottom, east[2], top]),
        ("east of spec_455", [east[2], bottom, width, top]),
        ("above the band, below the selector banks", [0.0, top, width, south]),
        ("selector banks", [0.0, south, width, plan["selector_top"]]),
        ("north of the selector banks", [0.0, plan["selector_top"], width, plan["die"][1]]),
    ]


def place_of(bank, x, plan):
    """The place of a selector bank's contact at `x` on the bank's north edge.

    A bank that stands in the corridor between the two large specimens is reached
    through the corridor alone. A bank whose north edge has another bank a row
    above it keeps that contact under the other bank. Any other lies open."""
    left, bottom, right, top = plan["banks"][bank]
    west, east = plan["mim"]["spec_454"], plan["mim"]["spec_455"]
    if left >= west[2] and right <= east[0] and top <= plan["band"][3]:
        return COLUMN
    for name, other in plan["banks"].items():
        if name != bank and 0 <= other[1] - top <= ROW_UM and other[0] <= x <= other[2]:
            return COVERED
    return OPEN


def contacts(nets, new, plan):
    """Each of the stage's nets with the one selector bank and contact it ends on.

    Refuses a net that does not end on exactly one selector bank."""
    for name in new:
        found = [
            (inst, pin)
            for inst, pin in PIN.findall(nets[name].split(" + USE ")[0])
            if inst in plan["banks"]
        ]
        if len(found) != 1:
            raise ValueError(f"{name} does not end on exactly one selector bank")
        yield name, *found[0]


def ends(nets, new, lefs, plan):
    """Where the stage's nets end: the place of each one's selector-bank contact."""
    macros, places, banks = {}, Counter(), {}
    for name, bank, pin in contacts(nets, new, plan):
        if bank not in macros:
            macros[bank] = parse_macro(Path(lefs) / f"{bank}.lef", bank)
        ports = macros[bank]["pins"][pin]
        if len(ports) != 1 or ports[0][1] != "RECT":
            raise ValueError(f"The contact {bank} {pin} is not one rectangle")
        a, c = ports[0][2][0], ports[0][2][2]
        place = place_of(bank, plan["banks"][bank][0] + (a + c) / 2000, plan)
        places[place] += 1
        row = banks.setdefault(bank, {"place": place, "nets": 0, "at_um": plan["banks"][bank][:2]})
        if row["place"] != place:
            raise ValueError(f"The contacts of {bank} do not share one place")
        row["nets"] += 1
    return {"nets": {place: places[place] for place in (OPEN, COVERED, COLUMN)}, "banks": banks}


def region_of(box, table):
    """The region a report's box lies in, by the centre of the box."""
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    for name, (a, b, c, d) in table:
        if a <= x < c and b <= y < d:
            return name
    return "off the die"


def binned(rows, table, amounts=None):
    """Router findings by the region they lie in: how many, and their summed `amounts`."""
    count, total = Counter(), Counter()
    for number, row in enumerate(rows):
        name = region_of(row["box_um"], table)
        count[name] += 1
        total[name] += 1 if amounts is None else amounts[number]
    return {
        name: {"findings": count[name], "congestion": total[name]}
        for name in sorted(count, key=lambda n: (-count[n], n))
    }


def congestion(log):
    """The global router's last congestion report, by metal."""
    reports = log.rsplit("Final congestion report:", 1)
    if len(reports) != 2:
        raise ValueError("The log holds no final congestion report")
    rows = TABLE.findall(reports[1])
    if len(rows) != 5:
        raise ValueError("Unreadable final congestion report")
    return {
        metal: {
            "resource": int(resource),
            "demand": int(demand),
            "max_h": int(h),
            "max_v": int(v),
            "total": int(total),
        }
        for metal, resource, demand, h, v, total in rows
    }


def read_run(text, stage, out, lefs, tech, subset=None, new=None):
    """Read one run back as the committed driver reads it, with its build, its settings,
    where its nets end and where its reports sit.

    `subset` and `new` are the input prepared from `text` and the nets it opens;
    given neither, both are prepared here and the saved input has to equal the one
    prepared. Refuses a run that did not read that input or did not finish."""
    if subset is None:
        subset, new = router_input(text, stage, lefs, tech)
        if not new:
            raise ValueError(f"No {stage} net is open")
    if not (out / "input.def").is_file():
        raise ValueError(f"The {stage} run saved no router input")
    if (out / "input.def").read_text() != subset:
        raise ValueError(f"The {stage} router input is not the one prepared from the parent")
    if not (out / "run.json").is_file() or not (out / "route.log").is_file():
        raise ValueError(f"The {stage} run left no run.json and route.log")
    settings = json.loads((out / "run.json").read_text())
    if settings["nets"] != len(new):
        raise ValueError(f"The {stage} run was given another set of nets")
    row, nets = collect(text, stage, out, new)
    row.update(settings, openroad=build(out))
    row["mode"] = GLOBAL if settings["global_only"] else DETAILED
    plan = floorplan(text, lefs)
    nets = section(text, "NETS")
    row["ends"] = ends(nets, new, lefs, plan)
    table = regions(plan)
    row["global_route_congestion"] = congestion((out / "route.log").read_text())
    if (out / "congestion.rpt").is_file():
        report = (out / "congestion.rpt").read_text()
        amounts = [int(v) for v in HOT.findall(report)]
        if len(amounts) != report.count("violation type:"):
            raise ValueError("Unreadable congestion report")
        row["global_route_hot_spots"] = binned(findings(report), table, amounts)
    elif any(metal["total"] for metal in row["global_route_congestion"].values()):
        raise ValueError(f"The {stage} global route reports overflow and left no congestion report")
    if row["detailed_routed"]:
        banks = {name: bank for name, bank, _ in contacts(nets, new, plan)}
        row["left_open_by_bank"] = dict(sorted(Counter(banks[name] for name in row["left_open"]).items()))
        row["detail_findings_by_region"] = binned(
            findings((out / "detail.drc").read_text()), table
        )
    return row, nets


def run_stage(state, stage, out, lefs, tech, threads, iterations, global_only=False):
    """Prepare the committed trial driver's input for one stage's open nets, run the
    committed trial script on it and read the run back."""
    check_parent(state, record=PARENT)
    text = state.read_text()
    subset, new = router_input(text, stage, lefs, tech)
    if not new:
        raise ValueError(f"No {stage} net is open")
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError("Use a fresh stage directory for each route")
    (out / "input.def").write_text(subset)
    environment = {
        "CARRIER_INPUT": f"{out.resolve()}/input.def",
        "CARRIER_LEFS": str(Path(lefs).resolve()),
        "CARRIER_OUTPUT": str(out.resolve()),
        "TRIAL_THREADS": str(threads),
        "TRIAL_ITERS": str(iterations),
    }
    if global_only:
        environment["TRIAL_GLOBAL_ONLY"] = "1"
    mounts = []
    for path in (out, Path(lefs), SCRIPT.parent):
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
    start = time.time()
    with (out / "route.log").open("w") as log:
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False)
    (out / "run.json").write_text(
        json.dumps(
            {
                "runtime_s": round(time.time() - start),
                "threads": threads,
                "iteration_limit": iterations,
                "global_only": global_only,
                "nets": len(new),
            }
        )
    )
    return read_run(text, stage, out, lefs, tech, subset, new)


def brief(row):
    """A run's row without the nets it closed, opened or was reported on."""
    return json.dumps(
        {
            k: v
            for k, v in row.items()
            if k not in ("routed", "left_open", "first_findings", "ends")
        }
    )


def collected(runs):
    """One stage's runs by mode: it refuses a stage without a run, two runs of one mode
    and runs that were not given the same nets."""
    by_mode = {}
    for row in runs:
        if row["mode"] in by_mode:
            raise ValueError(f"Two {row['mode']} runs of one stage")
        by_mode[row["mode"]] = row
    if not by_mode:
        raise ValueError("No run of the stage under the work directory")
    if len({row["nets"] for row in by_mode.values()}) != 1:
        raise ValueError("The runs of one stage were not given the same nets")
    return by_mode


def one_build(stages):
    """The OpenROAD build every run names, refusing runs made on more than one."""
    builds = {row["openroad"] for runs in stages.values() for row in runs.values()}
    if len(builds) != 1:
        raise ValueError(f"The runs were made on more than one OpenROAD build: {sorted(builds)}")
    return builds.pop()


def record(args):
    """Read every stage's runs back from the parent, check them and write the record.

    Each stage runs alone on the parent: a run named for the stage draws its routes,
    and one named `<stage>-global` stops after the global route."""
    check_parent(args.parent, args.gds, record=PARENT)
    text = args.parent.read_text()
    if sum("+ FIXED " in entry for entry in section(text, "NETS").values()) != FIXED:
        raise ValueError(f"Expected the {FIXED} fixed nets of the repaired carrier")
    plan = floorplan(text, args.lefs)
    stages = {}
    for stage in args.stages:
        runs = []
        for mode, name in ((DETAILED, stage), (GLOBAL, f"{stage}-{GLOBAL}")):
            out = args.work / name
            if out.is_dir():
                row, _ = read_run(text, stage, out, args.lefs, args.tech)
                if row["mode"] != mode:
                    raise ValueError(f"The run under {name} is not a {mode} route")
                runs.append(row)
        stages[stage] = collected(runs)
    return {
        "schema": SCHEMA,
        "parent_def_sha256": digest(args.parent),
        "parent_gds_sha256": digest(args.gds),
        "blockages": blockage_block(text)[0],
        "fixed_nets": FIXED,
        "router_image": IMAGE,
        "openroad": one_build(stages),
        "driver_sha256": digest(HERE / "trial_route.py"),
        "route_script_sha256": digest(SCRIPT),
        "trial_driver_sha256": digest(__file__),
        "lef_sha256": {name: digest(args.lefs / name) for name in ("mim.lef", "dut_isofet_bank.lef")},
        "floorplan_um": plan,
        "regions_um": regions(plan),
        "stage_order": list(stages),
        "stages": stages,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    one = subs.add_parser("stage")
    one.add_argument("state", type=Path)
    one.add_argument("stage", choices=STAGES)
    for name in ("out", "lefs", "tech"):
        one.add_argument(name, type=Path)
    one.add_argument("--threads", type=int, default=THREADS)
    one.add_argument("--iterations", type=int, default=ITERATIONS)
    one.add_argument("--global-only", action="store_true")
    summary = subs.add_parser("record")
    for name in ("parent", "gds", "work", "lefs", "tech", "output"):
        summary.add_argument(name, type=Path)
    summary.add_argument("stages", nargs="*", choices=STAGES)
    args = parser.parse_args()
    if args.command == "stage":
        row, _ = run_stage(
            args.state,
            args.stage,
            args.out,
            args.lefs,
            args.tech,
            args.threads,
            args.iterations,
            args.global_only,
        )
        print(brief(row))
    else:
        if not args.stages:
            args.stages = list(STAGES)
        args.output.write_text(json.dumps(record(args), indent=1) + "\n")
