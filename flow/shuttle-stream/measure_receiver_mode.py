"""Measure the register-driven oscillator receiver and loaded divider clock tree on the placed bank.

The ``divider_*`` report fields count transitions of one bench toggle flip-flop (XINV
feeds the inverted output back to D; the placed tree supplies twelve flip-flop loads,
one on ``d`` and eleven on zero, all reset by the bench reset). They are not the
``cryo_char_ctrl`` divider, whose ``armed[1]`` release and counter are not simulated.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace

from assemble import digest
from check_receiver_mode import CODES

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "sim/readout"))
import ring_clock
import routed_ring

LOGIC_V = 3.3
VRO_V = 1.8


def receiver_cards(pdk):
    """Passive model sections; the MOS corner is the deck's own `.lib` line."""
    model = pdk / "libs.tech/ngspice/sm141064.ngspice"
    return [f'.lib "{model}" {kind}_typical' for kind in ("diode", "res", "moscap")]


# The carrier places the isolated-return bank. Its recorded mask adds the
# substrate guard contact vsub to the 21 pins of the bank schematic.
RECORD = HERE.parents[1] / "design/ro-isolation/return-trial/bank"
REFERENCE = HERE.parents[1] / "design/bank/ro_bank.spice"


def placed_bank(output):
    """Write the recorded mask of the placed bank and return its digest."""
    mask = gzip.decompress((RECORD / "ro_bank.gds.gz").read_bytes())
    found = hashlib.sha256(mask).hexdigest()
    if found != json.loads((RECORD / "evidence.json").read_text())["gds_sha256"]:
        raise ValueError("The oscillator bank mask differs from its record")
    output.write_bytes(mask)
    return found


def extract_bank(mask, output, pdk, engine, *, receiver_parasitics_only=False):
    header = next(
        line
        for line in REFERENCE.read_text().splitlines()
        if line.lower().startswith(".subckt ro_bank ")
    )
    cmd = [
        engine,
        "extract",
        str(mask),
        "--deck",
        "gf180mcu",
        "--top",
        "ro_bank",
        "--pdk",
        "gf180mcuD",
        "--pdk-root",
        str(pdk.parent),
        "--deck-option",
        "metal_top=11K",
        "--pins",
        ",".join([*header.split()[2:], "vsub"]),
        "--parasitics",
        "--critical-net",
        "read",
        "--critical-net",
        "read_b",
        "--distributed-rc",
        "-o",
        str(output),
        "--format",
        "json",
    ]
    if receiver_parasitics_only:
        cmd += ["--parasitics-net", "read", "--parasitics-net", "read_b"]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)


NOMINAL = ("low", "high", "bare", "stopped")
CONTROLS = ("stopped", "feedback_stalled")


def bank_cards(pex, state):
    """Trace the selected pass transistor and enable NAND in the flat extraction."""
    # Follow the output pull-down through the shifter's input inverter to the
    # pass device. Device numbers and anonymous node names can change on extraction.
    devices = [line.split() for line in pex.splitlines() if line.startswith("X")]

    # KLayout connects each device-terminal node to its named net through a
    # series resistor. Follow these connections to identify the transistor on
    # the selected branch while preserving its actual diffusion terminal.
    hubs = {
        terminal: net
        for terminal, net in re.findall(r"^R\S+ (\S+) (\S+) ", pex, re.M)
        if terminal.startswith(net + "__t")
    }

    def hub(node):
        return hubs.get(node, node)

    def transistor(drain=None, gate=None, source=None, model="nfet_06v0"):
        found = [
            d
            for d in devices
            if d[5] == model
            and all(
                value is None or value == hub(node)
                for value, node in zip((drain, gate, source), d[1:4])
            )
        ]
        if len(found) != 1:
            raise ValueError(f"Expected one {model} for {drain}, {gate}, {source}")
        return found[0]

    shifter_gate = hub(transistor(drain="ro_clk_482", source="vss")[2])
    receiver = hub(transistor(drain=shifter_gate, source="vss", model="nfet_03v3")[2])
    switch = transistor(source=receiver, model="nfet_03v3")
    if not re.fullmatch(r"read(?:__t\d+)?", switch[2]):
        raise ValueError("Selected pass transistor must be gated by read")
    if switch[1] not in hubs:
        raise ValueError("Expected extracted oscillator output resistance on the selected ring")
    raw = hubs[switch[1]]
    if state == "bare":
        # Disconnect only the raw-side diffusion of the selected pass FET.
        # The same extracted oscillator, shifters and idle loads remain powered.
        before = f"{switch[0]} {switch[1]} "
        if pex.count("\n" + before) != 1:
            raise ValueError("Ambiguous selected receiver connection")
        pex = pex.replace("\n" + before, f"\n{switch[0]} vss ")
    probes = [
        f"Eraw observed_raw vss {raw} vss 1",
        f"Erx observed_rx vss {receiver} vss 1",
    ]
    if state == "feedback_stalled":
        stack = hub(transistor(gate="en_482", source="vss")[1])
        feedback = hub(transistor(source=stack)[2])
        probes.append(f"Vfault {feedback} vss 0.9")
    return pex.replace(".ENDS ro_bank", "\n".join(probes) + "\n.ENDS ro_bank")


