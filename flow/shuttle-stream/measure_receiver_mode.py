"""Measure the routed RO_READ input and loaded divider on the placed oscillator bank."""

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
from check_receiver_mode import read_reference

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "sim/readout"))
import ring_clock
import routed_ring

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


def receiver_cards(pdk, reference, spef, *, diode="typical", resistor="typical", moscap="typical"):
    cells = read_reference(reference)
    library = routed_ring.LIBRARY
    sc = (pdk / ring_clock.cell_path(library)).read_text()
    pad = (pdk / "libs.ref/gf180mcu_fd_io/spice/gf180mcu_fd_io.spice").read_text()
    block = re.search(r"^\.SUBCKT " + IO + r" .*?^\.ENDS$", pad, re.M | re.S)[0]
    model = pdk / "libs.tech/ngspice/sm141064.ngspice"
    sections = (f"diode_{diode}", f"res_{resistor}", f"moscap_{moscap}")
    cards = [f'.lib "{model}" {section}' for section in sections]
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


CODES = (482, 483, 484, 487, 994, 995, 996, 999)
NOMINAL = ("released", "low", "high", "bare")
CONTROLS = ("stopped", "feedback_stalled")


def check_bank_reference(pins):
    expected = {f"en_{code}": f"ring_enable[{i}]" for i, code in enumerate(CODES)}
    expected.update({f"ro_clk_{code}": f"ro_clk[{i}]" for i, code in enumerate(CODES)})
    expected.update(
        read="ro_read",
        read_b="ro_read_b",
        vprog="VDD",
        vro="ring_vro",
        vss="ring_vss",
        vsub="VSS",
    )
    if pins != expected:
        raise ValueError(
            "The placed-bank reference differs from the oscillator bench connections"
        )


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


def bank_deck(state, pex, cards, pdk, vro=VRO_V, duration_ns=500):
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
        f"VRO vv 0 {vro}",
        f"VCTRL vc 0 {LOGIC_V}",
        f"VEN en 0 {enable}",
        f"VRST rst 0 PWL(0 0 4n 0 4.1n {LOGIC_V})",
        cards,
        bank_cards(pex, state),
        "Xbank " + " ".join(nodes[p] for p in ports) + " ro_bank",
        f"XINV q d vc vc 0 0 {lib}__inv_1",
        *tree,
        f"CL clk482 0 {load}f",
    ]
    if state in ("high", "low"):
        lines.append(f"VPIN pkg 0 {LOGIC_V if state == 'high' else 0}")
    for port, code in enumerate(CODES[1:], 1):
        load, _ = routed_ring.tree(port)
        lines.append(f"Cidle{code} clk{code} 0 {load}f")
    vectors = "v(xbank.observed_raw) v(q) i(VRO) v(clk482) v(xbank.observed_rx) v(pkg) v(read) v(readb)"
    lines += [
        ".control",
        "set num_threads=1",
        "set wr_singlescale",
        "set numdgt=10",
        "save " + vectors,
        f"tran 0.05n {duration_ns}n",
        "wrdata wave.dat " + vectors,
        "quit",
        ".endc",
        ".end",
    ]
    return "\n".join(lines) + "\n"


def run(state, pex, cards, pdk, engine, vro=VRO_V, duration_ns=500):
    deck = bank_deck(state, pex, cards, pdk, vro, duration_ns)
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
    return measure_run(rows, state, vro, duration_ns)


