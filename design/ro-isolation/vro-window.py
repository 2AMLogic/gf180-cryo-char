"""Derive the per-VRO added-current record from the committed isolation measurements."""

import argparse
import csv
import importlib.util
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = importlib.util.spec_from_file_location(
    "ro_isolation_measure", HERE / "measure.py"
)
MEASURE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MEASURE)

LIMIT_UA = 0.100
VOLTAGES = ("1.4", "1.8", "2.6", "3.6")
FULL_STEP = {"1.4": "0.025", "1.8": "0.015", "2.6": "0.01", "3.6": "0.005"}
HALF_STEP = {"1.4": "0.0125", "3.6": "0.0025"}
FAST = ("ff", "-40")
BUDGET_ROW = "| RO VRO current | 1 µA assumed | 100 nA |"
KEY = ("process", "temp", "vro", "logic", "step_ns", "port")
COLUMNS = (
    "process",
    "temp",
    "vro",
    "logic",
    "step_ns",
    "port",
    "family",
    "isolated_frequency_mhz",
    "isolated_error_ua",
    "isolated_ceq_ff",
    "isolated_vs_100na",
    "original_frequency_mhz",
    "residual_ua",
    "residual_ceq_ff",
    "residual_vs_100na",
)


def load(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def capacitance_ff(current_ua, voltage_v, frequency_mhz):
    """Equivalent load: µA divided by V · MHz is pF, so a load charged once
    per cycle from the VRO rail draws C · VRO · f."""
    return current_ua / (voltage_v * frequency_mhz) * 1000.0


def bare_oscillator_ua(row):
    return float(row["average_vro_current_ua"]) - float(row["shifter_ring_supply_ua"])


def verdict(current_ua):
    return "pass" if abs(current_ua) <= LIMIT_UA else "fail"


def error_key(row):
    return tuple(
        row[k] if k == "process" else float(row[k])
        for k in MEASURE.INPUTS
        if k != "mode"
    )


def order(key):
    process, temp, vro, logic, step, port = key
    return process, float(temp), float(vro), float(step), int(port)


def record(rows):
    errors = MEASURE.current_errors(rows)
    groups = {}
    for row in rows:
        groups.setdefault(tuple(row[k] for k in KEY), {})[row["mode"]] = row
    out = []
    for key in sorted(groups, key=order):
        group = groups[key]
        if "isolated" not in group:
            continue
        process, temp, vro, logic, step, port = key
        voltage, port = float(vro), int(port)
        isolated = group["isolated"]
        frequency = float(isolated["frequency_mhz"])
        error = errors[error_key(isolated)]
        entry = {
            "process": process,
            "temp": temp,
            "vro": vro,
            "logic": logic,
            "step_ns": step,
            "port": port,
            "family": MEASURE.routed_ring.FAMILIES[port],
            "isolated_frequency_mhz": frequency,
            "isolated_error_ua": error,
            "isolated_ceq_ff": capacitance_ff(error, voltage, frequency),
            "isolated_vs_100na": verdict(error),
            "original_frequency_mhz": "",
            "residual_ua": "",
            "residual_ceq_ff": "",
            "residual_vs_100na": "",
        }
        if "original" in group:
            original = group["original"]
            loaded = float(original["frequency_mhz"])
            residual = (
                float(original["average_vro_current_ua"])
                - float(original["shifter_ring_supply_ua"])
                - bare_oscillator_ua(group["unloaded"])
            )
            entry.update(
                original_frequency_mhz=loaded,
                residual_ua=residual,
                residual_ceq_ff=capacitance_ff(residual, voltage, loaded),
                residual_vs_100na=verdict(residual),
            )
        out.append(entry)
    return out


def ring_residuals(ring_rows):
    """The #27 residual per representative port at FF, −40 °C, 1.4 V, with the
    unloaded control taken as recorded there (no shifter quiescent column)."""
    out = {}
    for port in MEASURE.PORTS:
        split = {
            r["receiver"]: r
            for r in ring_rows
            if int(r["port"]) == port
            and r["process"] == "ff"
            and r["temperature_c"] == "-40"
            and r["vro_v"] == "1.4"
        }
        measured, unloaded = split["extracted"], split["unloaded"]
        out[port] = (
            float(measured["average_vro_current_ua"])
            - float(measured["shifter_ring_supply_ua"])
            - float(unloaded["average_vro_current_ua"])
        )
    return out


def step_sensitivity(record):
    by = {
        (r["process"], r["temp"], r["vro"], r["step_ns"], r["port"]): r for r in record
    }
    return max(
        abs(
            by[(*FAST, vro, half, port)]["isolated_error_ua"]
            - by[(*FAST, vro, FULL_STEP[vro], port)]["isolated_error_ua"]
        )
        for vro, half in HALF_STEP.items()
        for port in MEASURE.PORTS
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write the derived record to CSV")
    args = parser.parse_args()
    rows = record(load(HERE / "measurements.csv"))
    if args.output:
        with args.output.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        return
    expected = load(HERE / "vro-window.csv")
    if len(rows) != len(expected):
        raise ValueError("Record grid differs")
    for fresh, old in zip(rows, expected):
        for key, value in fresh.items():
            matches = (
                math.isclose(value, float(old[key]), rel_tol=1e-9, abs_tol=1e-15)
                if isinstance(value, float)
                else str(value) == old[key]
            )
            if not matches:
                raise ValueError(f"{key}: {old[key]} -> {value}")
    print(
        f"Reproduced {len(rows)} derived rows; "
        f"step sensitivity {step_sensitivity(rows):.6f} µA."
    )


if __name__ == "__main__":
    main()
