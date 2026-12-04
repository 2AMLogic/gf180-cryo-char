"""Compare selected, stopped and paired bare-ring currents with all eight VRO branches."""

import argparse
from bisect import bisect_right
import cmath
import json
import math
from pathlib import Path

from measure_receiver_mode import (
    CONTROLS,
    NOMINAL,
    bench_arguments,
    measure_states,
    nominal_report,
)


def current_harmonics(rows, frequency_hz):
    """Peak AC current in three successive cycles, referenced to frequency mode."""
    samples = 1024
    times = [t for t, _ in rows]
    cycles = []
    for cycle in range(3):
        values = []
        for k in range(samples):
            t = 250e-9 + (cycle + k / samples) / frequency_hz
            i = bisect_right(times, t)
            if not 0 < i < len(times):
                raise ValueError("Current trace does not cover three reference cycles")
            t0, a = rows[i - 1]
            t1, b = rows[i]
            values.append(a + (b - a) * (t - t0) / (t1 - t0))
        mean = sum(values) / samples
        peaks = [
            abs(sum((v - mean) * cmath.exp(-2j * math.pi * h * k / samples)
                    for k, v in enumerate(values))) * 2 / samples
            for h in (1, 2)
        ]
        cycles.append(peaks)
    return cycles


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    bench_arguments(parser)
    parser.add_argument("--measurements-report", type=Path)
    parser.add_argument("--nominal-report", type=Path)
    args = parser.parse_args()
    common, runs = measure_states(args, NOMINAL + CONTROLS)
    points = {state: point for state, (point, _) in runs.items()}
    nominal = nominal_report(common, points)
    if args.nominal_report:
        args.nominal_report.write_text(json.dumps(nominal, indent=2) + "\n")

    summary = {
        **common,
        "states": {s: points[s] for s in ("released", "stopped", "bare", "high")},
        "released_minus_stopped_ua": points["released"]["average_vro_current_ua"]
        - points["stopped"]["average_vro_current_ua"],
        "released_minus_paired_ua": nominal["released_minus_bare_ua"],
    }
    if args.measurements_report:
        args.measurements_report.write_text(json.dumps(summary, indent=2) + "\n")

    frequency = points["high"]["frequency_mhz"] * 1e6
    report = {
        **summary,
        "states": {**summary["states"], "feedback_stalled": points["feedback_stalled"]},
        "current_spectrum": {
            "reference_hz": frequency,
            "start_ns": 250,
            "samples_per_cycle": 1024,
            "harmonics": [1, 2],
            "feedback_fault_v": 0.9,
            "peak_ua_by_cycle": {
                s: current_harmonics(runs[s][1], frequency)
                for s in ("released", *CONTROLS)
            },
        },
    }
    args.report.write_text(json.dumps(report, indent=2) + "\n")
