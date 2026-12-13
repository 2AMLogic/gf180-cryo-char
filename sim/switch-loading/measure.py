"""Measure terminal current and its BSIM components on the single-switch control."""

import argparse
import itertools
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "spec/switch-reference.spice"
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

VECTORS = {
    "terminal_a": "i(vsense)",
    "pmos_igisl_a": "@m.xp.m0[igisl]",
    "pmos_igidl_a": "@m.xp.m0[igidl]",
    "pmos_ibs_a": "@m.xp.m0[ibs]",
    "pmos_id_a": "@m.xp.m0[id]",
    "nmos_id_a": "@m.xn.m0[id]",
    "nmos_ibs_a": "@m.xn.m0[ibs]",
    "nmos_igidl_a": "@m.xn.m0[igidl]",
    "nmos_igisl_a": "@m.xn.m0[igisl]",
}
BIASES = tuple(itertools.product((0, 3.3), (3.3, 2.75, 2.2, 1.65)))
EXACT_KEYS = ("process", "temperature_c", "far_v", "pmos_gate_v")


def measured_rows(pdk, simulator):
    simulator = require_ngspice(simulator, (46, 47))
    reference, _, _ = load_switch_reference(SOURCE)
    # Keep the well on its original independent 3.3 V rail throughout.
    if reference.count("Xp far rail measured rail") != 1:
        raise ValueError("The reference switch topology has changed")
    template = reference.replace(
        "Xp far rail measured rail", "Vpg pg 0 3.3\nXp far pg measured rail"
    )
    controls = [".control", "set numdgt=12"]
    for far, gate in BIASES:
        controls.extend(
            [
                f"alter Vfar = {far}",
                f"alter Vpg = {gate}",
                "op",
                "print " + " ".join(VECTORS.values()),
            ]
        )
    controls.extend(["quit", ".endc", ".end", ""])
    control_text = "\n".join(controls)
    for corner, temperature in itertools.product(
        ("typical", "ff", "ss", "fs", "sf"), (-40, 25, 125)
    ):
        bench = build_switch_deck(template, (), corner=corner, temp=temperature)
        out = run_batch(simulator, bench + control_text, pdk=pdk)
        samples = {
            label: parse_readings(out, vector, count=len(BIASES), raw=True)
            for label, vector in VECTORS.items()
        }
        for i, (far, gate) in enumerate(BIASES):
            yield {
                "process": corner,
                "temperature_c": temperature,
                "far_v": far,
                "pmos_gate_v": gate,
                **{k: v[i] for k, v in samples.items()},
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", required=True, type=Path)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--output", type=Path, help="write a new measurement file")
    args = parser.parse_args()
    pdk = args.pdk.resolve()
    check_inputs(pdk, include_pad=False)
    rows = list(measured_rows(pdk, args.ngspice))
    write_or_compare_csv(
        rows,
        fieldnames=list(rows[0]),
        reference_path=HERE / "measurements.csv",
        output_path=args.output,
        exact_keys=EXACT_KEYS,
        rel_tol=1e-4,
        abs_tol=1e-19,
    )
    if not args.output:
        print(f"Reproduced {len(rows)} switch bias and PVT points.")


if __name__ == "__main__":
    main()
