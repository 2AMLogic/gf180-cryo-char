"""Measure the AC loading of parallel open reference switches at the T4 stimulus."""

import argparse
import sys
from itertools import product
from math import hypot, isclose, pi
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ngspice_replay import (
    build_switch_deck,
    load_switch_reference,
    parse_readings,
    require_ngspice,
    run_batch,
    write_or_compare_csv,
)
from qualification_pdk import check_inputs

SOURCE = HERE.parents[1] / "spec/switch-reference.spice"
EXACT_KEYS = ("process", "temperature_c", "far_v", "branches")
AC_CONTROL = (
    ".control\n"
    "set numdgt=12\n"
    "ac lin 1 10k 10k\n"
    "let ir = -real(i(vsense))\n"
    "let ii = -imag(i(vsense))\n"
    "print ir ii\n"
    "quit\n"
    ".endc\n"
    ".end\n"
)


def measure(pdk, simulator):
    check_inputs(pdk, include_pad=False)
    simulator = require_ngspice(simulator, (46, 47))
    _, base, devices = load_switch_reference(SOURCE)
    for corner, temp, far, branches in product(
        ("typical", "ff", "ss", "fs", "sf"), (-40, 25, 125), (0, 3.3), (0, 1, 4)
    ):
        circuit = build_switch_deck(
            base,
            devices,
            corner=corner,
            temp=temp,
            far=far,
            vsense="DC 0 AC 0.01",
            branches=branches,
        )
        out = run_batch(simulator, f"{circuit}\n{AC_CONTROL}", pdk=pdk)
        currents = [parse_readings(out, name) for name in ("ir", "ii")]
        yield {
            "process": corner,
            "temperature_c": temp,
            "far_v": far,
            "branches": branches,
            "real_a": currents[0],
            "imag_a": currents[1],
            "magnitude_pa": hypot(*currents) * 1e12,
            "equivalent_cap_ff": currents[1] * 1e15 / (2 * pi * 10000 * 0.01),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", required=True, type=Path)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rows = list(measure(args.pdk.resolve(), args.ngspice))
    for i in range(0, len(rows), 3):
        empty, single, four = rows[i : i + 3]
        if empty["magnitude_pa"] != 0 or single["magnitude_pa"] <= 0:
            raise ValueError(f"Empty or connected AC control failed at {single}")
        for key in ("real_a", "imag_a"):
            if not isclose(four[key], 4 * single[key], rel_tol=1e-6, abs_tol=1e-21):
                raise ValueError(
                    f"Parallel switch population control failed at {single}"
                )
    write_or_compare_csv(
        rows,
        fieldnames=list(rows[0]),
        reference_path=HERE / "ac-loading.csv",
        output_path=args.output,
        exact_keys=EXACT_KEYS,
        rel_tol=1e-5,
        abs_tol=1e-21,
    )
    print(f"{len(rows)} AC measurements including disconnected controls")


if __name__ == "__main__":
    main()