def measure_run(rows, state, vro, duration_ns):
    end_time = duration_ns / 1e9
    if (
        not rows
        or rows[-1][0] < end_time * 0.99999
        or any(len(row) != 9 or not all(map(math.isfinite, row)) for row in rows)
        or any(a[0] >= b[0] for a, b in zip(rows, rows[1:]))
    ):
        raise ValueError("Invalid placed-bank transient")
    levels = {
        pin: [min(vals), max(vals)]
        for pin, vals in zip(("package", "read", "read_b"), list(zip(*rows))[6:])
    }
    for pin, (lo, hi) in levels.items():
        high = (state == "high") != (pin == "read_b")
        if (high and lo < 0.9 * LOGIC_V) or (not high and hi > 0.1 * LOGIC_V):
            raise ValueError(f"Unexpected {pin} level in {state} mode")
    waveform = [(row[0], -1e6 * row[3]) for row in rows]
    if state in {"stopped", "feedback_stalled"}:
        tail = [row[1] for row in rows if row[0] > end_time / 2]
        if rows[-1][0] < end_time or max(tail) - min(tail) > 0.01:
            raise ValueError(
                "Expected a complete quiet waveform from the stopped or faulted ring"
            )
        transitions = ring_clock.crossings(rows, 2, LOGIC_V / 2, False)
        count = sum(end_time / 2 <= t < end_time for t in transitions)
        if count:
            raise ValueError(f"Unexpected divider activity in {state} control")
        return {
            "divider_transitions": count,
            "average_vro_current_ua": -ring_clock.mean_current_ua(
                rows, 3, end_time / 2, end_time
            ),
            "raw_min_v": min(tail),
            "raw_max_v": max(tail),
        }, waveform
    args = SimpleNamespace(
        voltage=vro, logic_supply=LOGIC_V, duration_ns=duration_ns, disabled=False
    )
    result = ring_clock.measure([r[:4] for r in rows], args)
    rising = [t for t in ring_clock.crossings(rows, 1, vro / 2, True) if t > 10.2e-9]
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
    parser.add_argument("reference", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--klt", default="klt")
    parser.add_argument(
        "--spef", type=Path, default=HERE / "device-carrier/receiver.spef"
    )


def measure_states(args, states, vro=VRO_V, duration_ns=500):
    version = subprocess.check_output([args.ngspice, "--version"], text=True)
    match = re.search(r"ngspice-(46|47) ", version)
    if not match:
        raise ValueError("Use ngspice 46 or 47 for the GF180 pad model")
    pdk = args.pdk.resolve()
    check_bank_reference(read_reference(args.reference)["dut_ro_bank"][1])
    cards = receiver_cards(pdk, args.reference, args.spef)
    with tempfile.TemporaryDirectory() as tmp:
        mask, netlist = (Path(tmp) / n for n in ("ro_bank.gds", "bank.pex.spi"))
        bank_digest = placed_bank(mask)
        extract_bank(mask, netlist, pdk, args.klt)
        netlist_digest = digest(netlist)
        pex = netlist.read_text()
    with ThreadPoolExecutor(max_workers=len(states)) as pool:
        runs = dict(
            zip(
                states,
                pool.map(lambda s: run(s, pex, cards, pdk, args.ngspice, vro, duration_ns), states),
            )
        )
    common = {
        "source_bank_sha256": digest(REFERENCE),
        "bank_gds_sha256": bank_digest,
        "bank_pex_sha256": netlist_digest,
        "reference_sha256": digest(args.reference),
        "spef_sha256": digest(args.spef),
        "family": "7T",
        "selected_code": 482,
        "idle_rings": 7,
        "process": "typical",
        "temperature_c": 25,
        "logic_v": LOGIC_V,
        "vro_v": vro,
        "enable_high_v": LOGIC_V,
        "step_ns": 0.05,
        "duration_ns": duration_ns,
        "ngspice": int(match[1]),
    }

    return common, runs


def nominal_report(common, points):
    return {
        **common,
        "states": {s: points[s] for s in NOMINAL},
        "released_minus_bare_ua": points["released"]["average_vro_current_ua"]
        - points["bare"]["average_vro_current_ua"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    bench_arguments(parser)
    parser.add_argument("--driven-1p4", action="store_true",
                        help="Check driven high and low at 1.4 V over 1,100 ns")
    args = parser.parse_args()
    if args.driven_1p4:
        common, runs = measure_states(args, ("low", "high"), vro=1.4, duration_ns=1100)
        report = {**common, "states": {s: point for s, (point, _) in runs.items()}}
    else:
        common, runs = measure_states(args, NOMINAL)
        report = nominal_report(common, {s: point for s, (point, _) in runs.items()})
    args.report.write_text(json.dumps(report, indent=2) + "\n")
