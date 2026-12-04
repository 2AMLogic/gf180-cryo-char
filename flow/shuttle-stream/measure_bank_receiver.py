"""Compare selected, stopped and paired bare-ring currents with all eight VRO branches."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import tempfile

from assemble import digest
from measure_receiver_mode import HERE, measure, receiver_cards

BANK = HERE.parents[1] / "design/bank/ro_bank.spice"
MODE = {"high": "read", "released": "isolated", "stopped": "isolated", "bare": "unloaded"}


def run(state, cards, pdk, engine):
    mode = MODE[state]
    point = (0, "typical", 25, 1.8, 3.3, mode, 0.05, 500)
    deck = measure.bench_deck(point, pdk)
    if state == "bare":
        # Keep the quiescent selected shifter and all seven idle branches in
        # the paired current reading. Only the active ring loses its receiver.
        deck = deck.replace("VSHIFTLO vv shlo 0", cards + "\nVSHIFTLO vv shlo 0")
    else:
        drive = "\nVIN pkg 0 3.3" if state == "high" else ""
        deck, count = re.subn(r"^VREAD .+\nXINVB .+$", lambda _: cards + drive, deck, flags=re.M)
        if count != 1:
            raise ValueError("Expected one ideal read source and inverter to replace")
    if state == "stopped":
        deck, count = re.subn(r"^VEN en 0 PWL\(.+\)$", "VEN en 0 0", deck, flags=re.M)
        if count != 1:
            raise ValueError("Missing active ring-enable source")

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
        load_ff, _ = measure.routed_ring.tree(index, "translated")
        extra.extend([
            f"Xidle{code} 0 gate{code} read readb vv 0 ro_{family}_read",
            f"Xsh{code} gate{code} clk{code} shlo shhi 0 efuse_ls",
            f"Cidle{code} clk{code} 0 {load_ff}f",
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
    if state == "stopped":
        tail = [row[1] for row in rows if row[0] > 250e-9]
        if rows[-1][0] < 500e-9 or max(tail) - min(tail) > 0.01:
            raise ValueError("The stopped-ring waveform is incomplete or oscillating")
        return {
            "average_vro_current_ua": -measure.ring_clock.mean_current_ua(rows, 3, 250e-9, 500e-9),
            "raw_min_v": min(tail), "raw_max_v": max(tail),
        }
    result = measure.reduce_waveform(rows, 1.8, 3.3, 500, mode)
    windows = result["capture_windows"]
    expected = windows if state == "high" else 0
    if not windows or result["windows_with_one_toggle"] != expected:
        raise ValueError(f"Unexpected divider activity in {state} mode")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--spef", type=Path, default=HERE / "device-carrier/receiver.spef")
    args = parser.parse_args()
    if "ngspice-46 " not in subprocess.check_output([args.ngspice, "--version"], text=True):
        raise ValueError("Use ngspice 46 for the GF180 pad model")
    pdk = args.pdk.resolve()
    cards = receiver_cards(pdk, args.reference, args.spef)
    states = ("released", "stopped", "bare", "high")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = dict(zip(states, pool.map(lambda state: run(state, cards, pdk, args.ngspice), states)))
    current = {key: result["average_vro_current_ua"] for key, result in results.items()}
    report = {
        "source_bank_sha256": digest(BANK), "reference_sha256": digest(args.reference),
        "spef_sha256": digest(args.spef), "selected_code": 482, "idle_rings": 7,
        "process": "typical", "temperature_c": 25, "logic_v": 3.3, "vro_v": 1.8,
        "step_ns": 0.05, "duration_ns": 500, "ngspice": 46, "states": results,
        "released_minus_stopped_ua": current["released"] - current["stopped"],
        "released_minus_paired_ua": current["released"] - current["bare"],
    }
    args.report.write_text(json.dumps(report, indent=2) + "\n")
