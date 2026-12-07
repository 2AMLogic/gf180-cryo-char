"""Inject a known current across the disabled oscillator bank at each Kelvin address."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
from pathlib import Path
import re
import resource
import signal
from statistics import median
import subprocess
import tempfile

import specimen_banks
from assemble import digest, stream
from check_ring_return import BANK, BUSES, CODES, cut, extract_selectors
from layout.selection import switch_banks

RECORD = Path(__file__).resolve().parents[2] / "design/ro-isolation/return-trial/bank/evidence.json"
NGSPICE = "ngspice-47"
CPU_SECONDS = 3600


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
        # The decoder routes each member enable (and its complement) as one net to the same
        # pin of every selector bank, so both banks see the addressed member's level. Only the
        # bank enable is per bank.
        selected = bank == code // 16 if member is None else int(member[2]) == code % 16
        inverted = "_b" in pin
        if selected and sequenced:
            return "selection_b" if inverted else "selection"
        return "vc" if selected != inverted else "0"
    socket = re.fullmatch(r"F([12])_(\d+)", pin)
    if socket and int(socket[2]) in CODES:
        return "local_vro" if socket[1] == "1" else "local_vss"
    return f"unused_{bank}_{pin}"


def measure(case, *, work, pdk, executable):
    """Simulate one case. Returns its three settled phases, or None and the simulator's reason.

    The simulator runs on one thread and is cut off at `CPU_SECONDS` of CPU time, a
    budget that measures its work and not the host's speed or load."""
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
                 "set numdgt=14", "set num_threads=1", "save " + vectors, "tran 25n 18u 0 60n uic",
                 "wrdata measurement.dat " + vectors, "quit", ".endc", ".end"])
    (output / "check.cir").write_text("\n".join(deck) + "\n")
    with (output / "ngspice.log").open("w") as log:
        proc = subprocess.run([executable, "-b", "check.cir"], cwd=output, stdout=log,
                              stderr=subprocess.STDOUT, preexec_fn=lambda: resource.setrlimit(
                                  resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS + 1)))
    log = (output / "ngspice.log").read_text()
    if proc.returncode in (-signal.SIGXCPU, -signal.SIGKILL):
        return None, f"unfinished after {CPU_SECONDS} CPU-seconds"
    if proc.returncode != 0:
        raise ValueError(f"ngspice ended with status {proc.returncode} for {code}")
    if "tran simulation(s) aborted" in log:
        cause = re.search(r"doAnalyses: TRAN: *(.*)", log)
        return None, "tran aborted: " + (cause[1].strip() if cause else "no cause recorded")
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
    return phases, None


def check_bodies(devices):
    """Refuse an extraction that moves a transistor body off its recorded rail.

    An extractor without the mixed-oxide body rule puts the NFETs of the
    isolated rings on the substrate guard, which hides the local return."""
    found = Counter(f'{d["class"]}_{d["nets"]["b"]}' for d in devices)
    recorded = Counter()
    for counts in json.loads(RECORD.read_text())["body_connections"].values():
        recorded.update(counts)
    if found != recorded:
        raise ValueError(f"Extracted bank bodies {dict(sorted(found.items()))} differ from "
                         f"the bank record {dict(sorted(recorded.items()))}")


def accept(selected):
    """Require the Kelvin reading the fixture relies on at every address."""
    if set(map(int, selected)) != set(CODES):
        raise ValueError("Expected all eight oscillator addresses")
    for code, rows in sorted(selected.items(), key=lambda item: int(item[0])):
        if rows is None:
            raise ValueError(f"Address {code} did not settle")
        if [r["injected_a"] for r in rows] != [0, 1e-6, -1e-6]:
            raise ValueError(f"Address {code} lacks the 0, +1 and -1 µA phases")
        bias = rows[0]["dut_voltage_v"]
        if abs(bias - 1.4) > 60e-6:
            raise ValueError(f"Address {code} settles at {bias:.5f} V, not the 1.4 V fixture bias")
        for r in rows:
            for pin in ("force_high_a", "force_return_a"):
                error = r[pin] - rows[0][pin] - r["injected_a"]
                if abs(error) > 0.11e-9:
                    raise ValueError(f"Address {code} {pin} misses the injected current by {error:.3e} A")
            for pin in ("sense_high_error_v", "sense_return_error_v"):
                if abs(r[pin]) > 0.16e-6:
                    raise ValueError(f"Address {code} {pin} is {r[pin]:.3e} V")


def placed_bank(layout):
    """Require the stream's oscillator bank to be the committed isolated mask, leads and contacts.

    The placement's own readback, `specimen_banks.check_placed`, compares the
    serialized view with the mask beside `RECORD`, whose digest that module
    checks, so a bench run on any stream names the bank revision it measured."""
    if layout.cell(BANK) is None:
        raise ValueError(f"The stream has no {BANK} cell")
    _, views, pins = specimen_banks.build_views()
    specimen_banks.check_placed(layout, BANK, views[BANK], pins[BANK])
    return json.loads(RECORD.read_text())["gds_sha256"]


def run(gds, pdk, work, executable, workers):
    """Bench every case on one stream, naming the bank, the masters and the tools it used.

    A simulator other than `NGSPICE` is refused: the refused start-up order ends
    differently under another version."""
    version = re.search(r"ngspice-\d+", subprocess.check_output([executable, "--version"], text=True))[0]
    if version != NGSPICE:
        raise ValueError(f"The recorded start-up bench uses {NGSPICE}, not {version}")
    layout = stream(gds)
    bank = placed_bank(layout)
    _, selector_lvs = extract_selectors(layout, work, pdk)
    view = cut(layout, BANK, work / "bank.gds")
    reference = [*(f"en_{code}" for code in CODES), *(f"ro_clk_{code}" for code in CODES),
                 "read", "read_b", "vro", "vss", "vsub", "vprog"]
    result = switch_banks.extract(view, BANK, reference, work / (BANK + ".spi"), pdk)
    if len(result["devices"]) != 2400:
        raise ValueError("Expected the full extracted oscillator and shifter bank")
    check_bodies(result["devices"])
    modes = ("simultaneous_ramp", "select_then_bias")
    cases = [(mode, code) for mode in modes for code in (None, *CODES)]
    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(partial(measure, work=work, pdk=pdk, executable=executable), cases))
    runs = dict(zip(cases, results))
    startup = {}
    for mode in modes:
        direct, why = runs[mode, None]
        if why:
            raise ValueError(f"The direct connection did not settle: {why}")
        startup[mode] = {"direct": direct,
                         "selected": {code: runs[mode, code][0] for code in CODES},
                         "not_settled": {code: runs[mode, code][1] for code in CODES if runs[mode, code][1]}}
    return {"carrier_sha256": digest(gds), "bank_gds_sha256": bank, "selector_lvs": selector_lvs,
            "ngspice": NGSPICE,
            "klayout_tools": switch_banks.klt_version(),
            "simulator_cpu_limit_s": CPU_SECONDS,
            "selector_controls": "ideal complementary levels; member enables shared by both "
                                 "selector banks, bank enables per bank",
            "process": "typical", "temperature_c": 25,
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
