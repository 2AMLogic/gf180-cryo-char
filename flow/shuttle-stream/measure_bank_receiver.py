"""Compare selected, stopped and paired bare-ring currents with all eight VRO branches."""

import argparse
from bisect import bisect_right
import cmath
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile

from assemble import digest
from measure_receiver_mode import (
    HERE, LOGIC_V, VRO_V, carrier_deck, carrier_waveform, measure, receiver_cards,
)

BANK = HERE.parents[1] / "design/bank/ro_bank.spice"
MODE = {"high": "read", "released": "isolated", "stopped": "isolated", "feedback_stalled": "isolated", "bare": "unloaded"}


def force_feedback(deck):
    """Clamp the loop return at the second input of the extracted enable NAND."""
    path = HERE.parents[1] / "design/ro-isolation/ro_7t_read.pex.spice"
    core = path.read_text()
    # The two series NMOS transistors share one diffusion in the wafer cell.
    stack = re.search(r"^X\S+ (\S+) en__t\d+ vss__t\d+ \S+ nfet_06v0 ", core, re.M)
    if not stack:
        raise ValueError("Missing enable NAND stack")
    other = re.search(r"^X\S+ \S+ (\S+) " + re.escape(stack[1]) + r" \S+ nfet_06v0 ", core, re.M)
    if not other:
        raise ValueError("Missing NAND feedback transistor")
    hub, count = re.subn(r"__t\d+$", "", other[1])
    if not count or not any(line.startswith("R") and hub in line.split()[1:3]
                            for line in core.splitlines()):
        raise ValueError("Missing extracted loop-return hub")
    core = core.replace(".SUBCKT ro_7t_read ", ".SUBCKT forced_loop ")
    core = core.replace(".ENDS ro_7t_read", f"Vfault {hub} vss 0.9\n.ENDS forced_loop")
    selected = "XRING en rx read readb vv 0 ro_7t_read"
    if deck.count(selected) != 1 or core.count("Vfault ") != 1:
        raise ValueError("The fault must affect only the selected ring")
    return deck.replace(selected, core + "\n" + selected.replace("ro_7t_read", "forced_loop"))


def current_harmonics(rows, frequency_hz):
    """Peak AC current in three successive cycles, referenced to frequency mode."""
    samples = 1024
    times = [t for t, _ in rows]
    cycles = []
    for cycle in range(3):
        values = []
        for k in range(samples):
            t = 250e-9 + (cycle + k / samples) / frequency_hz
            i = bisect_right(times, t)
            if not 0 < i < len(times):
                raise ValueError("Current trace does not cover three reference cycles")
            t0, a = rows[i - 1]
            t1, b = rows[i]
            values.append(a + (b - a) * (t - t0) / (t1 - t0))
        mean = sum(values) / samples
        peaks = [
            abs(sum((v - mean) * cmath.exp(-2j * math.pi * h * k / samples)
                    for k, v in enumerate(values))) * 2 / samples
            for h in (1, 2)
        ]
        cycles.append(peaks)
    return cycles


