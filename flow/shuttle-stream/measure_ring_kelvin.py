"""Inject a known current across the disabled oscillator bank at each Kelvin address.

The start-up bench closes the extracted selector gates with ideal complementary
levels. `--driven` selects an address with the as-built controller instead, through
the decoder stage's extracted wiring, and compares the switched currents with a
direct connection on the same deck."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import gzip
import json
from pathlib import Path
import re
import resource
import signal
from statistics import median
import subprocess
import tempfile

import driven_controls
import specimen_banks
from assemble import digest, stream
from check_ring_controls import STAGE
from check_ring_return import BANK, BUSES, CODES, cut, extract_selectors
from layout import klt
from layout.selection import switch_banks

RECORD = Path(__file__).resolve().parents[2] / "design/ro-isolation/return-trial/bank/evidence.json"
NGSPICE = "ngspice-47"
CPU_SECONDS = 3600
ALLOCATION = 100e-9
VECTOR = {"force_high": "i(Vfixture)", "force_return": "i(Vreturn)", "logic_supply": "i(Vlogic)",
          "s1": "v(S1)", "vro": "v(local_vro)", "s2": "v(S2)", "vss": "v(local_vss)"}
COLUMNS = {name: i + 1 for i, name in enumerate(VECTOR)}
# The selection sequence of spec/selection-readout.md: the logic rises with reset
# asserted and the address set, reset and MEAS_EN follow, then the clock runs.
SEQUENCE = {"reset_release_us": 0.5, "meas_en_us": 0.65, "first_clock_edge_us": 0.7,
            "clock_period_us": 0.1, "clock_high_us": 0.05, "clock_edges": 3, "edge_ns": 1}
WINDOWS = ((5.3, 0), (11.3, 1e-6), (17.3, -1e-6))
ICAL = "PWL(0 0 6u 0 6.05u 1u 12u 1u 12.05u -1u 18u -1u)"
# The driven bench holds each injection phase for 2 µs: with the controller in the
# deck the simulator's work per step is six times the start-up bench's.
DRIVEN_WINDOWS = ((3.3, 0), (5.3, 1e-6), (7.3, -1e-6))
DRIVEN_ICAL = "PWL(0 0 4u 0 4.05u 1u 6u 1u 6.05u -1u 8u -1u)"
DRIVEN_STOP = 8e-6
# The selection deck carries the controller and every selector gate, and runs with the
# KLU solver and a truncation error tolerance seven times the default; one selection
# repeats with the default and records the difference in the timings. The current
# injection deck holds the settled levels and keeps the start-up bench's options.
DRIVEN_OPTIONS = (".options method=gear num_threads=1 klu trtol=49 itl4=40",)
DEFAULT_OPTIONS = (".options method=gear num_threads=1 klu",)
STARTUP_OPTIONS = (".options method=gear num_threads=1",)
INJECTION_OPTIONS = DEFAULT_OPTIONS
SELECT_STOP = 1.2e-6
# A 2 µs phase leaves more settling residual than the start-up bench's 6 µs.
DRIVEN_TOLERANCE = 0.5e-9
FAULTS = (("bank_enable[30] opened at sw_bank_30.ben", "bank_enable[30]", ("sw_bank_30", "ben"), 482),
          ("member_enable[2] opened at sw_bank_30.men02", "member_enable[2]", ("sw_bank_30", "men02"), 482))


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


def driven_pin(terminals, bank, pin, *, direct=False):
    """A selector master's pin when the controller drives its control nets from the die wiring."""
    if pin in BUSES:
        return f"direct_{bank}_{pin}" if direct else pin
    if pin in ("vdd", "vss"):
        return "vc" if pin == "vdd" else "0"
    if re.fullmatch(r"ben(_b)?|men(_b)?\d+", pin):
        return terminals[f"sw_bank_{bank}", pin][0]
    return selector_pin(bank, 0, pin)


def control_pins(directory, master):
    """The bank and member enable pins of one extracted selector master."""
    return [pin for pin in pins(directory / (master + ".spi"), master) if re.fullmatch(r"ben(_b)?|men(_b)?\d+", pin)]


