"""Exercise a routed RO_READ input, the extracted 7T ring and a divider at nominal bias."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from assemble import digest
from check_receiver_mode import read_reference

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "design/ro-isolation"))
import measure

IO = "gf180mcu_fd_io__bi_24t"
SUPPLIES = {"VDD": "vc", "VSS": "0", "VNW": "vc", "VPW": "0", "DVDD": "vc", "DVSS": "0"}


def routing_cards(spef):
    text = spef.read_text()
    if "*C_UNIT 1 PF\n" not in text or "*R_UNIT 1 OHM\n" not in text:
        raise ValueError("Expected nominal OpenRCX pF and ohm units")
    names = dict(re.findall(r"^\*(\d+) (\S+)$", text, re.M))
    caps = {}
    cards = []
    routed = set()

    def node(terminal):
        index, pin = terminal.removeprefix("*").split(":")
        if names[index] == "dut_ro_bank":
            return {"read": "read", "read_b": "readb"}[pin]
        return f"{names[index]}_{pin}"

    for index, block in re.findall(
        r"^\*D_NET \*(\d+) [^\n]+\n(.*?)^\*END$", text, re.M | re.S
    ):
        routed.add(names[index])
        capacitance, resistance = block.split("*CAP\n")[1].split("*RES\n")
        for line in resistance.splitlines():
            ordinal, start, end, ohms = line.split()
            cards.append(f"Rrc{index}_{ordinal} {node(start)} {node(end)} {ohms}")
        for line in capacitance.splitlines():
            ordinal, start, *rest = line.split()
            end = node(rest[0]) if len(rest) == 2 else "0"
            pair = tuple(sorted([node(start), end]))
            # OpenRCX lists the same coupling capacitor in both net sections.
            value = rest[-1]
            if caps.setdefault(pair, value) != value:
                raise ValueError(f"Inconsistent mutual capacitance for {pair}")
    expect = {"ro_read", "ro_read_b"} | {
        f"static_pad802_{p}" for p in ("A", "CS", "IE", "OE", "PD", "PU", "SL")
    }
    if routed != expect:
        raise ValueError("SPEF does not contain the nine isolated receiver nets")
    for i, ((start, end), value) in enumerate(caps.items()):
        if float(value):
            cards.append(f"Crc{i} {start} {end} {value}p")
    return cards


def receiver_cards(pdk, reference, spef):
    cells = read_reference(reference)
    library = measure.routed_ring.LIBRARY
    sc = (pdk / measure.ring_clock.cell_path(library)).read_text()
    pad = (pdk / "libs.ref/gf180mcu_fd_io/spice/gf180mcu_fd_io.spice").read_text()
    block = re.search(r"^\.SUBCKT " + IO + r" .*?^\.ENDS$", pad, re.M | re.S)[0]
    model = pdk / "libs.tech/ngspice/sm141064.ngspice"
    cards = [f'.lib "{model}" {kind}_typical' for kind in ("diode", "res", "moscap")]
    cards += [block, *routing_cards(spef)]
    for inst, (master, pins) in cells.items():
        if inst not in {"pad802", "ro_mode_inv"} and not inst.startswith("tie_pad802_"):
            continue
        port_order = re.search(
            r"^\.subckt " + master + r" ([^\n]+)",
            block if inst == "pad802" else sc,
            re.I | re.M,
        )[1].split()
        nodes = [
            SUPPLIES.get(
                pin, "pkg" if pins.get(pin) == "bidir_PAD[2]" else f"{inst}_{pin}"
            )
            for pin in port_order
        ]
        cards.append(f"Xchip_{inst} {' '.join(nodes)} {master}")
    return "\n".join(cards)


def run_fixture(state, cards, pdk, engine):
    mode = {
        "high": "read",
        "low": "isolated",
        "released": "isolated",
        "bare": "unloaded",
    }[state]
    point = (0, "typical", 25, 1.8, 3.3, mode, 0.05, 500)
    if state == "bare":
        return measure.measure(point, pdk, engine)
    deck = measure.bench_deck(point, pdk)
    drive = {"high": "VPIN pkg 0 3.3", "low": "VPIN pkg 0 0", "released": ""}[state]
    deck, count = re.subn(
        r"^VREAD .+\nXINVB .+$", lambda _: cards + "\n" + drive, deck, flags=re.M
    )
    if count != 1:
        raise ValueError("The test must replace one ideal read source and its inverter")
    deck = deck.replace(
        "save v(xring.out)", "save v(pkg) v(read) v(readb) v(xring.out)"
    ).replace("\nquit\n", "\nwrdata ctrl.dat v(pkg) v(read) v(readb)\nquit\n")
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        (work / "d.cir").write_text(deck)
        run = subprocess.run(
            [engine, "-b", "d.cir"], cwd=work, capture_output=True, text=True
        )
        if run.returncode or not (work / "ctrl.dat").is_file():
            raise ValueError(run.stderr[-1500:] + run.stdout[-500:])

        def waveform(name):
            return [
                tuple(map(float, line.split()))
                for line in (work / name).read_text().splitlines()
            ]

        wave, control = waveform("wave.dat"), waveform("ctrl.dat")
    result = measure.reduce_waveform(wave, 1.8, 3.3, 500, mode)
    result["control_extrema_v"] = {
        name: [min(row[i] for row in control), max(row[i] for row in control)]
        for i, name in enumerate(("package", "read", "read_b"), 1)
    }
    levels = result["control_extrema_v"]
    for pin in levels:
        high = (state == "high") != (pin == "read_b")
        if (high and levels[pin][0] < 0.9 * 3.3) or (
            not high and levels[pin][1] > 0.1 * 3.3
        ):
            raise ValueError(f"Unexpected {pin} level in {state} mode: {levels[pin]}")
    windows = result["capture_windows"]
    if not windows or result["windows_with_one_toggle"] != (
        windows if state == "high" else 0
    ):
        raise ValueError(f"Unexpected divider captures in {state} mode")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument(
        "--spef", type=Path, default=HERE / "device-carrier/receiver.spef"
    )
    args = parser.parse_args()
    pdk = args.pdk.resolve()
    if "ngspice-46 " not in subprocess.check_output(
        [args.ngspice, "--version"], text=True
    ):
        raise ValueError("Use ngspice 46 for the GF180 I/O pad model")
    cards = receiver_cards(pdk, args.reference, args.spef)
    states = ("released", "low", "high", "bare")
    with ThreadPoolExecutor(max_workers=4) as pool:
        result = dict(
            zip(
                states,
                pool.map(
                    lambda state: run_fixture(state, cards, pdk, args.ngspice), states
                ),
            )
        )
    bare = (
        result["bare"]["average_vro_current_ua"]
        - result["bare"]["shifter_ring_supply_ua"]
    )
    report = {
        "reference_sha256": digest(args.reference),
        "spef_sha256": digest(args.spef),
        "ngspice": 46,
        "temperature_c": 25,
        "process": "typical",
        "vro_v": 1.8,
        "logic_v": 3.3,
        "family": "7T",
        "step_ns": 0.05,
        "duration_ns": 500,
        "states": result,
        "released_minus_bare_ua": result["released"]["average_vro_current_ua"] - bare,
    }
    args.report.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
