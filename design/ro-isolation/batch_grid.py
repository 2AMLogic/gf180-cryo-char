"""Render or reduce the 72 nominal isolation transients with the existing bench."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import measure

PDK = "$PDK_ROOT/gf180mcuD"


def unit_id(point):
    port, process, temp, vro, logic, mode, step, duration = point
    name = f"p{port}_{process}_{temp}c_v{vro}_l{logic}_{mode}_s{step}_d{duration}"
    return name.replace("-", "m").replace(".", "p")


def render(directory):
    directory.mkdir(exist_ok=True, parents=True)
    paths = [
        *measure.HERE.glob("ro_*_read.pex.spice"),
        *measure.ring_clock.RING_LAYOUT.glob("ro_*.pex.spice"),
        measure.routed_ring.CROSSING / "efuse_ls.pex.spice",
    ]
    for path in paths:
        (directory / path.name).write_bytes(path.read_bytes())
    decks = []
    for point in measure.points():
        name = unit_id(point)
        (directory / f"{name}.cir").write_text(measure.bench_deck(point, PDK, local=False))
        decks.append({"id": name, "deck": f"{name}.cir", "outputs": ["wave.dat"], "timeout_s": 1800})
    request = {"backend": "batch", "engine": "ngspice", "models": {"pdk": "gf180mcuD"},
               "decks": decks, "options": {"max_workers": 8, "timeout_s": 1800},
               "batch": {"capacity_wait_s": 600, "job_timeout_s": 3500}}
    (directory / "request.json").write_text(json.dumps(request, indent=2) + "\n")


def reduce(directory):
    report = json.loads((directory / "report.json").read_text())
    by_id = {unit["id"]: unit for unit in report["units"]}
    points = list(measure.points())
    if len(by_id) != len(report["units"]) or set(by_id) != {unit_id(p) for p in points}:
        raise ValueError("Result unit IDs differ from the 72-point isolation grid")
    rows = []
    for point in points:
        name = unit_id(point)
        unit = by_id[name]
        digest = hashlib.sha256(measure.bench_deck(point, PDK, local=False).encode()).hexdigest()
        if unit["status"] != "pass" or digest != unit["deck_sha256"]:
            raise ValueError(f"Missing or mismatched deck for {name}")
        with (directory / name / "wave.dat").open() as stream:
            wave = [tuple(map(float, line.split())) for line in stream]
        _, _, _, vro, logic, mode, _, duration = point
        readings = measure.reduce_waveform(wave, vro, logic, duration, mode)
        rows.append({**dict(zip(measure.INPUTS, point)), **readings})
    with (directory / "measurements.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("render", "reduce"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.action == "render":
        render(args.directory)
    else:
        reduce(args.directory)
