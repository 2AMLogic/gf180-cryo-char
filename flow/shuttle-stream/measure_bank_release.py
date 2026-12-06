"""Time fixture release at the sixteen extracted oscillator receiver transistor gates."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import tempfile

from assemble import digest
from measure_pad_release import HERE, pad_deck
from measure_receiver_mode import extract_bank, placed_bank, receiver_cards


def gates_and_instance(path):
    text = path.read_text()
    ports = re.search(r"^\.SUBCKT ro_bank ([^\n]+(?:\n\+ [^\n]+)*)", text, re.M)
    if not ports:
        raise ValueError("Missing ro_bank in extracted SPICE")
    pins = ports[1].replace("\n+ ", " ").split()
    gates = sorted(re.findall(r"^X\S+ \S+ (read(?:_b)?(?:__t\d+)?) ", text, re.M))
    if (len(pins) != 22 or "vsub" not in pins or len(gates) != 16 or len(set(gates)) != 16
            or sum(name.startswith("read_b") for name in gates) != 8):
        raise ValueError("Expected 22 bank pins and sixteen distinct receiver transistor gates")
    # The carrier straps vsub to package VSS and vprog to package VDD. The
    # local return vss is held at ground here, as in the other benches.
    rails = {"read_b": "readb", "vss": "0", "vsub": "0", "vprog": "vc"}
    nodes = ["0" if pin.startswith("en_") else rails.get(pin, pin) for pin in pins]
    return gates, "Xbank " + " ".join(nodes) + " ro_bank"


def gate_nodes(gates):
    ports = {"read": "read", "read_b": "readb"}
    return [ports.get(name, "xbank." + name) for name in gates]


def simulate(point, pdk, engine, cards, gates):
    corner, temperature = point
    nodes = gate_nodes(gates)
    signals = " ".join(f"v({node})" for node in ["pkg", "read", "readb", *nodes])
    analysis = f"save {signals}\ntran 20n 33u\nwrdata gates.dat {signals}"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "gates.cir").write_text(pad_deck(corner, temperature, pdk, cards, analysis))
        proc = subprocess.run([engine, "-b", "gates.cir"], cwd=work, capture_output=True, text=True)
        output = work / "gates.dat"
        if proc.returncode or not output.exists():
            raise ValueError(proc.stderr[-1500:] + proc.stdout[-1000:])
        rows = [list(map(float, l.split())) for l in output.read_text().splitlines()[1:]]
    if not rows or rows[-1][0] < 32.99e-6 or any(len(r) != 20 for r in rows):
        raise ValueError("Incomplete fixture or transistor-gate waveform")
    def state(row, frequency):
        return all(v >= 2.97 if (not gate.startswith("read_b")) == frequency else v <= 0.33
                   for gate, v in zip(gates, row[4:]))
    if not state(rows[0], True) or not state(rows[-1], False):
        raise ValueError("The sixteen bank gates did not make a complete mode change")
    settled = 1 + max(i for i, row in enumerate(rows) if not state(row, False))
    return {"corner": corner, "temperature_c": temperature,
            "all_gates_valid_after_release_us": (rows[settled][0] - 1.001e-6) * 1e6}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--klt", default="klt")
    parser.add_argument("--spef", type=Path, default=HERE / "device-carrier/receiver.spef")
    args = parser.parse_args()
    if "ngspice-46 " not in subprocess.check_output([args.ngspice, "--version"], text=True):
        raise ValueError("The recorded pad model uses ngspice 46")
    pdk = args.pdk.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        pex = Path(tmp) / "bank.pex.spi"
        bank_digest = placed_bank(Path(tmp) / "ro_bank.gds")
        extract_bank(Path(tmp) / "ro_bank.gds", pex, pdk, args.klt,
                     receiver_parasitics_only=True)
        gates, instance = gates_and_instance(pex)
        cards = receiver_cards(pdk, args.reference, args.spef)
        cards += f'\nVRO vro 0 1.8\n.include "{pex}"\n{instance}'
        points = [(c, t) for c in ("typical", "ss", "ff") for t in (-40, 25, 125)]
        with ThreadPoolExecutor(max_workers=3) as pool:
            rows = list(pool.map(lambda pt: simulate(pt, pdk, args.ngspice, cards, gates), points))
        report = {
            "logic_v": 3.3, "vro_v": 1.8, "enabled_rings": 0, "external_load_pf": 100,
            "leakage_into_pin_na": 100, "fixture_drive_ohm": 10, "step_ns": 20,
            "internal_low_max_v": 0.33, "internal_high_min_v": 2.97,
            "bank_gds_sha256": bank_digest, "receiver_reference_sha256": digest(args.reference),
            "spef_sha256": digest(args.spef), "bank_pex_sha256": digest(pex),
            "transistor_gates": gates, "cases": rows,
        }
    args.report.write_text(json.dumps(report, indent=2) + "\n")
