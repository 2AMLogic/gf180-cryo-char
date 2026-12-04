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

LOGIC_V = 3.3
VRO_V = 1.8
IO = "gf180mcu_fd_io__bi_24t"
SUPPLY_NETS = {"VDD": "VDD", "DVDD": "VDD", "VSS": "VSS", "DVSS": "VSS"}


def routing_cards(spef, cells):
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
        net = names[index]
        routed.add(net)
        conn, rc = block.split("*CAP\n")
        endpoints = {}
        for line in conn.removeprefix("*CONN\n").splitlines():
            kind, terminal, _, marker, master = line.split()
            owner, pin = terminal.removeprefix("*").split(":")
            if (kind, marker) != ("*I", "*D"):
                raise ValueError(f"Unexpected SPEF connection on {net}: {line}")
            endpoints[terminal] = (names[owner], pin, master)
        reference = {
            (inst, pin, master)
            for inst, (master, pins) in cells.items()
            for pin, signal in pins.items()
            if signal == net
        }
        if not endpoints or reference != set(endpoints.values()):
            raise ValueError(f"Reference endpoints differ from SPEF on {net}")
        capacitance, resistance = rc.split("*RES\n")
        reached = set()
        for line in resistance.splitlines():
            ordinal, start, end, ohms = line.split()
            for terminal in (start, end):
                if not terminal.startswith(f"*{index}:"):
                    reached.add(terminal)
            cards.append(f"Rrc{index}_{ordinal} {node(start)} {node(end)} {ohms}")
        if reached != endpoints.keys():
            raise ValueError(f"Resistive endpoints differ from SPEF connections on {net}")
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
    # Bin multi-finger pad transistors by the width of one finger.
    cards += [".options wnflag=1", block, *routing_cards(spef, cells)]
    if cells["pad802"][1].get("PAD") != "bidir_PAD[2]":
        raise ValueError("The reference must connect pad802.PAD to bidir_PAD[2]")
    for inst, (master, pins) in cells.items():
        if inst not in {"pad802", "ro_mode_inv"} and not inst.startswith("tie_pad802_"):
            continue
        port_order = re.search(
            r"^\.subckt " + master + r" ([^\n]+)",
            block if inst == "pad802" else sc,
            re.I | re.M,
        )[1].split()
        nodes = []
        for pin in port_order:
            # Well pins occur only in the transistor models of the standard cells.
            ref_pin = {"VNW": "VDD", "VPW": "VSS"}.get(pin, pin)
            if ref_pin in SUPPLY_NETS:
                supply = SUPPLY_NETS[ref_pin]
                if pins.get(ref_pin) != supply or pins.get(pin, supply) != supply:
                    raise ValueError(f"Reference {inst}.{pin} must connect to {supply}")
                nodes.append("vc" if supply == "VDD" else "0")
            elif inst == "pad802" and pin == "PAD":
                nodes.append("pkg")
            else:
                if pin not in pins:
                    raise ValueError(f"Missing reference pin {inst}.{pin}")
                nodes.append(f"{inst}_{pin}")
        cards.append(f"Xchip_{inst} {' '.join(nodes)} {master}")
    return "\n".join(cards)


def carrier_deck(point, pdk):
    # The standalone isolation bench drives en from VRO. The placed carrier
    # drives the same pin from a controller gate powered by the logic rail.
    deck = measure.bench_deck(point, pdk)
    vro, logic = point[3:5]
    enable = f"VEN en 0 PWL(0 0 10n 0 10.2n {vro})\n"
    if deck.count(enable) != 1:
        raise ValueError("Expected one oscillator-domain enable source")
    return deck.replace(enable, f"VEN en 0 PWL(0 0 10n 0 10.2n {logic})\n")


def carrier_waveform(rows, mode):
    result = measure.reduce_waveform(rows, VRO_V, LOGIC_V, 500, mode)
    # The shared reducer drops the startup cycle. Count both divider edges
    # in that same half-open interval, including cycles with multiple edges.
    crossings = measure.ring_clock.crossings
    rising = [t for t in crossings(rows, 1, VRO_V / 2, True) if t > 10.2e-9]
    toggles = crossings(rows, 2, LOGIC_V / 2, False)
    result["divider_transitions"] = sum(rising[1] <= t < rising[-1] for t in toggles)
    windows = result["capture_windows"]
    valid = (
        result["windows_with_one_toggle"] == windows
        if mode == "read" else result["divider_transitions"] == 0
    )
    if not windows or not valid:
        raise ValueError(f"Unexpected divider activity in {mode} mode")
    return result


def run_fixture(state, cards, pdk, engine):
    mode = {
        "high": "read",
        "low": "isolated",
        "released": "isolated",
        "bare": "unloaded",
    }[state]
    point = (0, "typical", 25, VRO_V, LOGIC_V, mode, 0.05, 500)
    deck = carrier_deck(point, pdk)
    if state != "bare":
        drive = {"high": f"VPIN pkg 0 {LOGIC_V}", "low": "VPIN pkg 0 0", "released": ""}[state]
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
        if run.returncode or not (work / "wave.dat").is_file():
            raise ValueError(run.stderr[-1500:] + run.stdout[-500:])

        def waveform(name):
            return [
                tuple(map(float, line.split()))
                for line in (work / name).read_text().splitlines()
            ]

        result = carrier_waveform(waveform("wave.dat"), mode)
        if state == "bare":
            return {**dict(zip(measure.INPUTS, point)), **result}
        control = waveform("ctrl.dat")
    result["control_extrema_v"] = {
        name: [min(row[i] for row in control), max(row[i] for row in control)]
        for i, name in enumerate(("package", "read", "read_b"), 1)
    }
    levels = result["control_extrema_v"]
    for pin in levels:
        high = (state == "high") != (pin == "read_b")
        if (high and levels[pin][0] < 0.9 * LOGIC_V) or (
            not high and levels[pin][1] > 0.1 * LOGIC_V
        ):
            raise ValueError(f"Unexpected {pin} level in {state} mode: {levels[pin]}")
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
        "vro_v": VRO_V,
        "logic_v": LOGIC_V,
        "enable_high_v": LOGIC_V,
        "family": "7T",
        "step_ns": 0.05,
        "duration_ns": 500,
        "states": result,
        "released_minus_bare_ua": result["released"]["average_vro_current_ua"] - bare,
    }
    args.report.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