def driven_bank_pin(pin):
    """The oscillator bank's pins: the ring enables and clocks join the controller's ports."""
    port = re.fullmatch(r"(en|ro_clk)_(\d+)", pin)
    if port:
        index = CODES.index(int(port[2]))
        return f"re{index}" if port[1] == "en" else f"roc{index}"
    return bank_pin(pin)


def simulate(deck, output, executable, vectors, *, stop, code, step="60n"):
    """Run one deck. Returns its rows, the simulator's timings, or None and the simulator's reason.

    The simulator runs on one thread and is cut off at `CPU_SECONDS` of CPU time, a
    budget that measures its work and not the host's speed or load."""
    deck = [*deck, ".control", "set wr_singlescale", "set numdgt=14", "set num_threads=1",
            "save " + " ".join(vectors.values()), f"tran 25n {stop * 1e6:g}u 0 {step} uic",
            "wrdata measurement.dat " + " ".join(vectors.values()), "quit", ".endc", ".end"]
    # A finished run in `output` is read back rather than repeated.
    proc = None
    if (output / "ngspice.log").is_file():
        output.mkdir(exist_ok=True)
    else:
        output.mkdir()
        (output / "check.cir").write_text("\n".join(deck) + "\n")
        with (output / "ngspice.log").open("w") as log:
            proc = subprocess.run([executable, "-b", "check.cir"], cwd=output, stdout=log,
                                  stderr=subprocess.STDOUT, preexec_fn=lambda: resource.setrlimit(
                                      resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS + 1)))
    log = (output / "ngspice.log").read_text()
    if proc and proc.returncode in (-signal.SIGXCPU, -signal.SIGKILL):
        return None, None, f"unfinished after {CPU_SECONDS} CPU-seconds"
    if proc and proc.returncode != 0:
        raise ValueError(f"ngspice ended with status {proc.returncode} for {code}")
    if "tran simulation(s) aborted" in log:
        cause = re.search(r"doAnalyses: TRAN: *(.*)", log)
        return None, None, "tran aborted: " + (cause[1].strip() if cause else "no cause recorded")
    rows = [list(map(float, row.split())) for row in (output / "measurement.dat").read_text().splitlines()]
    return rows, {name: float(value) for name, value in re.findall(r"(?m)^(t_\w+)\s*=\s*(\S+)", log)}, None


def phases(rows, columns, code, *, watch=(), windows=WINDOWS):
    """The median reading of each settling window the deck reaches."""
    settled = []
    for start, stimulus in windows:
        window = [row for row in rows if start * 1e-6 <= row[0] <= (start + 0.6) * 1e-6]
        if len(window) < 5 or any(len(row) != len(columns) + 1 for row in window):
            raise ValueError(f"Incomplete settling window for {code} at {start} µs")
        read = {name: median(row[i] for row in window) for name, i in columns.items()}
        settled.append({"injected_a": stimulus, "force_high_a": -read["force_high"],
                        "force_return_a": read["force_return"], "logic_supply_a": -read["logic_supply"],
                        "dut_voltage_v": read["vro"] - read["vss"],
                        "sense_high_error_v": read["s1"] - read["vro"],
                        "sense_return_error_v": read["s2"] - read["vss"],
                        "force_high_span_a": max(row[columns["force_high"]] for row in window)
                        - min(row[columns["force_high"]] for row in window),
                        **({"levels_v": {name: read[name] for name in watch}} if watch else {})})
    return settled


