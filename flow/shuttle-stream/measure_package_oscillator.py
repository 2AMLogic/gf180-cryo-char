"""Measure the active oscillator through the physical selectors, package receiver and divider."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile

from assemble import digest
from integrate_ring_return import BANK
from measure_receiver_mode import HERE, measure, receiver_cards
from measure_ring_kelvin import CODES, bank_pin, extract_bank_and_selectors, instance, selector_pin

LOGIC = 3.3
SPEF = HERE / "device-carrier/receiver.spef"


def active_pin(code, pin):
    return {f"en_{code}": "en", "read": "read", "read_b": "readb",
            "vprog": "vprog_bank"}.get(pin, bank_pin(pin))


def run_case(case, *, work, pdk, executable, cards):
    code, mode = case
    directory = work / f"{code}-{mode}"
    directory.mkdir()
    library = measure.routed_ring.LIBRARY
    bank = (work / (BANK + ".spi")).read_text()
    # The feedback node connects the enable-controlled PFET to the NAND output.
    raw, = re.findall(rf"(?m)^X\S+ (n\d+) en_{code} vro vro pfet_\w+", bank)
    deck = ["CryoChar Kelvin-selected oscillator and divider",
            f'.include "{pdk}/libs.tech/ngspice/design.ngspice"',
            f'.lib "{pdk}/libs.tech/ngspice/sm141064.ngspice" typical',
            f'.include "{pdk / measure.ring_clock.cell_path(library)}"',
            ".param sw_stat_global=0", ".temp 25", ".options method=gear num_threads=1",
            "Vlogic vc 0 PWL(0 0 200n 3.3)", "Vdomain vc vprog_bank 0",
            "Vsel selection 0 PWL(0 0 1u 0 1.05u 3.3)",
            "Bselb selection_b 0 V=V(vc)-V(selection)",
            "Vfixture F1 0 PWL(0 0 2u 0 2.2u 1.4)", "Vreturn F2 0 0",
            "Rsense1 S1 0 1e12", "Rsense2 S2 0 1e12",
            "Cbound1 local_vro 0 50f", "Cbound2 local_vss 0 50f",
            "VEN en 0 PWL(0 0 6.5u 0 6.502u 3.3)",
            "Vreset rst 0 PWL(0 0 5.9u 0 6u 3.3)",
            *instance(work, BANK, partial(active_pin, code)), cards]
    for selector in sorted({address // 16 for address in CODES}):
        deck.extend(instance(work, f"sw_bank_{selector}",
                             partial(selector_pin, selector, code, sequenced=True)))
    for port, address in enumerate(CODES):
        cap_ff, tree = measure.routed_ring.tree(port, f"ro_clk_{address}")
        deck.append(f"Cclk{address} ro_clk_{address} 0 {cap_ff}f")
        if code == address:
            deck.extend([*tree, f"Xfeedback q d vc vc 0 0 {library}__inv_1"])
    if mode == "high":
        deck.extend(["Vrequest request 0 PWL(0 0 5u 0 5.005u 3.3)",
                     "Sdriver pkg vc request 0 fixture_driver",
                     ".model fixture_driver SW(Ron=10 Roff=1e15 Vt=1.65 Vh=0.05)"])
    vectors = (f"i(Vfixture) i(Vreturn) v(S1) v(S2) v(local_vro) v(local_vss) "
               f"v(ro_clk_{code}) v(x{BANK}.{raw}) v(pkg) v(read) v(readb) v(q) i(Vdomain)")
    deck.extend([".control", "set numdgt=13", "set wr_singlescale", "save " + vectors,
                 "tran 2n 9u 0 2n uic", "wrdata wave.dat " + vectors, "quit", ".endc", ".end"])
    (directory / "bench.cir").write_text("\n".join(deck) + "\n")
    with (directory / "ngspice.log").open("w") as log:
        subprocess.run([executable, "-b", "bench.cir"], cwd=directory, stdout=log,
                       stderr=subprocess.STDOUT, check=True)
    wave = directory / "wave.dat"
    if not wave.exists():
        raise ValueError(f"Missing transient for {code} {mode}: {(directory/'ngspice.log').read_text()[-500:]}")
    return reduce_wave([list(map(float, row.split())) for row in wave.read_text().splitlines()], mode)


def reduce_wave(rows, mode):
    if (not rows or rows[-1][0] < 8.999e-6 or any(len(r) != 14 or not all(map(math.isfinite, r))
            for r in rows) or any(b[0] <= a[0] for a, b in zip(rows, rows[1:]))):
        raise ValueError("Invalid transient samples")
    tail = [r for r in rows if r[0] >= 7.5e-6]
    for col in (9, 10, 11):
        high = (mode == "high") != (col == 11)
        if any((r[col] < 0.9 * LOGIC if high else r[col] > 0.1 * LOGIC) for r in tail):
            raise ValueError("Package or complementary receiver levels disagree with mode")
    crossings = measure.ring_clock.crossings
    # Refer the internal NAND output to the instantaneous differential DUT supply.
    edges = crossings([(r[0], r[8] - (r[5] + r[6]) / 2) for r in tail], 1, 0, True)
    if len(edges) < 4:
        raise ValueError("Insufficient complete oscillator cycles")
    clk = crossings(tail, 7, LOGIC / 2, True)
    toggle = crossings(tail, 12, LOGIC / 2, False)
    captures = [sum(a <= edge < b for edge in toggle) for a, b in zip(clk, clk[1:])]
    translated = [r[7] for r in tail]
    if mode == "high":
        if min(translated) > 0.1 * LOGIC or max(translated) < 0.9 * LOGIC:
            raise ValueError("Frequency mode did not produce a full logic swing")
        if abs(len(clk) - len(edges)) > 1 or len(captures) < 2 or any(n != 1 for n in captures):
            raise ValueError("Translated clock or first divider stage missed an edge")
    elif clk or toggle or max(translated) > 0.1 * LOGIC:
        raise ValueError("Released mode did not isolate the translated clock")

    first, last = edges[0], edges[-1]

    def mean(column):
        return measure.ring_clock.mean_current_ua(rows, column, first, last) * 1e-6

    return {"cycles": len(edges) - 1, "frequency_hz": (len(edges) - 1) / (last - first),
            "dut_bias_v": mean(5) - mean(6), "kelvin_bias_v": mean(3) - mean(4),
            "force_high_a": -mean(1), "force_return_a": mean(2), "bank_vprog_a": mean(13),
            "raw_swing_v": [min(r[8] for r in tail), max(r[8] for r in tail)],
            "translated_swing_v": [min(r[7] for r in tail), max(r[7] for r in tail)],
            "divider_toggles": len(toggle), "clock_periods_with_one_toggle": captures.count(1)}


def run(gds, reference, pdk, spef, work, engine, workers):
    if "ngspice-46 " not in subprocess.check_output([engine, "--version"], text=True):
        raise ValueError("Use ngspice 46 for the foundry I/O pad")
    extract_bank_and_selectors(gds, pdk, work)
    path = work / (BANK + ".spi")
    # ngspice treats dollar signs in exported internal node names specially in vectors.
    bank = path.read_text()
    if re.search(r"\bn\d+\b", bank, re.I):
        raise ValueError("Internal node rename would be ambiguous")
    path.write_text(re.sub(r"\\\$(\d+)", r"n\1", bank))
    cards = receiver_cards(pdk, reference, spef)
    cases = [(code, mode) for code in (482, 994) for mode in ("released", "high")]
    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(partial(run_case, work=work, pdk=pdk, executable=engine, cards=cards), cases))
    return {"carrier_sha256": digest(gds), "reference_sha256": digest(reference),
            "receiver_spef_sha256": digest(spef), "ngspice": 46, "temperature_c": 25,
            "corner": "typical", "logic_v": LOGIC, "fixture_v": 1.4, "sense_ohm": 1e12,
            "terminal_load_f": 50e-15, "divider_registers_on_selected_tree": 12,
            "cases": {f"{code}-{mode}": data for (code, mode), data in zip(cases, results, strict=True)}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gds", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("pdk", type=Path)
    parser.add_argument("--spef", type=Path, default=SPEF)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        result = run(args.gds.resolve(), args.reference.resolve(), args.pdk.resolve(), args.spef,
                     Path(tmp), args.ngspice, args.workers)
    print(json.dumps(result, indent=2))
