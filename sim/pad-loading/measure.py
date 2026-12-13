"""Replay the GF180D asig_5p0 clamp loading on one powered measurement pad."""

import argparse
import itertools
import math
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAD = "gf180mcu_fd_io__asig_5p0"
EXACT_KEYS = ("diode_corner", "temp_c", "dvdd_v", "pad_v", "gmin_s")
sys.path.insert(0, str(HERE.parent))
from ngspice_replay import (
    parse_readings,
    require_ngspice,
    run_batch,
    write_or_compare_csv,
)
from qualification_pdk import PAD_FILE, check_inputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    pdk = args.pdk.resolve()
    try:
        simulator = require_ngspice(args.ngspice, (46,))
    except ValueError as exc:
        parser.error(str(exc))
    check_inputs(pdk, include_pad=True)
    io = (pdk / PAD_FILE).read_text()
    cells = re.findall(rf"(?ms)^\.SUBCKT {PAD} [^\n]+\n.*?^\.ENDS[^\n]*\n", io)
    if len(cells) != 1:
        raise ValueError("Expected one exact foundry pad subcircuit")
    # Copy only the two pad-facing diode cards onto a separate ideal-voltage node.
    # The rail clamp and the MOS bypass do not touch ASIG5V.
    separate = []
    for line in cells[0].splitlines():
        if line.startswith(("D2 ", "D3 ")):
            name, pos, neg, *model = line.split()
            nodes = {"DVSS": "0", "DVDD": "supply", "ASIG5V": "clamps"}
            separate.append(" ".join([name, nodes[pos], nodes[neg], *model]))
    if len(separate) != 2:
        raise ValueError("Unexpected pad clamp topology")
    clamp_cards = "\n".join(separate)
    models = pdk / "libs.tech/ngspice"

    def point(case):
        corner, temp, rail, fraction, gmin = case
        bias = round(rail * fraction, 6)
        deck = f"""One GF180D measurement pad with ideal rails and no DUT or switch
.include "{models}/design.ngspice"
.lib "{models}/sm141064.ngspice" diode_{corner}
.lib "{models}/sm141064.ngspice" moscap_{corner}
{cells[0]}
Vrail supply 0 {rail}
Vm pad 0 DC {bias} AC 0.01
Xpad pad supply 0 supply 0 {PAD}
Vcheck clamps 0 DC {bias}
{clamp_cards}
.temp {temp}
.options gmin={gmin} abstol=1e-22 reltol=1e-7
.control
set numdgt=14
op
print i(vm) @d.xpad.d2[id] @d.xpad.d3[id] @d2[id] @d3[id]
ac lin 1 10000 10000
let cpad = -imag(i(vm))/(2*pi*10000*0.01)
print cpad
quit
.endc
.end
"""
        out = run_batch(simulator, deck, filename="pad.cir")
        d2 = parse_readings(out, "@d.xpad.d2[id]")
        d3 = parse_readings(out, "@d.xpad.d3[id]")
        net = d2 - d3
        current = parse_readings(out, "i(vm)")
        capacitance = parse_readings(out, "cpad")
        for branch, separately in ((d2, "@d2[id]"), (d3, "@d3[id]")):
            if not math.isclose(
                branch, parse_readings(out, separately), rel_tol=1e-5, abs_tol=1e-19
            ):
                raise ValueError(f"Isolated diode and full pad differ at {case}")
        if not 0 < capacitance < 1e-9:
            raise ValueError(f"No finite pad capacitance at {case}")
        return {
            "diode_corner": corner,
            "temp_c": temp,
            "dvdd_v": rail,
            "pad_v": bias,
            "gmin_s": gmin,
            "d2_a": d2,
            "d3_a": d3,
            "clamp_net_a": net,
            "source_a": current,
            "capacitance_f": capacitance,
        }

    grid = [
        (p, t, v, f, 1e-18)
        for p, t, v, f in itertools.product(
            ("typical", "ss", "ff"),
            (-40, 25, 125),
            (3.0, 3.3, 3.6),
            (0, 0.25, 0.5, 0.75, 1),
        )
    ]
    grid.extend(
        ("typical", t, 3.3, f, g)
        for t, f, g in itertools.product((-40, 25, 125), (0, 0.5, 1), (1e-12, 1e-21))
    )
    with ThreadPoolExecutor(args.jobs) as workers:
        rows = list(workers.map(point, grid))
    target = HERE / "measurements.csv"
    write_or_compare_csv(
        rows,
        fieldnames=list(rows[0]),
        reference_path=target,
        output_path=target if args.write else None,
        exact_keys=EXACT_KEYS,
        rel_tol=2e-5,
        abs_tol=2e-17,
    )
    print(f"{len(rows)} powered-pad DC and AC measurements")


if __name__ == "__main__":
    main()
