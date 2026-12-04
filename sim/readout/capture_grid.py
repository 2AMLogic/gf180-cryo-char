"""Stage and reduce the routed oscillator and receiver capture grids for klt sim."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import ring_clock
import routed_ring

ROOT = Path(__file__).resolve().parents[2]
CONTROLLER = ROOT / "flow/readout/routed-ring-capture.csv"
TABLES = {
    "rings": ROOT / "design/rings/measurements.csv",
    "crossing": ROOT / "design/ro-crossing/measurements.csv",
    "unloaded": ROOT / "design/ro-crossing/unloaded.csv",
}
REMOTE_PDK = Path("$PDK_ROOT/gf180mcuD")


def points(source, controller=False):
    # The published tables supply the settings and their stable order. Readings
    # from those tables are never used to reduce a waveform.
    tables = {"controller": CONTROLLER} if controller else TABLES
    for table, path in tables.items():
        with path.open() as stream:
            for i, row in enumerate(csv.DictReader(stream)):
                if row.get("pdk_source", "open_pdks") == source:
                    yield f"{table}-{i:03d}", table, row


def bench(table, row, source):
    mode = row.get("receiver", row.get("crossing", "unloaded"))
    if table == "controller":
        mode = "direct"
    args = SimpleNamespace(
        family=row["family"],
        process=row["process"],
        temperature=int(row.get("temperature_c") or row["temp_c"]),
        voltage=float(row["vro_v"]),
        logic_supply=float(row["logic_v"]) if row.get("logic_v") else None,
        disabled=mode == "disabled",
        extracted_ring=table == "rings",
        wire_ff=0,
        load_ff=0,
        step_ns=float(row["step_ns"]),
        duration_ns=float(row["duration_ns"]),
    )
    cells = None
    crossing = {"schematic": "efuse_ls.spice", "extracted": "efuse_ls.pex.spice"}.get(mode)
    if args.logic_supply:
        args.load_ff, cells = routed_ring.tree(int(row["port"]), "translated" if crossing else "out")
    text = ring_clock.deck(args, REMOTE_PDK, cells, crossing)
    if args.extracted_ring:
        path = ring_clock.RING_LAYOUT / f"ro_{args.family}.pex.spice"
        text = text.replace(f'"{path}"', f'"{path.name}"')
    if source == "wafer-space":
        for filename in json.loads(ring_clock.PIN_FILE.read_text())[source]:
            text = text.replace(str(REMOTE_PDK / filename), Path(filename).name)
    return args, text, crossing is not None


def circuit_files():
    return [*ring_clock.RING_LAYOUT.glob("ro_*.pex.spice"),
            routed_ring.CROSSING / "efuse_ls.pex.spice", routed_ring.CROSSING / "efuse_ls.spice"]


def wafer_files():
    files = json.loads(ring_clock.PIN_FILE.read_text())["wafer-space"]
    # The shuttle model library loads this file by basename in its MIM section.
    files["libs.tech/ngspice/sm141064_mim.ngspice"] = (
        "b7918b5ad4f4dad0ce5cb2fc08114e25b10ff5f9f827754334bb0bdfe2a89767"
    )
    return files


def stage(source, directory, wafer_pdk, controller):
    directory.mkdir(exist_ok=True, parents=True)
    decks = []
    for name, table, row in points(source, controller):
        _, text, _ = bench(table, row, source)
        (directory / f"{name}.cir").write_text(text)
        decks.append({"id": name, "deck": f"{name}.cir", "outputs": ["wave.dat"], "timeout_s": 1800})
    for path in circuit_files():
        (directory / path.name).write_bytes(path.read_bytes())
    if source == "wafer-space":
        if wafer_pdk is None:
            raise ValueError("Supply the pinned wafer.space gf180mcuD directory with --wafer-pdk")
        for filename, digest in wafer_files().items():
            data = (wafer_pdk / filename).read_bytes()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"Wafer PDK digest mismatch for {filename}")
            (directory / Path(filename).name).write_bytes(data)
    request = {"engine": "ngspice", "backend": "batch", "decks": decks,
               "options": {"timeout_s": 1800, "max_workers": 8},
               "batch": {"capacity_wait_s": 600, "job_timeout_s": 3500}}
    if source == "open_pdks":
        request["models"] = {"pdk": "gf180mcuD"}
    (directory / "request.json").write_text(json.dumps(request, indent=2) + "\n")


def reduce(source, outdir, controller):
    report = json.loads((outdir / "report.json").read_text())
    if (report["status"], report["backend"], report["engine"]) != ("pass", "batch", "ngspice"):
        raise ValueError("Expected a successful ngspice batch report")
    units = {unit["id"]: unit for unit in report["units"]}
    cases = list(points(source, controller))
    if len(units) != len(report["units"]) or set(units) != {name for name, _, _ in cases}:
        raise ValueError("Result unit IDs differ from the requested grid")
    expected_includes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in circuit_files()}
    if source == "wafer-space":
        expected_includes.update({Path(f).name: h for f, h in wafer_files().items()})
    output = {}
    for name, table, row in cases:
        args, deck, crossing = bench(table, row, source)
        unit = units[name]
        digest = hashlib.sha256(deck.encode()).hexdigest()
        if (unit["status"] != "pass" or unit["deck_sha256"] != digest
                or "wave.dat" not in unit["outputs"] or unit["missing_outputs"]):
            raise ValueError(f"Missing or mismatched measurement for {name}")
        directory = outdir / name
        receipt = json.loads((directory / "unit.json").read_text())
        if receipt["key"]["deck_sha256"] != digest or receipt["result"]["id"] != name:
            raise ValueError(f"Unit receipt differs from the fleet report for {name}")
        for filename, expected in receipt["key"]["includes"].items():
            if expected_includes.get(filename) != expected:
                raise ValueError(f"Staged circuit or PDK source differs for {name}: {filename}")
        waveform = directory / "wave.dat"
        with waveform.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != receipt["output_sha256"]["wave.dat"]:
                raise ValueError(f"Waveform digest differs from the fleet receipt for {name}")
        with waveform.open() as stream:
            readings = ring_clock.measure([tuple(map(float, line.split())) for line in stream], args, crossing)
        if "wire_ff" in row:
            readings["wire_ff"] = args.load_ff
        if table == "controller":
            readings.update(min_period_ns=readings["period_min_ns"],
                            captures=readings["windows_with_one_toggle"], windows=readings["capture_windows"])
        inputs = {"port", "family", "pdk_source", "receiver", "crossing", "process", "temp_c",
                  "temperature_c", "vro_v", "logic_v", "step_ns", "duration_ns"}
        for key in row.keys() - inputs:
            if key in readings:
                row[key] = readings[key]
            elif row[key]:
                raise ValueError(f"Missing waveform reading {key} for {name}")
        output.setdefault(table, []).append(row)
    for table, rows in output.items():
        with (outdir / f"{table}.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("render", "reduce"))
    parser.add_argument("source", choices=("open_pdks", "wafer-space"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--wafer-pdk", type=Path)
    parser.add_argument("--controller", action="store_true", help="use the five direct-capture PVTs on all eight ports")
    args = parser.parse_args()
    if args.controller and args.source != "open_pdks":
        parser.error("the controller capture table uses open_pdks")
    if args.action == "render":
        stage(args.source, args.directory, args.wafer_pdk, args.controller)
    else:
        reduce(args.source, args.directory, args.controller)
