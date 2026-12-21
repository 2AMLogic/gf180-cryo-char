"""Replay the GF180D asig_5p0 clamp loading on one powered measurement pad.

The experiment is declared in testbench/tb.json and driven through sim/harness:
the harness loads and validates the manifest, resolves the PDK install
(sim/pdk.json), composes each deck from the manifest, the foundry pad cell and
one PVT point, runs ngspice and parses its readings. This driver adds the two
axes the generic PVT grid cannot carry -- the ASIG5V bias as a fraction of DVDD
and the GMIN solver controls -- and replays sim/pad-loading/measurements.csv.
"""

import argparse
import itertools
import math
import re
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1]))
from ngspice_replay import require_ngspice, write_or_compare_csv  # noqa: E402
from sim.harness.corners import Corner, PvtPoint, supply_points  # noqa: E402
from sim.harness.runner import run_point  # noqa: E402
from sim.harness.testbench import MANIFEST_NAME, Testbench, freeze, load  # noqa: E402
from sim.qualification_pdk import PAD_FILE, check_inputs, harness_pdk  # noqa: E402

PAD = "gf180mcu_fd_io__asig_5p0"
EXACT_KEYS = ("diode_corner", "temp_c", "dvdd_v", "pad_v", "gmin_s")
DIODE_CORNERS = {
    "typical": Corner("typical", ("diode_typical", "moscap_typical"),
                      "typical diode / typical MOS capacitor"),
    "ss": Corner("ss", ("diode_ss", "moscap_ss"), "slow diode / slow MOS capacitor"),
    "ff": Corner("ff", ("diode_ff", "moscap_ff"), "fast diode / fast MOS capacitor"),
}
PAD_FRACTIONS = (0, 0.25, 0.5, 0.75, 1)
CONTROL_FRACTIONS = (0, 0.5, 1)
CONTROL_GMIN = (1e-12, 1e-21)


def pad_models(pdk):
    """Return the foundry pad cell and the isolated clamp pair (extra_subckts).

    Only the two pad-facing diode cards are copied onto a separate ideal-voltage
    node: the rail clamp and the MOS bypass do not touch ASIG5V.
    """
    io = (pdk.path / PAD_FILE).read_text()
    cells = re.findall(rf"(?ms)^\.SUBCKT {PAD} [^\n]+\n.*?^\.ENDS[^\n]*\n", io)
    if len(cells) != 1:
        raise ValueError("Expected one exact foundry pad subcircuit")
    nodes = {"DVSS": "0", "DVDD": "supply", "ASIG5V": "clamps"}
    separate = []
    for line in cells[0].splitlines():
        if line.startswith(("D2 ", "D3 ")):
            name, pos, neg, *model = line.split()
            separate.append(" ".join([name, nodes[pos], nodes[neg], *model]))
    if len(separate) != 2:
        raise ValueError("Unexpected pad clamp topology")
    return [cells[0].rstrip("\n"), "", ".subckt pad_clamps clamps supply", *separate, ".ends"]


def pad_voltage(rail, fraction):
    return round(rail * fraction, 6)


def baseline_gmin(tb):
    for option in tb.options:
        if option.startswith("gmin="):
            return float(option.split("=", 1)[1])
    raise ValueError(f"{tb.directory / MANIFEST_NAME}: the pad bench needs a gmin= option")


def cases(tb):
    """Return (PvtPoint, pad fraction, GMIN) for every CSV row, in file order.

    The PVT axes come from the manifest. The diode and MOS-capacitor sections
    each named corner selects are this PDK's, so the corners are built here
    rather than drawn from the harness's generic MOS set.
    """
    unknown = [name for name in tb.corners if name not in DIODE_CORNERS]
    if unknown:
        raise ValueError(f"unknown diode corner(s) {', '.join(unknown)}; "
                         f"known: {', '.join(DIODE_CORNERS)}")
    baseline = baseline_gmin(tb)
    supplies = supply_points(tb.nominal_supply_v, tb.supply_tolerance)
    nominal = min(supplies, key=lambda rail: abs(rail - tb.nominal_supply_v))
    main = [
        (PvtPoint(corner, temp, rail), fraction, baseline)
        for corner, temp, rail, fraction in itertools.product(
            (DIODE_CORNERS[name] for name in tb.corners), tb.temperatures_c,
            supplies, PAD_FRACTIONS,
        )
    ]
    controls = [
        (PvtPoint(DIODE_CORNERS["typical"], temp, nominal), fraction, gmin)
        for temp, fraction, gmin in itertools.product(
            tb.temperatures_c, CONTROL_FRACTIONS, CONTROL_GMIN
        )
    ]
    return main + controls