def bank_deck(state, pex, cards, pdk):
    pins = re.search(r"^\.SUBCKT ro_bank ([^\n]+(?:\n\+ [^\n]+)*)", pex, re.M)
    nodes = {f"en_{code}": "en" if code == 482 else "0" for code in CODES}
    nodes.update({f"ro_clk_{code}": f"clk{code}" for code in CODES})
    nodes.update(read="read", read_b="readb", vprog="vc", vro="vv", vss="0", vsub="0")
    ports = pins[1].replace("\n+ ", " ").split() if pins else []
    if len(ports) != 22 or set(ports) != nodes.keys():
        raise ValueError("Expected all 22 isolated-return bank ports")
    lib = routed_ring.LIBRARY
    load, tree = routed_ring.tree(0, "clk482")
    enable = "0" if state == "stopped" else f"PWL(0 0 10n 0 10.2n {LOGIC_V})"
    lines = [
        "Placed oscillator bank with ideal local and substrate returns",
        f'.include "{pdk}/libs.tech/ngspice/design.ngspice"',
        f'.lib "{pdk}/libs.tech/ngspice/sm141064.ngspice" typical',
        f'.include "{pdk}/{ring_clock.cell_path(lib)}"',
        ".param sw_stat_global=0",
        ".temp 25",
        f"VRO vv 0 {VRO_V}",
        f"VCTRL vc 0 {LOGIC_V}",
        # The select-register bit drives read as a logic input; one
        # controller-powered inverter makes the complement.
        f"VREAD read 0 {LOGIC_V if state == 'high' else 0}",
        f"XCOMP read readb vc vc 0 0 {lib}__inv_1",
        f"VEN en 0 {enable}",
        f"VRST rst 0 PWL(0 0 4n 0 4.1n {LOGIC_V})",
        cards,
        bank_cards(pex, state),
        "Xbank " + " ".join(nodes[p] for p in ports) + " ro_bank",
        f"XINV q d vc vc 0 0 {lib}__inv_1",
        *tree,
        f"CL clk482 0 {load}f",
    ]
    for port, code in enumerate(CODES[1:], 1):
        load, _ = routed_ring.tree(port)
        lines.append(f"Cidle{code} clk{code} 0 {load}f")
    vectors = "v(xbank.observed_raw) v(q) i(VRO) v(clk482) v(xbank.observed_rx) v(read) v(readb)"
    lines += [
        ".control",
        "set num_threads=1",
        "set wr_singlescale",
        "set numdgt=10",
        "save " + vectors,
        "tran 0.05n 500n",
        "wrdata wave.dat " + vectors,
        "quit",
        ".endc",
        ".end",
    ]
    return "\n".join(lines) + "\n"


