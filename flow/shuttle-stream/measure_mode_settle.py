"""Time both register-bit mode changes at the sixteen extracted receiver transistor gates."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

from assemble import digest
from measure_receiver_mode import (
    LOGIC_V,
    VRO_V,
    bench_arguments,
    extract_bank,
    placed_bank,
    receiver_cards,
    ring_clock,
    routed_ring,
)

# read rises at 10 ns and falls at 30 ns, each with the enable bench's 0.2 ns edge.
EDGES_NS = (10, 30)
EDGE_RISE_NS = 0.2
END_NS = EDGES_NS[-1] + 20
STEP_PS = 5
LOW_MAX_V = 0.33
HIGH_MIN_V = 2.97


def gates_and_instance(path):
    text = path.read_text()
    ports = re.search(r"^\.SUBCKT ro_bank ([^\n]+(?:\n\+ [^\n]+)*)", text, re.M)
    if not ports:
        raise ValueError("Missing ro_bank in extracted SPICE")
    pins = ports[1].replace("\n+ ", " ").split()
    gates = sorted(re.findall(r"^X\S+ \S+ (read(?:_b)?(?:__t\d+)?) ", text, re.M))
    if (len(pins) != 22 or "vsub" not in pins or len(gates) != 16 or len(set(gates)) != 16
            or sum(name.startswith("read_b") for name in gates) != 8):
        raise ValueError("Expected 22 bank pins and sixteen distinct receiver transistor gates")
    # The carrier straps vsub to package VSS and vprog to package VDD. The
    # local return vss is held at ground here, as in the other benches.
    rails = {"read_b": "readb", "vss": "0", "vsub": "0", "vprog": "vc"}
    nodes = ["0" if pin.startswith("en_") else rails.get(pin, pin) for pin in pins]
    return gates, "Xbank " + " ".join(nodes) + " ro_bank"


def settle_deck(corner, temperature, pdk, cards, gates, instance):
    lib = routed_ring.LIBRARY
    nodes = [("xbank." + name if "__" in name else "readb" if name == "read_b" else name)
             for name in gates]
    signals = " ".join(f"v({node})" for node in ["read", "readb", *nodes])
    rise, fall = EDGES_NS
    return f"""GF180 register-driven receiver mode change