def measure(case, *, work, pdk, executable):
    """Simulate one case. Returns its three settled phases, or None and the simulator's reason."""
    mode, code = case
    sequenced = mode == "select_then_bias"
    output = work / (mode + ("-direct" if code is None else f"-{code}"))
    sim = pdk / "libs.tech/ngspice"
    bias = "2u 0 2.2u 1.4" if sequenced else "200n 1.4"
    deck = ["Disabled CryoChar Kelvin current-injection control",
            f'.include "{sim}/design.ngspice"', f'.lib "{sim}/sm141064.ngspice" typical',
            ".param sw_stat_global=0", ".temp 25", f"Vfixture F1 0 PWL(0 0 {bias})",
            "Vreturn F2 0 0", "Vlogic vc 0 PWL(0 0 200n 3.3)", "Rsense1 S1 0 1e12",
            "Rsense2 S2 0 1e12",
            f"Ical local_vro local_vss {ICAL}",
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
    deck.extend(["Cbound_vro local_vro 0 50f", "Cbound_vss local_vss 0 50f",
                 ".options method=gear num_threads=1"])
    rows, _, reason = simulate(deck, output, executable, VECTOR, stop=18e-6, code=code)
    if reason:
        return None, reason
    return phases(rows, COLUMNS, code), None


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


def check_tracking(code, rows, tolerance=0.11e-9):
    """Require both force leads to follow the injected current and both sense inputs to rest.

    `tolerance` is the settled residual the deck leaves: the start-up bench's 6 µs phases
    stay within 0.11 nA, the driven bench's 2 µs phases within `DRIVEN_TOLERANCE`."""
    for r in rows:
        for pin in ("force_high_a", "force_return_a"):
            error = r[pin] - rows[0][pin] - r["injected_a"]
            if abs(error) > tolerance:
                raise ValueError(f"Address {code} {pin} misses the injected current by {error:.3e} A")
        for pin in ("sense_high_error_v", "sense_return_error_v"):
            if abs(r[pin]) > 0.16e-6:
                raise ValueError(f"Address {code} {pin} is {r[pin]:.3e} V")


def check_currents(code, rows, tolerance=0.11e-9):
    """The Kelvin reading the fixture relies on at one address."""
    if rows is None:
        raise ValueError(f"Address {code} did not settle")
    if [r["injected_a"] for r in rows] != [0, 1e-6, -1e-6]:
        raise ValueError(f"Address {code} lacks the 0, +1 and -1 µA phases")
    bias = rows[0]["dut_voltage_v"]
    if abs(bias - 1.4) > 60e-6:
        raise ValueError(f"Address {code} settles at {bias:.5f} V, not the 1.4 V fixture bias")
    check_tracking(code, rows, tolerance)


def accept(selected):
    """Require the Kelvin reading the fixture relies on at every address."""
    if set(map(int, selected)) != set(CODES):
        raise ValueError("Expected all eight oscillator addresses")
    for code, rows in sorted(selected.items(), key=lambda item: int(item[0])):
        check_currents(code, rows)


def check_levels(code, levels, logic_v=3.3):
    """Require the controller's selection to have reached both selector masters, and nothing else."""
    bank, member = divmod(int(code), 16)
    for master in driven_controls.MASTERS:
        here = master == f"sw_bank_{bank}"
        want = {"ben": here, "ben_b": not here, f"men{member:02d}": True, f"men_b{member:02d}": False}
        for pin, high in want.items():
            v = levels[f"{master}_{pin}"]
            if high and v < 0.9 * logic_v or not high and v > 0.1 * logic_v:
                raise ValueError(f"Address {code}: {master} {pin} at {v:.3f} V, not the "
                                 f"{'selected' if high else 'unselected'} level")
    if levels["ring_enable_sum"] > 0.1 * logic_v:
        raise ValueError(f"Address {code}: a ring enable is high")
    if levels["ready"] < 0.9 * logic_v:
        raise ValueError(f"Address {code}: READY stays low")


def compare(code, rows, direct):
    """The switched readings against the direct connection at the same fixture bias and load."""
    return [{"injected_a": switched["injected_a"],
             "return_difference_a": switched["force_return_a"] - plain["force_return_a"],
             "high_difference_a": switched["force_high_a"] - plain["force_high_a"],
             "sensed_vro_difference_v": switched["dut_voltage_v"] - plain["dut_voltage_v"],
             "sense_return_error_v": switched["sense_return_error_v"]}
            for switched, plain in zip(rows, direct)]


def check_allocation(code, comparison):
    """Require the switched and direct force currents to agree within the oscillator-current allocation."""
    for row in comparison:
        for pin in ("return_difference_a", "high_difference_a"):
            if abs(row[pin]) > ALLOCATION:
                raise ValueError(f"Address {code} {pin} is {row[pin]:.3e} A, over the "
                                 f"{ALLOCATION * 1e9:g} nA allocation")


def numerical_tolerance(selected, control):
    """How far the settled readings and the selection timings move under the simulator's controls.

    `control` is the selection of the first address on the default truncation error tolerance."""
    if control is None:
        raise ValueError("The default-tolerance selection did not finish")
    first = next(iter(selected.values()))["selection"]["timing_s"]
    return {"control": "the selection of the first address with the default truncation error tolerance",
            "timing_differences_s": {name: abs(value - control["timing_s"].get(name, value))
                                     for name, value in first.items()},
            "window_span_a": max(row["force_high_span_a"] for rows in selected.values() for row in rows["phases"]),
            "reversal_asymmetry_a": {
                pin: max(abs(rows["phases"][1][pin] + rows["phases"][2][pin] - 2 * rows["phases"][0][pin])
                         for rows in selected.values()) for pin in ("force_high_a", "force_return_a")}}


def accept_driven(selected):
    """Require every driven address to select, to read the injected current and to match the direct connection."""
    if set(map(int, selected)) != set(CODES):
        raise ValueError("Expected all eight oscillator addresses")
    for code, row in sorted(selected.items(), key=lambda item: int(item[0])):
        if row is None or row["phases"] is None:
            raise ValueError(f"Address {code} did not settle")
        check_levels(code, row["phases"][0]["levels_v"])
        check_currents(code, row["phases"], DRIVEN_TOLERANCE)
        check_allocation(code, compare(code, row["phases"], row["direct"]))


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


def extract(gds, pdk, work):
    """Everything both benches read off one stream: the placed bank and the two selector masters."""
    layout = stream(gds)
    bank = placed_bank(layout)
    _, selector_lvs = extract_selectors(layout, work, pdk)
    view = cut(layout, BANK, work / "bank.gds")
    reference = [*(f"en_{code}" for code in CODES), *(f"ro_clk_{code}" for code in CODES),
                 "read", "read_b", "vro", "vss", "vsub", "vprog"]
    result = klt.extract(view, BANK, work / (BANK + ".spi"), pdk=pdk, pins=reference,
                         cwd=switch_banks.HERE)
    if len(result["devices"]) != 2400:
        raise ValueError("Expected the full extracted oscillator and shifter bank")
    check_bodies(result["devices"])
    return {"carrier_sha256": digest(gds), "bank_gds_sha256": bank, "selector_lvs": selector_lvs}, layout


def selection_deck(code, work, pdk, model, *, drop=(), options=DRIVEN_OPTIONS):
    """The controller, its die wiring, every selector gate, both masters and the bank, up to the end of the selection.

    The controller is simulated from power-up through the normal sequence with the
    fixture at rest, until its outputs and every control pin of the two masters stand still."""
    sim = pdk / "libs.tech/ngspice"
    bank, member = divmod(code, 16)
    masters = driven_controls.MASTERS
    other = [m for m in masters if m != f"sw_bank_{bank}"][0]
    terminals = model["rc"]["terminals"]
    watch = {f"{master}_{pin}": terminals[master, pin][0] for master in masters
             for pin in control_pins(work, master)}
    watch.update({f"out {net}": model["controller"]["nodes"][net] for net in driven_controls.CONTROL_NETS})
    watch.update(bank_enable=f"be{bank}", bank_enable_b=f"beb{bank}", member_enable=f"me{member:02d}",
                 member_enable_b=f"meb{member:02d}", ready="ready", ring_enable_sum="anyre", clk="clk")
    library = driven_controls.LIBRARY
    points = []
    for i in range(SEQUENCE["clock_edges"]):
        rise = SEQUENCE["first_clock_edge_us"] + i * SEQUENCE["clock_period_us"]
        edge, high = SEQUENCE["edge_ns"] / 1000, SEQUENCE["clock_high_us"]
        points += [rise, 0, rise + edge, 3.3, rise + high, 3.3, rise + high + edge, 0]
    release, measure, edge = SEQUENCE["reset_release_us"], SEQUENCE["meas_en_us"], SEQUENCE["edge_ns"] / 1000
    cards = [card for card in model["controller"]["cards"] + model["rc"]["cards"] + model["gate_loads"]["cards"]
             if card not in drop]
    deck = ["Driven CryoChar Kelvin selection bench",
            f'.include "{sim}/design.ngspice"', f'.lib "{sim}/sm141064.ngspice" typical',
            f'.include "{pdk}/libs.ref/{library}/spice/{library}.spice"',
            ".param sw_stat_global=0", ".temp 25",
            "Vfixture F1 0 0", "Vreturn F2 0 0", "Vlogic vc 0 PWL(0 0 200n 3.3)",
            "Vclk clk 0 PWL(" + " ".join(f"{p:g}u" if i % 2 == 0 else f"{p:g}" for i, p in enumerate(points)) + ")",
            f"Vrst rst_n 0 PWL(0 0 {release:g}u 0 {release + edge:g}u 3.3)",
            f"Vmeas meas_en 0 PWL(0 0 {measure:g}u 0 {measure + edge:g}u 3.3)", "Vroen ro_en 0 0",
            *(f"Vaddr{i} a{i} 0 {(3.3 if code >> i & 1 else 0):g}" for i in range(10)),
            "Vchan chan 0 1.4",
            # The sum of the eight ring enables: any high level shows in it.
            "Bsumre anyre 0 V=" + "+".join(f"V(re{i})" for i in range(8)),
            *instance(work, BANK, driven_bank_pin),
            *instance(work, f"sw_bank_{bank}", partial(driven_pin, terminals, bank)),
            *instance(work, other, partial(driven_pin, terminals, int(other[8:]))),
            *cards]
    # The selecting clock edge, then every pin that changes: the addressed bank's enable
    # and its complement, and the shared member enable and its complement on both masters.
    crossing = [("select_edge", "clk", "RISE=2"), ("ready", "ready", "RISE=1"),
                ("bank_enable", f"be{bank}", "RISE=1"), ("member_enable", f"me{member:02d}", "RISE=1"),
                (f"sw_bank_{bank}_ben", terminals[f"sw_bank_{bank}", "ben"][0], "RISE=1"),
                (f"sw_bank_{bank}_ben_b", terminals[f"sw_bank_{bank}", "ben_b"][0], "FALL=1"),
                *((f"{master}_men{member:02d}", terminals[master, f"men{member:02d}"][0], "RISE=1") for master in masters),
                *((f"{master}_men_b{member:02d}", terminals[master, f"men_b{member:02d}"][0], "FALL=1") for master in masters)]
    deck.extend(f".meas tran t_{name} WHEN v({source})=1.65 {slope}" for name, source, slope in crossing)
    deck.extend(options)
    vectors = {**VECTOR, **{name: f"v({node})" for name, node in watch.items()}}
    return deck, vectors, watch


def nominal_levels(code):
    """The levels a selection leaves on the control nets, before the controller is simulated."""
    bank, member = divmod(code, 16)
    levels = {}
    for net in driven_controls.CONTROL_NETS:
        found = re.fullmatch(r"(bank|member)_enable(_b)?\[(\d+)\]", net)
        chosen = int(found[3]) == (bank if found[1] == "bank" else member)
        levels[net] = 0.0 if chosen == bool(found[2]) else 3.3
    return levels


def held_deck(code, work, pdk, model, levels, *, direct=False, drop=(), options=DEFAULT_OPTIONS):
    """Both masters on the die wiring with the control nets held at their settled levels, and the bank under the start-up bench's fixture.

    The controller's output stages and the other selectors' gates, which it drives during the
    selection, are not in this deck: its work is the current through the selected path."""
    sim = pdk / "libs.tech/ngspice"
    bank = code // 16
    other = [b for b in driven_controls.BANKS if b != bank][0]
    terminals = model["rc"]["terminals"]
    watch = {f"{master}_{pin}": terminals[master, pin][0] for master in driven_controls.MASTERS
             for pin in control_pins(work, master)}
    deck = ["Driven CryoChar Kelvin current-injection bench, controls held",
            f'.include "{sim}/design.ngspice"', f'.lib "{sim}/sm141064.ngspice" typical',
            ".param sw_stat_global=0", ".temp 25",
            "Vfixture F1 0 PWL(0 0 2u 0 2.2u 1.4)", "Vreturn F2 0 0", "Vlogic vc 0 PWL(0 0 200n 3.3)",
            "Rsense1 S1 0 1e12", "Rsense2 S2 0 1e12",
            f"Ical local_vro local_vss {DRIVEN_ICAL}",
            *(f"Vdrv{i} {terminals[driven_controls.CONTROLLER, net][0]} 0 {levels[net]:.9g}"
              for i, net in enumerate(driven_controls.CONTROL_NETS)),
            *instance(work, BANK, bank_pin),
            *(card for master in (f"sw_bank_{bank}", f"sw_bank_{other}") for card in instance(
                work, master, partial(driven_pin, terminals, int(master[8:]), direct=direct))),
            *(card for card in model["rc"]["cards"] if card not in drop),
            "Cbound_vro local_vro 0 50f", "Cbound_vss local_vss 0 50f", *options]
    if direct:
        deck.extend(["Vdirect1 F1 local_vro 0", "Vdirect2 local_vss F2 0",
                     "VdirectS1 S1 local_vro 0", "VdirectS2 S2 local_vss 0"])
    vectors = {**VECTOR, **{name: f"v({node})" for name, node in watch.items()}}
    return deck, vectors, watch


def measure_driven(case, *, work, pdk, executable, model, stop=DRIVEN_STOP, windows=DRIVEN_WINDOWS):
    """Select with the controller, hold the settled levels and inject.

    Returns the phases, what the selection settled to, and the simulator's reason. A case that
    holds nothing runs its selection only, for a timing control."""
    label, code, direct, drop, options, hold = case
    selection = None
    if direct:
        levels = nominal_levels(code)
    else:
        deck, vectors, watch = selection_deck(code, work, pdk, model, drop=drop, options=options or DRIVEN_OPTIONS)
        rows, timing, reason = simulate(deck, work / (label + "-select"), executable, vectors,
                                        stop=SELECT_STOP, code=label)
        if reason:
            return None, None, reason
        columns = {name: i + 1 for i, name in enumerate(vectors)}
        settled = [row for row in rows if row[0] >= SELECT_STOP - 0.1e-6]
        levels = {net: median(row[columns[f"out {net}"]] for row in settled) for net in driven_controls.CONTROL_NETS}
        edge = timing.get("t_select_edge")
        selection = {"timing_s": timing,
                     "levels_v": {name: median(row[i] for row in settled) for name, i in columns.items()},
                     "delays_from_selecting_edge_s": {name: value - edge for name, value in timing.items()
                                                      if name != "t_select_edge" and edge is not None}}
        if not hold:
            return selection, selection, None
    settled, used = None, INJECTION_OPTIONS
    # The KLU solver first; an injection it cannot finish is repeated on the start-up bench's solver.
    for used in (INJECTION_OPTIONS, STARTUP_OPTIONS):
        deck, vectors, watch = held_deck(code, work, pdk, model, levels, direct=direct, drop=drop, options=used)
        rows, _, reason = simulate(deck, work / label, executable, vectors, stop=stop, code=label)
        if not reason:
            settled = phases(rows, {name: i + 1 for i, name in enumerate(vectors)}, code, watch=watch, windows=windows)
            break
        label += "-sparse"
    for row in settled or []:
        row["levels_v"].update({name: selection["levels_v"][name] for name in ("ready", "ring_enable_sum")} if selection else {})
    if settled is None:
        return None, selection, reason
    return settled, {**selection, "injection_options": used} if selection else selection, None


def check_tools(executable):
    """Refuse a simulator other than `NGSPICE`: the refused start-up order ends differently under another version."""
    version = re.search(r"ngspice-\d+", subprocess.check_output([executable, "--version"], text=True))[0]
    if version != NGSPICE:
        raise ValueError(f"The recorded start-up bench uses {NGSPICE}, not {version}")
    return version


def run(gds, pdk, work, executable, workers):
    """Bench every case on one stream, naming the bank, the masters and the tools it used.

    A simulator other than `NGSPICE` is refused: the refused start-up order ends
    differently under another version."""
    check_tools(executable)
    facts, _ = extract(gds, pdk, work)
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
    return {"carrier_sha256": facts["carrier_sha256"], "bank_gds_sha256": facts["bank_gds_sha256"],
            "selector_lvs": facts["selector_lvs"], "ngspice": NGSPICE,
            "klayout_tools": switch_banks.klt_version(),
            "simulator_cpu_limit_s": CPU_SECONDS,
            "selector_controls": "ideal complementary levels; member enables shared by both "
                                 "selector banks, bank enables per bank",
            "process": "typical", "temperature_c": 25,
            "fixture_v": 1.4, "logic_v": 3.3, "dwell_us": 6, "sense_input_ohm": 1e12,
            "assumed_terminal_capacitance_f": 50e-15, "ro_en": 0, "read": 0,
            "startup": startup}


def run_driven(gds, pdk, work, executable, workers, spef, definition):
    """Select every address with the controller and measure the switched return against a direct connection."""
    check_tools(executable)
    facts, layout = extract(gds, pdk, work)
    text = gzip.decompress(spef.read_bytes()).decode()
    header = dict(re.findall(r'(?m)^\*(VERSION|DESIGN|DATE) "([^"]+)"', text))
    ctrl = driven_controls.controller(pdk)
    alias = {(driven_controls.CONTROLLER, net): ctrl["nodes"][net] for net in driven_controls.CONTROL_NETS}
    rc = driven_controls.die_rc(text, driven_controls.CONTROL_NETS, alias)
    for master in driven_controls.MASTERS:
        for pin in pins(work / (master + ".spi"), master):
            if re.fullmatch(r"ben(_b)?|men(_b)?\d+", pin) and (master, pin) not in rc["terminals"]:
                raise ValueError(f"The die extraction does not reach {master}.{pin}")
    loads = driven_controls.gate_loads(layout, work, pdk, rc["terminals"])
    model = {"controller": ctrl, "rc": rc, "gate_loads": loads}
    stage = json.loads(STAGE.read_text())
    if definition is not None and digest(definition) != stage["def_sha256"]:
        raise ValueError(f"DEF {digest(definition)[:16]}… is not the decoder stage's {stage['def_sha256'][:16]}…")
    faults = []
    for name, net, terminal, code in FAULTS:
        node, _ = rc["terminals"][terminal]
        index = rc["nets"][net]["index"]
        drop = {card for card in rc["cards"] if card.split()[0].startswith(f"Rw{index}_") and node in card.split()[1:3]}
        if not drop:
            raise ValueError(f"No resistance of {net} reaches {terminal[0]}.{terminal[1]}")
        faults.append((f"fault-{code}-{terminal[1]}", code, False, drop, None, True))
    plain, *addressed = CODES
    cases = [("select-default-tolerance", plain, False, (), DEFAULT_OPTIONS, False),
             ("direct", plain, True, (), None, True), *((f"driven-{code}", code, False, (), None, True) for code in CODES)]
    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(partial(measure_driven, work=work, pdk=pdk, executable=executable, model=model), cases))
    runs = dict(zip(cases, results))
    direct, _, why = runs[cases[1]]
    if why:
        raise ValueError(f"The direct connection did not settle: {why}")
    selected = {}
    for case in cases[2:]:
        phases, selection, reason = runs[case]
        selected[str(case[1])] = {"phases": phases, "selection": selection, "direct": direct,
                                  "comparison": compare(case[1], phases, direct) if phases else None,
                                  "not_settled": reason}
    tolerance = numerical_tolerance(selected, runs[cases[0]][1])
    with ThreadPoolExecutor(workers) as pool:
        outcomes = list(pool.map(partial(measure_driven, work=work, pdk=pdk, executable=executable,
                                         model=model, stop=4e-6, windows=DRIVEN_WINDOWS[:1]), faults))
    refused = {}
    for case, (name, net, terminal, code), (phases, selection, reason) in zip(faults, FAULTS, outcomes):
        flags = {"simulation": None}
        if reason:
            flags["simulation"] = reason
        else:
            for check, argument in (("selection", lambda: check_levels(code, phases[0]["levels_v"])),
                                    ("current", lambda: check_tracking(code, phases))):
                try:
                    argument()
                    flags[check] = None
                except ValueError as error:
                    flags[check] = str(error)
        refused[name] = {"address": code, "resistors_removed": len(case[3]),
                         "selection_timing_s": selection and selection["timing_s"], **flags}
    return {"carrier_sha256": facts["carrier_sha256"], "def_sha256": stage["def_sha256"],
            "bank_gds_sha256": facts["bank_gds_sha256"], "selector_lvs": facts["selector_lvs"],
            "ngspice": NGSPICE, "klayout_tools": switch_banks.klt_version(), "simulator_cpu_limit_s": CPU_SECONDS,
            "selector_controls": "as-built controller outputs through the decoder stage's extracted wiring",
            "control_rc": {"spef_sha256": digest(spef), "openroad": header["VERSION"], "design": header["DESIGN"],
                           "extracted": header["DATE"], "rules_sha256": digest(
                               pdk / "libs.tech/librelane/rules.openrcx.gf180mcuD.nom"),
                           "nets": rc["nets"], "cards": len(rc["cards"])},
            "controller": {"netlist_sha256": digest(driven_controls.ASBUILT), "macro_spef_sha256": digest(driven_controls.MACRO_SPEF),
                           "instances": ctrl["instances"], "cells": ctrl["cells"], "nets": ctrl["nets"],
                           "wiring_capacitance_ff": ctrl["wiring_capacitance_ff"]},
            "loads": {"selector_masters": list(driven_controls.MASTERS),
                      "other_selectors": len(loads["masters"]), "gate_load_devices": len(loads["cards"]),
                      "gate_channel_node_v": 1.4, "gates_per_net": loads["gates"],
                      "controller_outputs": "macro wiring only, no pad or package",
                      "ring_enable_and_ro_clk": "ideal wires between the controller and the bank",
                      "injection_deck": "the masters, the die wiring and the bank; the controller's stages and "
                                        "the other selectors' gates stay in the selection deck only"},
            "inputs": {"clk": SEQUENCE, "rst_n": "released at 0.5 µs", "meas_en": "raised at 0.65 µs",
                       "addr": "the address, set before reset is released", "ro_en": 0,
                       "ro_clk": "the bank's level-shifter outputs", "pads_and_package": "not modeled"},
            "return_conductor": {"net": "ring_vss", **stage["physical_interfaces"]["oscillator_supply"]["terminals"]},
            "allocation_a": ALLOCATION,
            "process": "typical", "temperature_c": 25,
            "fixture_v": 1.4, "logic_v": 3.3, "dwell_us": 2, "sense_input_ohm": 1e12,
            "injection_windows_us": [[start, start + 0.6] for start, _ in DRIVEN_WINDOWS],
            "simulator_options": {"selection": DRIVEN_OPTIONS, "injection": INJECTION_OPTIONS,
                                  "injection_fallback": STARTUP_OPTIONS},
            "assumed_terminal_capacitance_f": 50e-15, "ro_en": 0, "read": 0,
            "driven": {"direct": direct, "selected": selected,
                       "not_settled": {code: row["not_settled"] for code, row in selected.items() if row["not_settled"]}},
            "numerical_tolerance": {**tolerance, "settling_tolerance_a": DRIVEN_TOLERANCE},
            "refused_opens": refused}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("gds", type=Path, nargs="?")
    parser.add_argument("pdk", type=Path, nargs="?")
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--driven", action="store_true", help="select with the controller through the die wiring")
    parser.add_argument("--spef", type=Path, default=driven_controls.DIE_SPEF, help="the decoder stage's OpenRCX SPEF")
    parser.add_argument("--def", dest="definition", type=Path, help="the decoder stage's DEF, to name it in the record")
    parser.add_argument("--reduce-spef", type=Path, nargs=2, metavar=("FULL", "KEEP"),
                        help="keep the control nets of an OpenRCX SPEF and exit")
    args = parser.parse_args()
    if args.reduce_spef:
        full, keep = args.reduce_spef
        keep.write_text(driven_controls.reduce_spef(full.read_text(), driven_controls.CONTROL_NETS))
    else:
        with tempfile.TemporaryDirectory() as scratch:
            work = Path(scratch)
            if args.driven:
                report = run_driven(args.gds.resolve(), args.pdk.resolve(), work, args.ngspice, args.workers,
                                    args.spef, args.definition.resolve() if args.definition else None)
            else:
                report = run(args.gds.resolve(), args.pdk.resolve(), work, args.ngspice, args.workers)
        print(json.dumps(report, indent=2))