def run(state, pex, cards, pdk, engine):
    deck = bank_deck(state, pex, cards, pdk)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "bench.cir").write_text(deck)
        sim = subprocess.run(
            [engine, "-b", "bench.cir"], cwd=work, capture_output=True, text=True
        )
        output = work / "wave.dat"
        if sim.returncode or not output.is_file():
            raise ValueError(sim.stderr[-2000:] + sim.stdout[-1500:])
        rows = [
            tuple(map(float, line.split())) for line in output.read_text().splitlines()
        ]
    if (
        not rows
        or rows[-1][0] < 500e-9 * 0.99999
        or any(len(row) != 8 or not all(map(math.isfinite, row)) for row in rows)
        or any(a[0] >= b[0] for a, b in zip(rows, rows[1:]))
    ):
        raise ValueError("Invalid placed-bank transient")
    levels = {
        pin: [min(vals), max(vals)]
        for pin, vals in zip(("read", "read_b"), list(zip(*rows))[6:])
    }
    for pin, (lo, hi) in levels.items():
        high = (state == "high") != (pin == "read_b")
        if (high and lo < 0.9 * LOGIC_V) or (not high and hi > 0.1 * LOGIC_V):
            raise ValueError(f"Unexpected {pin} level in {state} mode")
    waveform = [(row[0], -1e6 * row[3]) for row in rows]
    if state in {"stopped", "feedback_stalled"}:
        tail = [row[1] for row in rows if row[0] > 250e-9]
        if rows[-1][0] < 500e-9 or max(tail) - min(tail) > 0.01:
            raise ValueError(
                "Expected a complete quiet waveform from the stopped or faulted ring"
            )
        transitions = ring_clock.crossings(rows, 2, LOGIC_V / 2, False)
        count = sum(250e-9 <= t < 500e-9 for t in transitions)
        if count:
            raise ValueError(f"Unexpected divider activity in {state} control")
        return {
            "divider_transitions": count,
            "average_vro_current_ua": -ring_clock.mean_current_ua(
                rows, 3, 250e-9, 500e-9
            ),
            "raw_min_v": min(tail),
            "raw_max_v": max(tail),
        }, waveform
    args = SimpleNamespace(
        voltage=VRO_V, logic_supply=LOGIC_V, duration_ns=500, disabled=False
    )
    result = ring_clock.measure([r[:4] for r in rows], args)
    rising = [t for t in ring_clock.crossings(rows, 1, VRO_V / 2, True) if t > 10.2e-9]
    toggles = ring_clock.crossings(rows, 2, LOGIC_V / 2, False)
    count = sum(rising[1] <= t < rising[-1] for t in toggles)
    expected = result["capture_windows"] if state == "high" else 0
    if count != expected or result["windows_with_one_toggle"] != expected:
        raise ValueError(f"Unexpected divider activity in {state} mode")
    window = [r for r in rows if rising[1] <= r[0] <= rising[-1]]
    result.update(
        divider_transitions=count,
        control_extrema_v=levels,
        translated_low_v=min(r[4] for r in window),
        translated_high_v=max(r[4] for r in window),
        rx_min=min(r[5] for r in window),
        rx_max=max(r[5] for r in window),
    )
    return result, waveform


def bench_arguments(parser):
    parser.add_argument("report", type=Path)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--klt", default="klt")
    parser.add_argument("--workers", type=int, default=2, help="parallel simulations")


def measure_states(args, states):
    version = subprocess.check_output([args.ngspice, "--version"], text=True)
    match = re.search(r"ngspice-(46|47) ", version)
    if not match:
        raise ValueError("Use ngspice 46 or 47 for the GF180 models")
    pdk = args.pdk.resolve()
    cards = "\n".join(receiver_cards(pdk))
    with tempfile.TemporaryDirectory() as tmp:
        mask, netlist = (Path(tmp) / n for n in ("ro_bank.gds", "bank.pex.spi"))
        bank_digest = placed_bank(mask)
        extract_bank(mask, netlist, pdk, args.klt)
        netlist_digest = digest(netlist)
        pex = netlist.read_text()
    with ThreadPoolExecutor(max_workers=min(len(states), args.workers)) as pool:
        runs = dict(
            zip(
                states,
                pool.map(lambda s: run(s, pex, cards, pdk, args.ngspice), states),
            )
        )
    common = {
        "source_bank_sha256": digest(REFERENCE),
        "bank_gds_sha256": bank_digest,
        "bank_pex_sha256": netlist_digest,
        "mos_model_sha256": digest(pdk / "libs.tech/ngspice/sm141064.ngspice"),
        "inverter_model_sha256": digest(pdk / ring_clock.cell_path(routed_ring.LIBRARY)),
        "read_drive": "ideal logic source at the bank terminal read; read_b from a "
        "controller-supply 7-track inv_1 at the bank terminal",
        "family": "7T",
        "selected_code": 482,
        "idle_rings": 7,
        "process": "typical",
        "temperature_c": 25,
        "logic_v": LOGIC_V,
        "vro_v": VRO_V,
        "enable_high_v": LOGIC_V,
        "step_ns": 0.05,
        "duration_ns": 500,
        "ngspice": int(match[1]),
    }

    return common, runs


def nominal_report(common, points):
    return {
        **common,
        "states": {s: points[s] for s in NOMINAL},
        "low_minus_stopped_ua": points["low"]["average_vro_current_ua"]
        - points["stopped"]["average_vro_current_ua"],
        "low_minus_bare_ua": points["low"]["average_vro_current_ua"]
        - points["bare"]["average_vro_current_ua"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    bench_arguments(parser)
    args = parser.parse_args()
    common, runs = measure_states(args, NOMINAL)
    report = nominal_report(common, {s: point for s, (point, _) in runs.items()})
    args.report.write_text(json.dumps(report, indent=2) + "\n")