def case_bench(tb: Testbench, case):
    """Apply the source voltages and GMIN for one CSV row."""
    point, fraction, gmin = case
    # ngspice substitutes string parameters verbatim. A numeric parameter
    # takes a different conversion path: even 3.0 can gain one ULP, enough
    # to change the near-zero current of the ideal pad source.
    params = {
        **tb.params,
        "pad_frac": fraction,
        "rail_dc": f'"{point.vdd}"',
        "pad_dc": f'"{pad_voltage(point.vdd, fraction)}"',
    }
    options = tuple(
        f"gmin={gmin:g}" if option.startswith("gmin=") else option for option in tb.options
    )
    return replace(tb, params=params, options=options)


def measure_point(tb, pdk, models, simulator, workdir, case):
    point, fraction, gmin = case
    result = run_point(
        case_bench(tb, case), pdk, point, workdir, simulator=simulator,
        extra_subckts=lambda _pdk: models,
        ignore_startup=True, require_unique_measurements=True,
    )
    if result.status != "ok":
        raise ValueError(f"ngspice did not measure {point.corner_id} at pad fraction "
                         f"{fraction}, GMIN {gmin:g}: {result.message}")
    readings = result.measurements
    d2, d3 = readings["d2"], readings["d3"]
    for branch, isolated in ((d2, readings["d2_isolated"]), (d3, readings["d3_isolated"])):
        if not math.isclose(branch, isolated, rel_tol=1e-5, abs_tol=1e-19):
            raise ValueError(f"Isolated diode and full pad differ at {case}")
    capacitance = readings["cpad"]
    if not 0 < capacitance < 1e-9:
        raise ValueError(f"No finite pad capacitance at {case}")
    return {
        "diode_corner": point.corner.name,
        "temp_c": f"{point.temp_c:g}",
        "dvdd_v": point.vdd,
        "pad_v": pad_voltage(point.vdd, fraction),
        "gmin_s": gmin,
        "d2_a": d2,
        "d3_a": d3,
        "clamp_net_a": d2 - d3,
        "source_a": readings["source"],
        "capacitance_f": capacitance,
    }


def measure_rows(pdk, simulator, jobs, workdir=None, bench=None):
    """Return CSV rows in file order. Retain artifacts under workdir if supplied."""
    # freeze() updates the bench paths, so keep that change local to this replay.
    tb = load(HERE) if bench is None else replace(bench)
    models = pad_models(pdk)
    grid = cases(tb)

    if workdir is None:
        workspace = tempfile.TemporaryDirectory(prefix="pad-loading-")
    else:
        parent = Path(workdir).resolve()
        parent.mkdir(parents=True, exist_ok=True)
        scratch = tempfile.mkdtemp(prefix="run-", dir=parent)
        print(f"decks and logs: {scratch}", flush=True)
        workspace = nullcontext(scratch)

    with workspace as scratch:
        run_dir = Path(scratch)
        freeze(tb, run_dir / "frozen")

        def run(index_case):
            index, case = index_case
            return measure_point(tb, pdk, models, simulator,
                                 run_dir / f"{index:03d}-{case[0].corner_id}", case)

        with ThreadPoolExecutor(jobs) as workers:
            return list(workers.map(run, enumerate(grid)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path,
                        help="GF180D variant directory (default: the harness's own resolution)")
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--jobs", type=int, default=1)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--write", action="store_true",
                        help="replace sim/pad-loading/measurements.csv")
    target.add_argument("--output", type=Path, help="write a new measurement file here")
    parser.add_argument("--workdir", type=Path,
                        help="parent for retained testbench, decks and logs (default: temporary)")
    args = parser.parse_args(argv)
    pdk = harness_pdk(args.pdk)
    check_inputs(pdk.path, include_pad=True)
    try:
        simulator = require_ngspice(args.ngspice, (46,))
    except ValueError as exc:
        parser.error(str(exc))
    reference = HERE / "measurements.csv"
    rows = measure_rows(pdk, simulator, args.jobs, args.workdir)
    write_or_compare_csv(
        rows,
        fieldnames=list(rows[0]),
        reference_path=reference,
        output_path=args.output or (reference if args.write else None),
        exact_keys=EXACT_KEYS,
        rel_tol=2e-5,
        abs_tol=2e-17,
    )
    print(f"{len(rows)} powered-pad DC and AC measurements")


if __name__ == "__main__":
    main()