.include "{pdk}/libs.tech/ngspice/design.ngspice"
.lib "{pdk}/libs.tech/ngspice/sm141064.ngspice" {corner}
.include "{pdk}/{ring_clock.cell_path(lib)}"
.param sw_stat_global=0
.temp {temperature}
VLOGIC vc 0 {LOGIC_V}
VRO vro 0 {VRO_V}
VREAD read 0 PWL(0 0 {rise}n 0 {rise + EDGE_RISE_NS}n {LOGIC_V} {fall}n {LOGIC_V} {fall + EDGE_RISE_NS}n 0)
XCOMP read readb vc vc 0 0 {lib}__inv_1
{cards}
{instance}
.control
set num_threads=1
set wr_singlescale
save {signals}
tran {STEP_PS}p {END_NS}n
wrdata gates.dat {signals}
quit
.endc
.end
"""


def valid(row, gates, frequency):
    return all(v >= HIGH_MIN_V if (not gate.startswith("read_b")) == frequency else v <= LOW_MAX_V
               for gate, v in zip(gates, row[3:]))


def settle_times(rows, gates):
    """Nanoseconds after each read edge by which all sixteen gates hold the new mode."""
    settled = []
    windows = [(EDGES_NS[0] * 1e-9, EDGES_NS[1] * 1e-9, True), (EDGES_NS[1] * 1e-9, None, False)]
    if not rows or not valid(rows[0], gates, False):
        raise ValueError("The sixteen gates do not start in current mode")
    for start, end, frequency in windows:
        after = [(i, row) for i, row in enumerate(rows) if row[0] >= start and (end is None or row[0] < end)]
        invalid = [i for i, row in after if not valid(row, gates, frequency)]
        if not after or not valid(after[-1][1], gates, frequency):
            raise ValueError(f"The sixteen gates never settled in {'frequency' if frequency else 'current'} mode")
        if invalid:
            last = max(invalid)
            if last + 1 >= len(rows):
                raise ValueError("The gate waveform ends inside a mode change")
            settled.append((rows[last + 1][0] - start) * 1e9)
        else:
            settled.append(0.0)
    return settled


def simulate(point, pdk, engine, cards, gates, instance):
    corner, temperature = point
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "gates.cir").write_text(settle_deck(corner, temperature, pdk, cards, gates, instance))
        proc = subprocess.run([engine, "-b", "gates.cir"], cwd=work, capture_output=True, text=True)
        output = work / "gates.dat"
        if proc.returncode or not output.exists():
            raise ValueError(proc.stderr[-1500:] + proc.stdout[-1000:])
        rows = [list(map(float, l.split())) for l in output.read_text().splitlines()[1:]]
    if not rows or rows[-1][0] < END_NS * 0.999e-9 or any(len(r) != 3 + len(gates) for r in rows):
        raise ValueError("Incomplete transistor-gate waveform")
    frequency, current = settle_times(rows, gates)
    return {"corner": corner, "temperature_c": temperature,
            "to_frequency_settled_by_ns": frequency, "to_current_settled_by_ns": current}


DEFAULT_POINTS = ["typical:25", "ss:125"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    bench_arguments(parser)
    parser.add_argument(
        "--point", action="append", metavar="CORNER:C",
        help="MOS corner and temperature to simulate; repeatable, run one at a time "
        "(default: typical:25 and ss:125)",
    )
    args = parser.parse_args()
    version = subprocess.check_output([args.ngspice, "--version"], text=True)
    match = re.search(r"ngspice-(46|47) ", version)
    if not match:
        raise ValueError("Use ngspice 46 or 47 for the GF180 models")
    pdk = args.pdk.resolve()
    points = [(corner, int(temperature)) for corner, temperature in
              (point.split(":") for point in args.point or DEFAULT_POINTS)]
    if len(set(points)) != len(points) or any(corner not in ("typical", "ss", "ff") for corner, _ in points):
        raise ValueError("Points are distinct CORNER:TEMPERATURE_C with corner typical, ss or ff")
    with tempfile.TemporaryDirectory() as tmp:
        pex = Path(tmp) / "bank.pex.spi"
        bank_digest = placed_bank(Path(tmp) / "ro_bank.gds")
        extract_bank(Path(tmp) / "ro_bank.gds", pex, pdk, args.klt,
                     receiver_parasitics_only=True)
        gates, instance = gates_and_instance(pex)
        cards = "\n".join([*receiver_cards(pdk), f'.include "{pex}"'])
        rows = [simulate(point, pdk, args.ngspice, cards, gates, instance) for point in points]
        report = {
            "logic_v": LOGIC_V, "vro_v": VRO_V, "enabled_rings": 0,
            "read_edges_ns": list(EDGES_NS), "read_edge_rise_ns": EDGE_RISE_NS, "step_ps": STEP_PS,
            "internal_low_max_v": LOW_MAX_V, "internal_high_min_v": HIGH_MIN_V,
            "read_drive": "ideal logic edges at the bank terminal read; read_b from a "
            "controller-supply 7-track inv_1; the die route from the select register is not included",
            "bank_gds_sha256": bank_digest,
            "bank_pex_sha256": digest(pex),
            "mos_model_sha256": digest(pdk / "libs.tech/ngspice/sm141064.ngspice"),
            "inverter_model_sha256": digest(pdk / ring_clock.cell_path(routed_ring.LIBRARY)),
            "ngspice": int(match[1]),
            "transistor_gates": gates, "cases": rows,
        }
    args.report.write_text(json.dumps(report, indent=2) + "\n")
