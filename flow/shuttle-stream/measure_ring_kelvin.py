"""Inject a known current across the disabled oscillator bank at each Kelvin address."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import tempfile

from assemble import digest, stream
from check_ring_return import BUSES, CODES, extract_selectors
from integrate_ring_return import BANK
from layout.selection import route, switch_banks


def pins(path, name):
    lines = re.sub(r"\n\+\s*", " ", path.read_text())
    return re.search(rf"(?im)^\.subckt {name} (.+)$", lines)[1].split()


def instance(directory, name, signals):
    path = directory / (name + ".spi")
    actual = pins(path, name)
    return [f'.include "{path}"', "X" + name + " " + " ".join(signals(pin) for pin in actual) + " " + name]


def bank_pin(pin):
    if pin in ("vro", "vss"):
        return "local_" + pin
    if pin in ("vprog", "read_b"):
        return "vc"
    if pin in ("read", "vsub") or pin.startswith("en_"):
        return "0"
    if pin.startswith("ro_clk_"):
        return pin
    raise ValueError(f"Unrecognized oscillator pin {pin}")


def selector_pin(bank, code, pin, *, sequenced=False):
    if pin in BUSES:
        return pin
    if pin in ("vdd", "vss"):
        return "vc" if pin == "vdd" else "0"
    member = re.fullmatch(r"men(_b)?(\d+)", pin)
    if member or pin in ("ben", "ben_b"):
        selected = bank == code // 16 and (member is None or int(member[2]) == code % 16)
        inverted = "_b" in pin
        if selected and sequenced:
            return "selection_b" if inverted else "selection"
        return "vc" if selected != inverted else "0"
    socket = re.fullmatch(r"F([12])_(\d+)", pin)
    if socket and int(socket[2]) in CODES:
        return "local_vro" if socket[1] == "1" else "local_vss"
    return f"unused_{bank}_{pin}"


def measure(case, *, work, pdk, executable):
    mode, code = case
    sequenced = mode == "select_then_bias"
    output = work / (mode + ("-direct" if code is None else f"-{code}"))
    output.mkdir()
    sim = pdk / "libs.tech/ngspice"
    bias = "2u 0 2.2u 1.4" if sequenced else "200n 1.4"
    deck = ["Disabled CryoChar Kelvin current-injection control",
            f'.include "{sim}/design.ngspice"', f'.lib "{sim}/sm141064.ngspice" typical',
            ".param sw_stat_global=0", ".temp 25", f"Vfixture F1 0 PWL(0 0 {bias})",
            "Vreturn F2 0 0", "Vlogic vc 0 PWL(0 0 200n 3.3)", "Rsense1 S1 0 1e12",
            "Rsense2 S2 0 1e12",
            "Ical local_vro local_vss PWL(0 0 6u 0 6.05u 1u 12u 1u 12.05u -1u 18u -1u)",
            *instance(work, BANK, bank_pin)]
    if sequenced and code is not None:
        deck.extend(["Vsel selection 0 PWL(0 0 1u 0 1.05u 3.3)",
                     "Bselb selection_b 0 V=V(vc)-V(selection)"])
    if code is None:
        deck.extend(["Vdirect1 F1 local_vro 0", "Vdirect2 local_vss F2 0",
                     "VdirectS1 S1 local_vro 0", "VdirectS2 S2 local_vss 0"])
    else:
        for bank in sorted({address // 16 for address in CODES}):
            deck.extend(instance(work, f"sw_bank_{bank}", partial(selector_pin, bank, code, sequenced=sequenced)))
    vectors = "i(Vfixture) i(Vreturn) i(Vlogic) v(S1) v(local_vro) v(S2) v(local_vss)"
    deck.extend(["Cbound_vro local_vro 0 50f", "Cbound_vss local_vss 0 50f",
                 ".options method=gear num_threads=1", ".control", "set wr_singlescale",
                 "set numdgt=14", "save " + vectors, "tran 25n 18u 0 60n uic",
                 "wrdata measurement.dat " + vectors, "quit", ".endc", ".end"])
    (output / "check.cir").write_text("\n".join(deck) + "\n")
    with (output / "ngspice.log").open("w") as log:
        subprocess.run([executable, "-b", "check.cir"], cwd=output, stdout=log,
                       stderr=subprocess.STDOUT, check=True)
    rows = [list(map(float, row.split())) for row in (output / "measurement.dat").read_text().splitlines()]
    phases = []
    for start, stimulus in [(5.3, 0), (11.3, 1e-6), (17.3, -1e-6)]:
        window = [row for row in rows if start * 1e-6 <= row[0] <= (start + 0.6) * 1e-6]
        if len(window) < 5 or any(len(row) != 8 for row in window):
            raise ValueError(f"Incomplete settling window for {code} at {start} µs")
        f1, f2, logic, s1, vhi, s2, vlo = (median(row[i] for row in window) for i in range(1, 8))
        phases.append({"injected_a": stimulus, "force_high_a": -f1, "force_return_a": f2,
                       "logic_supply_a": -logic,
                       "dut_voltage_v": vhi - vlo, "sense_high_error_v": s1 - vhi,
                       "sense_return_error_v": s2 - vlo,
                       "force_high_span_a": max(row[1] for row in window) - min(row[1] for row in window)})
    return phases


def extract_bank_and_selectors(gds, pdk, work):
    layout = stream(gds)
    extract_selectors(layout, work, pdk)
    view = work / "bank.gds"
    opts = route.options()
    cell = layout.cell(BANK)
    opts.select_cell(cell.cell_index())
    layout.write(str(view), opts)
    reference = [*(f"en_{code}" for code in CODES), *(f"ro_clk_{code}" for code in CODES),
                 "read", "read_b", "vro", "vss", "vsub", "vprog"]
    result = switch_banks.extract(view, BANK, reference, work / (BANK + ".spi"), pdk)
    if len(result["devices"]) != 2400:
        raise ValueError("Expected the full extracted oscillator and shifter bank")


def run(gds, pdk, work, executable, workers):
    extract_bank_and_selectors(gds, pdk, work)
    modes = ("simultaneous_ramp", "select_then_bias")
    cases = [(mode, code) for mode in modes for code in (None, *CODES)]
    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(partial(measure, work=work, pdk=pdk, executable=executable), cases))
    runs = dict(zip(cases, results))
    startup = {mode: {"direct": runs[mode, None],
                      "selected": {code: runs[mode, code] for code in CODES}} for mode in modes}
    return {"carrier_sha256": digest(gds), "process": "typical", "temperature_c": 25,
            "fixture_v": 1.4, "logic_v": 3.3, "dwell_us": 6, "sense_input_ohm": 1e12,
            "assumed_terminal_capacitance_f": 50e-15, "ro_en": 0, "read": 0,
            "startup": startup}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gds", type=Path)
    parser.add_argument("pdk", type=Path)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch:
        report = run(args.gds.resolve(), args.pdk.resolve(), Path(scratch), args.ngspice, args.workers)
    print(json.dumps(report, indent=2))
