"""Measure local mismatch on four inactive reference branches at fixed process corners."""

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from math import comb, hypot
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
SEEDS = range(1001, 1129)
# The hot FF case maximizes DC loading and AC magnitude in the deterministic grid.
# Swapping the two terminal biases exercises current into the opposite instrument.
CASES = (
    ("typical", 25, 0, 0),
    ("ff", 125, 0, 3.3),
    ("ff", 125, 3.3, 0),
)
COLUMNS = ("process", "temp_c", "sense_v", "far_v", "seed", "dc_a", "real_a", "imag_a")


def measure(pdk, simulator, case, seed, mismatch=1, branches=4):
    corner, temperature, sense, far = case
    _, base, cards = load_switch_reference(SOURCE)
    dut = (
        build_switch_deck(
            base,
            cards,
            corner=corner,
            temp=temperature,
            far=far,
            vsense=f"DC {sense} AC 0.01",
            mismatch=mismatch,
            branches=branches,
        )
        + "\n.end\n"
    )
    # Source the circuit after setting its seed. The PDK draws mismatch at elaboration.
    control = f"""Seeded GF180D open-switch control
.control
set numdgt=12
setseed {seed}
source dut.cir
op
let dc_a = i(vsense)
print dc_a
ac lin 1 10k 10k
let real_a = -real(i(vsense))
let imag_a = -imag(i(vsense))
print real_a imag_a
quit
.endc
.end
"""
    out = run_batch(
        simulator,
        control,
        filename="job.cir",
        extra_files={"dut.cir": dut},
        pdk=pdk,
    )
    values = {name: parse_readings(out, name, raw=True) for name in COLUMNS[5:]}
    return dict(zip(COLUMNS[:5], (*case, seed)), **values)


def currents(row):
    return tuple(float(row[k]) for k in COLUMNS[5:])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--output", type=Path, help="write the measured samples")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("Use a positive worker count")
    try:
        simulator = require_ngspice(args.ngspice, (47,))
    except ValueError as exc:
        parser.error(str(exc))
    pdk = args.pdk.resolve()
    check_inputs(pdk, include_pad=False)

    def sample(params):
        return measure(pdk, simulator, *params)

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(
            pool.map(sample, ((case, seed) for case in CASES for seed in SEEDS))
        )

    n = len(SEEDS)
    # First order statistic with P[X_(k) >= q95] >= 0.95 for independent draws.
    rank = next(
        k
        for k in range(1, n + 1)
        if sum(comb(n, i) * 0.95**i * 0.05 ** (n - i) for i in range(k)) >= 0.95
    )
    for index, case in enumerate(CASES):
        group = rows[index * n : (index + 1) * n]
        repeat = measure(pdk, simulator, case, SEEDS[0])
        if (
            currents(repeat) != currents(group[0])
            or len({currents(r) for r in group}) != n
        ):
            raise ValueError(f"Mismatch seeds or repeat failed at {case}")
        fixed = [
            currents(measure(pdk, simulator, case, seed, mismatch=0))
            for seed in SEEDS[:2]
        ]
        if fixed[0] != fixed[1] or any(
            currents(measure(pdk, simulator, case, SEEDS[0], branches=0))
        ):
            raise ValueError(f"Deterministic or disconnected control failed at {case}")
        dc = sorted(abs(currents(r)[0]) for r in group)
        ac = sorted(hypot(*currents(r)[1:]) for r in group)
        print(
            case,
            f"rank {rank}/{n}: DC {dc[rank - 1] * 1e12:.6f} pA, AC {ac[rank - 1] * 1e12:.6f} pA",
            f"(fixed {fixed[0][0] * 1e12:.6f} pA signed DC)",
        )
    write_or_compare_csv(
        rows,
        fieldnames=COLUMNS,
        reference_path=HERE / "mismatch.csv",
        output_path=args.output,
        exact_keys=COLUMNS[:5],
        rel_tol=1e-6,
        abs_tol=1e-19,
    )


if __name__ == "__main__":
    main()
