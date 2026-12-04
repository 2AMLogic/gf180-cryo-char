"""Time fixture release at the sixteen extracted oscillator receiver transistor gates."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

from assemble import digest
from measure_pad_release import HERE, pad_deck
from measure_receiver_mode import receiver_cards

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


def extract_bank(mask, output, pdk, engine):
    header = next(line for line in REFERENCE.read_text().splitlines()
                  if line.lower().startswith(".subckt ro_bank "))
    cmd = [engine, "extract", str(mask), "--deck", "gf180mcu", "--top", "ro_bank",
           "--pdk", "gf180mcuD", "--pdk-root", str(pdk.parent),
           "--deck-option", "metal_top=11K", "--pins", ",".join([*header.split()[2:], "vsub"]),
           "--parasitics", "--parasitics-net", "read", "--parasitics-net", "read_b",
           "--critical-net", "read", "--critical-net", "read_b", "--distributed-rc",
           "-o", str(output), "--format", "json"]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)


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


def simulate(point, pdk, engine, cards, gates):
    corner, temperature = point
    nodes = [("xbank." + name if "__" in name else "readb" if name == "read_b" else name)
             for name in gates]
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
        extract_bank(Path(tmp) / "ro_bank.gds", pex, pdk, args.klt)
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