def run(state, cards, pdk, engine):
    mode = MODE[state]
    point = (0, "typical", 25, VRO_V, LOGIC_V, mode, 0.05, 500)
    deck = carrier_deck(point, pdk)
    if state == "bare":
        # Keep the quiescent selected shifter and all seven idle branches in
        # the paired current reading. Only the active ring loses its receiver.
        deck = deck.replace("VSHIFTLO vv shlo 0", cards + "\nVSHIFTLO vv shlo 0")
    else:
        drive = f"\nVIN pkg 0 {LOGIC_V}" if state == "high" else ""
        deck, count = re.subn(r"^VREAD .+\nXINVB .+$", lambda _: cards + drive, deck, flags=re.M)
        if count != 1:
            raise ValueError("Expected one ideal read source and inverter to replace")
    if state == "stopped":
        deck, count = re.subn(r"^VEN en 0 PWL\(.+\)$", "VEN en 0 0", deck, flags=re.M)
        if count != 1:
            raise ValueError("Missing active ring-enable source")

    if state == "feedback_stalled":
        deck = force_feedback(deck)
    branches = re.findall(
        r"^Xcore_(\d+) en_\1 rx_\1 read read_b vro vss ro_(\d+t)_read$",
        BANK.read_text(), re.M,
    )
    if len(branches) != 8 or branches[0] != ("482", "7t"):
        raise ValueError("Expected eight ring branches and the 7T device at address 482")
    extra = []
    for family in sorted({family for _, family in branches[1:]}):
        subckt = HERE.parents[1] / f"design/ro-isolation/ro_{family}_read.pex.spice"
        include = f'.include "{subckt}"'
        if include not in deck:
            extra.append(include)
    for index, (code, family) in enumerate(branches[1:], start=1):
        load, _ = measure.routed_ring.tree(index, "translated")
        extra.extend([
            f"Xidle{code} 0 gate{code} read readb vv 0 ro_{family}_read",
            f"Xsh{code} gate{code} clk{code} shlo shhi 0 efuse_ls",
            f"Cidle{code} clk{code} 0 {load}f",
        ])
    deck = deck.replace(".options num_threads=1", "\n".join(extra) + "\n.options num_threads=1")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "bench.cir").write_text(deck)
        sim = subprocess.run([engine, "-b", "bench.cir"], cwd=work, capture_output=True, text=True)
        output = work / "wave.dat"
        if sim.returncode or not output.is_file():
            raise ValueError(sim.stderr[-2000:] + sim.stdout[-1500:])
        rows = [tuple(map(float, line.split())) for line in output.read_text().splitlines()]
    waveform = [(row[0], -1e6 * row[3]) for row in rows]
    if state in {"stopped", "feedback_stalled"}:
        tail = [row[1] for row in rows if row[0] > 250e-9]
        if rows[-1][0] < 500e-9 or max(tail) - min(tail) > 0.01:
            raise ValueError("Expected a complete quiet waveform from the stopped or faulted ring")
        transitions = measure.ring_clock.crossings(rows, 2, LOGIC_V / 2, False)
        count = sum(250e-9 <= t < 500e-9 for t in transitions)
        if count:
            raise ValueError(f"Unexpected divider activity in {state} control")
        return {
            "divider_transitions": count,
            "average_vro_current_ua": -measure.ring_clock.mean_current_ua(rows, 3, 250e-9, 500e-9),
            "raw_min_v": min(tail), "raw_max_v": max(tail),
        }, waveform
    return carrier_waveform(rows, mode), waveform


def write_reports(report, spectrum_path, measurements_path=None):
    spectrum_path.write_text(json.dumps(report, indent=2) + "\n")
    if measurements_path:
        summary = {key: value for key, value in report.items() if key != "current_spectrum"}
        summary["states"] = {
            state: point for state, point in report["states"].items()
            if state != "feedback_stalled"
        }
        measurements_path.write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--measurements-report", type=Path, help="also write the four-state current comparison")
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--spef", type=Path, default=HERE / "device-carrier/receiver.spef")
    args = parser.parse_args()
    if "ngspice-46 " not in subprocess.check_output([args.ngspice, "--version"], text=True):
        raise ValueError("Use ngspice 46 for the GF180 pad model")
    pdk = args.pdk.resolve()
    cards = receiver_cards(pdk, args.reference, args.spef)
    states = ("released", "stopped", "bare", "high", "feedback_stalled")
    with ThreadPoolExecutor(max_workers=2) as pool:
        runs = dict(zip(states, pool.map(lambda state: run(state, cards, pdk, args.ngspice), states)))
    results = {state: point for state, (point, _) in runs.items()}
    frequency = results["high"]["frequency_mhz"] * 1e6
    witness = {
        state: current_harmonics(runs[state][1], frequency)
        for state in ("released", "stopped", "feedback_stalled")
    }
    current = {key: result["average_vro_current_ua"] for key, result in results.items()}
    report = {
        "source_bank_sha256": digest(BANK), "reference_sha256": digest(args.reference),
        "spef_sha256": digest(args.spef), "selected_code": 482, "idle_rings": 7,
        "process": "typical", "temperature_c": 25, "logic_v": LOGIC_V, "vro_v": VRO_V,
        "enable_high_v": LOGIC_V, "step_ns": 0.05, "duration_ns": 500, "ngspice": 46, "states": results,
        "current_spectrum": {
            "reference_hz": frequency, "start_ns": 250, "samples_per_cycle": 1024,
            "harmonics": [1, 2], "peak_ua_by_cycle": witness,
            "feedback_fault_v": 0.9,
        },
        "released_minus_stopped_ua": current["released"] - current["stopped"],
        "released_minus_paired_ua": current["released"] - current["bare"],
    }
    write_reports(report, args.report, args.measurements_report)
