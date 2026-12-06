"""Screen driven RO_READ levels and delays at the bank pins or its 16 transistor gates."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from itertools import product
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from assemble import digest
from measure_bank_release import gate_nodes, gates_and_instance
from measure_pad_release import HERE, pad_deck
from measure_receiver_mode import extract_bank, placed_bank, receiver_cards


PASSIVES = ("typical", "ss", "ff")
FIXTURE = """VSET ext 0 DC 0 PWL(0 0 10n 0 11n 3.3 60n 3.3 61n 0)
Rdrive ext pkg 10
Cfixture pkg 0 100p
Ileak 0 pkg {leakage}u"""
ANALYSIS = """set num_threads=1
save {signals}
{dc}tran 0.25n 110n
wrdata drive.dat {signals}"""
FIELDS = ("mos", "temperature_c", "diode", "resistor", "moscap", "injected_ua",
          "low_through_pin_v", "high_from_pin_v", "drive_high_ns", "drive_low_ns")


def samples(path, columns):
    rows = [tuple(map(float, line.split())) for line in path.read_text().splitlines()[1:]]
    if (not rows or any(len(r) != columns or not all(map(math.isfinite, r)) for r in rows)
            or any(a[0] >= b[0] for a, b in zip(rows, rows[1:]))):
        raise ValueError(f"Invalid samples in {path.name}")
    return rows


def low(row):
    mid = 2 + (len(row) - 2) // 2
    return max(row[2:mid]) <= 0.33 and min(row[mid:]) >= 2.97


def high(row):
    mid = 2 + (len(row) - 2) // 2
    return min(row[2:mid]) >= 2.97 and max(row[mid:]) <= 0.33


def settle(rows, start_ns, valid):
    if valid(rows[0]) or not valid(rows[-1]):
        raise ValueError("Incomplete driven transition")
    last_invalid = max(i for i, row in enumerate(rows) if not valid(row))
    return rows[last_invalid + 1][0] * 1e9 - start_ns


def dc_range(rows):
    if len(rows) != 331 or not low(rows[0]) or not high(rows[-1]):
        raise ValueError("Incomplete driven voltage sweep")
    last_low = next(i for i, row in enumerate(rows) if not low(row)) - 1
    first_high = max(i for i, row in enumerate(rows) if not high(row)) + 1
    return rows[last_low][1], rows[first_high][1]


def measure(point, pdk, cards, nodes, engine):
    mos, temp, diode, resistor, moscap, leakage = point
    signals = " ".join(f"v({node})" for node in ["pkg", *nodes])
    dc = f"dc VSET 0 3.3 0.01\nwrdata dc.dat {signals}\n" if len(nodes) == 2 else ""
    analysis = ANALYSIS.format(signals=signals, dc=dc)
    deck = pad_deck(mos, temp, pdk, cards[diode, resistor, moscap], analysis,
                    FIXTURE.format(leakage=leakage))
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "bench.cir").write_text(deck)
        run = subprocess.run([engine, "-b", "bench.cir"], cwd=work, capture_output=True, text=True)
        if run.returncode or not (work / "drive.dat").is_file():
            raise ValueError(f"{point}: {run.stderr[-1500:]} {run.stdout[-500:]}")
        endpoints = dc_range(samples(work / "dc.dat", 4)) if dc else ()
        wave = samples(work / "drive.dat", 2 + len(nodes))
    if not low(wave[0]) or wave[-1][0] < 109.99e-9:
        raise ValueError(f"Incomplete driven transient at {point}")
    rise = settle([r for r in wave if 10e-9 <= r[0] < 60e-9], 10, high)
    fall = settle([r for r in wave if r[0] >= 60e-9], 60, low)
    return (*point, *endpoints, round(rise, 3), round(fall, 3))


def pad_points():
    return product(("typical", "ss", "ff", "fs", "sf"), (-40, 25, 125),
                   PASSIVES, PASSIVES, PASSIVES, (-5, 5))


def read_pad_screen(report, provenance):
    with report.open() as source:
        reader = csv.DictReader(source)
        if reader.fieldnames is None or tuple(reader.fieldnames[:len(FIELDS)]) != FIELDS:
            raise ValueError("Unexpected driven-pad CSV columns")
        rows = list(reader)
        legacy = tuple(reader.fieldnames) == FIELDS
        if provenance and not legacy:
            if any(row.get(key) != value for row in rows for key, value in provenance.items()):
                raise ValueError("Driven-pad provenance differs from the bank replay inputs")
    expected = {tuple(map(str, point)) for point in pad_points()}
    actual = {tuple(row[key] for key in FIELDS[:6]) for row in rows}
    if (actual != expected or len(rows) != len(expected)
            or not all(math.isfinite(float(row[key])) for row in rows for key in FIELDS[6:])):
        raise ValueError("A complete, finite driven-pad screen is required")
    selected = set()
    for column, bound in zip(FIELDS[6:], (min, max, max, max)):
        worst = bound(float(row[column]) for row in rows)
        selected.update(tuple(row[key] for key in FIELDS[:6]) for row in rows
                        if float(row[column]) == worst)
    source_metadata = {"pad_screen_provenance": "unverified"} if legacy else {}
    return sorted(selected), source_metadata


def adverse_points(report, provenance=None):
    points, source_metadata = read_pad_screen(report, provenance)
    if provenance and source_metadata:
        raise ValueError("Driven-pad provenance is missing")
    return points


def screen(args, work):
    pdk = args.pdk.resolve()
    engine = shutil.which(args.ngspice)
    if engine is None:
        raise ValueError(f"Cannot find ngspice executable {args.ngspice}")
    version = subprocess.check_output([engine, "--version"], text=True)
    match = re.search(r"\bngspice-\d+\b", version)
    if not match:
        raise ValueError("Cannot identify ngspice version")
    provenance = {
        "reference_sha256": digest(args.reference),
        "spef_sha256": digest(args.spef),
        "pdk_sources": (pdk / "SOURCES").read_text().strip(),
        "mos_model_sha256": digest(pdk / "libs.tech/ngspice/sm141064.ngspice"),
        "pad_library_sha256": digest(pdk / "libs.ref/gf180mcu_fd_io/spice/gf180mcu_fd_io.spice"),
        "ngspice": match[0],
        "ngspice_sha256": digest(Path(engine)),
    }
    nodes = ["read", "readb"]
    bank = ""
    if args.bank_from:
        points, source_metadata = read_pad_screen(args.bank_from, provenance)
        provenance.update(source_metadata)
        klt = subprocess.check_output([args.klt, "--version"], text=True).strip()
        pin = (HERE.parents[1] / "signoff/klt-pin.txt").read_text().strip()
        if klt != pin.replace("klayout-tools==", "klt "):
            raise ValueError(f"Bank extraction requires {pin}, found {klt}")
        mask, pex = work / "bank.gds", work / "bank.pex.spi"
        provenance["bank_gds_sha256"] = placed_bank(mask)
        extract_bank(mask, pex, pdk, args.klt, receiver_parasitics_only=True)
        provenance.update(
            klt=klt, bank_pex_sha256=digest(pex), pad_screen_sha256=digest(args.bank_from)
        )
        gates, instance = gates_and_instance(pex)
        # gates_and_instance sorts the eight pass gates before the eight clamps.
        nodes = gate_nodes(gates)
        bank = f'\nVRO vro 0 1.4\n.include "{pex}"\n{instance}'
    else:
        points = list(pad_points())
    cards = {(d, r, c): receiver_cards(pdk, args.reference, args.spef,
                                       diode=d, resistor=r, moscap=c) + bank
             for d, r, c in {pt[2:5] for pt in points}}
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(lambda pt: measure(pt, pdk, cards, nodes, engine), points))
    return rows, provenance


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--spef", type=Path, default=HERE / "device-carrier/receiver.spef")
    parser.add_argument("--ngspice", default="ngspice", help="Simulator binary to run and hash")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--bank-from", type=Path,
                        help="At 1.4 V VRO, check all 16 gates at the pad CSV's adverse cases")
    parser.add_argument("--klt", default="klt")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        rows, provenance = screen(args, Path(tmp))
    with args.report.open("w", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        fields = FIELDS[:6] + FIELDS[-2:] if args.bank_from else FIELDS
        writer.writerow((*fields, *provenance))
        writer.writerows((*row, *provenance.values()) for row in rows)
