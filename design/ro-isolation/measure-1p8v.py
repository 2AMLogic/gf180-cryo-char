"""Qualify the oscillator VRO supply-current budget at VRO = 1.8 V (decision 0002, V2A).

Every transient of design/ro-isolation/measure.py's bench is rendered as one deck, the decks
run as a single `klt sim` deck-list request on the batch fleet, and the returned waveforms are
reduced with the same extraction. Subcommands: render, run, reduce, derive.
"""

import argparse
import csv
import gzip
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import subprocess
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = importlib.util.spec_from_file_location("ro_isolation_measure", HERE / "measure.py")
MEASURE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MEASURE)

LIMIT_UA = 0.100
VRO = 1.8
PDK = "gf180mcuD"
PORTS = MEASURE.PORTS
CORNERS = {
    "ff": ("ff", -40, 3.6, 0.015, 600),
    "typical": ("typical", 25, 3.3, 0.05, 1600),
    "ss": ("ss", 125, 3.0, 0.06, 2200),
}
HALF_STEP = {"ff": 0.0075}
MC_SAMPLES = 100
MC_SETS = {
    "ff-mismatch": {
        "corner": "ff",
        "section": "ff",
        "global": 0,
        "mismatch": 1,
        "skew": "",
        "seed": 20261130,
        "ports": (3,),
    },
    "statistical-m40c": {
        "corner": "ff",
        "section": "statistical",
        "global": 1,
        "mismatch": 1,
        "skew": 3,
        "seed": 20261230,
        "ports": PORTS,
    },
}
INPUTS = (
    "set",
    "sample",
    "port",
    "process",
    "temp",
    "vro",
    "logic",
    "mode",
    "step_ns",
    "duration_ns",
    "sw_stat_global",
    "sw_stat_mismatch",
    "mc_skew",
    "seed",
)
MEASURED = (
    "rising_edges",
    "period_min_ns",
    "period_max_ns",
    "frequency_mhz",
    "average_vro_current_ua",
    "output_low_v",
    "output_high_v",
    "translated_low_v",
    "translated_high_v",
    "shifter_ring_supply_ua",
    "shifter_controller_supply_ua",
    "capture_windows",
    "windows_with_one_toggle",
)
COLUMNS = (*INPUTS, "deck", "deck_sha256", *MEASURED, "rx_min", "rx_max")
SOURCES = (
    "design/ro-isolation/measure.py",
    "design/ro-isolation/measure-1p8v.py",
    "design/ro-isolation/ro_7t_read.pex.spice",
    "design/ro-isolation/ro_9t_read.pex.spice",
    "design/ro-isolation/ro_12t_read.pex.spice",
    "design/rings/ro_7t.pex.spice",
    "design/rings/ro_9t.pex.spice",
    "design/rings/ro_12t.pex.spice",
    "design/ro-crossing/efuse_ls.pex.spice",
    "sim/readout/ring_clock.py",
    "sim/readout/routed_ring.py",
    "sim/readout/ring_inputs.json",
    "flow/readout/cryo_char_ctrl.def",
    "flow/readout/cryo_char_ctrl.spef",
    "design/ro-isolation/measurements-1p8v.csv",
)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def unit(
    set_name,
    sample,
    port,
    corner,
    mode,
    section=None,
    step=None,
    duration=None,
    global_=0,
    mismatch=0,
    skew="",
    seed=None,
):
    default_section, temp, logic, default_step, default_duration = CORNERS[corner]
    return (
        set_name,
        sample,
        port,
        default_section if section is None else section,
        temp,
        VRO,
        logic,
        mode,
        default_step if step is None else step,
        default_duration if duration is None else duration,
        global_,
        mismatch,
        skew,
        seed,
    )


def units(samples=MC_SAMPLES):
    out = []
    for corner in CORNERS:
        for port in PORTS:
            for mode in ("isolated", "unloaded", "read"):
                out.append(unit(f"corner-{corner}", "", port, corner, mode))
    for corner, step in HALF_STEP.items():
        for port in PORTS:
            for mode in ("isolated", "unloaded"):
                out.append(unit("step-half", "", port, corner, mode, step=step))
    for seed in (1, 2):
        for port in (3,):
            for mode in ("isolated", "unloaded"):
                out.append(unit(f"control-seed{seed}", "", port, "ff", mode, seed=seed))
    for name, spec in MC_SETS.items():
        for k in range(samples):
            for port in spec["ports"]:
                for mode in ("isolated", "unloaded"):
                    out.append(
                        unit(
                            f"mc-{name}",
                            k,
                            port,
                            spec["corner"],
                            mode,
                            section=spec["section"],
                            global_=spec["global"],
                            mismatch=spec["mismatch"],
                            skew=spec["skew"],
                            seed=spec["seed"] + k,
                        )
                    )
        for mode in ("isolated", "unloaded"):
            out.append(
                unit(
                    f"control-repeat-{name}",
                    0,
                    3,
                    spec["corner"],
                    mode,
                    section=spec["section"],
                    global_=spec["global"],
                    mismatch=spec["mismatch"],
                    skew=spec["skew"],
                    seed=spec["seed"],
                )
            )
    return out


def deck_id(u):
    set_name, sample, port, _, _, _, _, mode, *_ = u
    tag = "x" if sample == "" else f"s{int(sample):03d}"
    return f"{set_name}_{tag}_p{port}_{mode}"


SWITCH = ("L=0.28U", "W=0.42U")


def paired_netlist(family):
    """The bare-ring PEX netlist with two grounded switch-geometry devices inserted where the
    read-ring extraction places its pass and bleed devices. ngspice draws agauss per instance in
    expansion order, so this gives every core device the same mismatch draw as in the read
    netlist at the same seed."""
    read = [
        line
        for line in (HERE / f"ro_{family}_read.pex.spice").read_text().splitlines()
        if line.startswith("X$")
    ]
    position = next(i for i, line in enumerate(read) if all(token in line for token in SWITCH))
    model = read[position].split()[5]
    out, seen = [], 0
    for line in (ROOT / f"design/rings/ro_{family}.pex.spice").read_text().splitlines(keepends=True):
        if line.startswith("X$") and seen == position:
            out += [f"XDUMMY{n} 0 0 0 0 {model} {' '.join(SWITCH)}\n" for n in (1, 2)]
        out.append(line)
        seen += line.startswith("X$")
    return "".join(out)


def deck(u):
    _, _, port, section, temp, _, logic, mode, step, duration, global_, mismatch, skew, seed = u
    family = MEASURE.routed_ring.FAMILIES[port]
    name = "ro_" + family
    paired = seed is not None and mismatch == 1
    tree_load, tree = MEASURE.routed_ring.tree(port, "translated")
    library = MEASURE.routed_ring.LIBRARY
    lines = ["Extracted oscillator, isolation, and routed GF180D divider"]
    if seed is not None:
        lines.append(f".options seed={seed}")
    params = f".param sw_stat_global={global_} sw_stat_mismatch={mismatch}"
    if skew != "":
        params += f" mc_skew={skew}"
    lines += [
        f'.include "$PDK_ROOT/{PDK}/libs.tech/ngspice/design.ngspice"',
        f'.lib "$PDK_ROOT/{PDK}/libs.tech/ngspice/sm141064.ngspice" {section}',
        f'.include "$PDK_ROOT/{PDK}/{MEASURE.ring_clock.cell_path(library)}"',
        '.include "efuse_ls.pex.spice"',
        params,
        f".temp {temp}",
        f"VRO vv 0 {VRO}",
        f"VCTRL vc 0 {logic}",
        f"VEN en 0 PWL(0 0 10n 0 10.2n {VRO})",
        f"VRST rst 0 PWL(0 0 4n 0 4.1n {logic})",
        "VSHIFTLO vv shlo 0",
        "VSHIFTHI vc shhi 0",
    ]
    if mode in ("isolated", "read"):
        lines += [
            f'.include "{name}_read.pex.spice"',
            f"XRING en rx read readb vv 0 {name}_read",
            f"VREAD read 0 {logic if mode == 'read' else 0}",
            f"XINVB read readb vc vc 0 0 {library}__inv_1",
        ]
        raw, receiver = "xring.out", "rx"
    else:
        bare = f"{name}.paired.spice" if paired else f"{name}.pex.spice"
        lines += [f'.include "{bare}"', f"XRING en raw vv 0 {name}"]
        raw, receiver = "raw", "0"
    lines.extend(
        [
            f"XSHIFT {receiver} translated shlo shhi 0 efuse_ls",
            f"XINV q d vc vc 0 0 {library}__inv_1",
            *tree,
            f"CL translated 0 {tree_load}f",
        ]
    )
    vectors = f"v({raw}) v(q) i(VRO) v(translated) i(VSHIFTLO) i(VSHIFTHI) v({receiver if receiver != '0' else 'en'})"
    lines.extend(
        [
            ".options num_threads=1",
            ".control",
            "set wr_singlescale",
            "set numdgt=10",
            f"save {vectors}",
            f"tran {step}n {duration}n",
            f"wrdata wave.dat {vectors}",
            "quit",
            ".endc",
            ".end",
        ]
    )
    return "\n".join(lines) + "\n"


def netlists():
    return [
        ROOT / f"design/rings/ro_{family}.pex.spice" for family in ("7t", "9t", "12t")
    ] + [
        HERE / f"ro_{family}_read.pex.spice" for family in ("7t", "9t", "12t")
    ] + [ROOT / "design/ro-crossing/efuse_ls.pex.spice"]


def render(staging, selected):
    staging.mkdir(parents=True, exist_ok=True)
    for path in netlists():
        (staging / path.name).write_bytes(path.read_bytes())
    paired = {}
    for u in selected:
        family = MEASURE.routed_ring.FAMILIES[u[2]]
        if u[12] is not None and u[11] == 1 and u[7] == "unloaded" and family not in paired:
            text = paired_netlist(family)
            (staging / f"ro_{family}.paired.spice").write_text(text)
            paired[family] = hashlib.sha256(text.encode()).hexdigest()
    digests = {}
    for u in selected:
        text = deck(u)
        (staging / f"{deck_id(u)}.cir").write_text(text)
        digests[deck_id(u)] = hashlib.sha256(text.encode()).hexdigest()
    return {"decks": digests, "paired": paired}


def request(selected, timeout_s, job_timeout_s, workers):
    return {
        "backend": "batch",
        "engine": "ngspice",
        "models": {"pdk": PDK},
        "decks": [
            {
                "id": deck_id(u),
                "deck": f"{deck_id(u)}.cir",
                "outputs": ["wave.dat"],
                "timeout_s": timeout_s,
            }
            for u in selected
        ],
        "options": {"timeout_s": timeout_s, "max_workers": workers},
        "batch": {"capacity_wait_s": 600, "job_timeout_s": job_timeout_s},
    }


def stage(args):
    selected = units(args.samples)
    if args.select:
        selected = [u for u in selected if any(s in deck_id(u) for s in args.select)]
    staging = Path(args.staging)
    rendered = render(staging, selected)
    (staging / "request.json").write_text(
        json.dumps(request(selected, args.timeout_s, args.job_timeout_s, args.workers), indent=1)
        + "\n"
    )
    (staging / "rendered.json").write_text(json.dumps(rendered, indent=1, sort_keys=True) + "\n")
    return selected


def run(args):
    selected = stage(args)
    print(f"Rendered {len(selected)} decks into {args.staging}", flush=True)
    if args.command == "render":
        return
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    cmd = [
        "klt",
        "sim",
        str(Path(args.staging) / "request.json"),
        "--backend",
        "batch",
        "--wait-for-capacity",
        str(args.capacity_wait),
        "--max-units-per-job",
        str(args.units_per_job),
        "--max-concurrent-jobs",
        str(args.concurrent_jobs),
        "-o",
        str(outdir),
        "--report-out",
        str(outdir / "report.json"),
    ]
    if args.dry_run:
        cmd.append("--dry-run")
    if args.resume:
        cmd.append("--resume")
    raise SystemExit(subprocess.run(cmd, check=False).returncode)


def waveform(path):
    return [tuple(map(float, line.split())) for line in Path(path).read_text().splitlines()]


def load(path=None):
    with (path or HERE / "measurements-1p8v.csv").open() as stream:
        return list(csv.DictReader(stream))


PAIR_KEYS = tuple(k for k in INPUTS if k != "mode")


def pair_key(row):
    return tuple(row[key] for key in PAIR_KEYS)


def added_ua(isolated, unloaded):
    return float(isolated["average_vro_current_ua"]) - (
        float(unloaded["average_vro_current_ua"]) - float(unloaded["shifter_ring_supply_ua"])
    )


def pairs(rows):
    groups = {}
    for row in rows:
        if row["mode"] in ("isolated", "unloaded"):
            groups.setdefault(pair_key(row), {})[row["mode"]] = row
    out = []
    for key in groups:
        group = groups[key]
        if "isolated" in group and "unloaded" in group:
            isolated, unloaded = group["isolated"], group["unloaded"]
            inputs = dict(zip(PAIR_KEYS, key))
            out.append(
                {
                    "inputs": inputs,
                    "set": key[0],
                    "sample": key[1],
                    "port": int(key[2]),
                    "process": key[3],
                    "step_ns": float(inputs["step_ns"]),
                    "added_ua": added_ua(isolated, unloaded),
                    "frequency_mhz": float(isolated["frequency_mhz"]),
                    "pairing_ppm": (
                        float(isolated["frequency_mhz"]) / float(unloaded["frequency_mhz"]) - 1
                    )
                    * 1e6,
                    "windows": int(isolated["capture_windows"]),
                }
            )
    order = {"corner-ff": 0, "corner-typical": 1, "corner-ss": 2, "step-half": 3}
    out.sort(
        key=lambda p: (
            order.get(p["set"], 9),
            p["set"],
            p["sample"] if p["sample"] == "" else int(p["sample"]),
            p["port"],
        )
    )
    return out


def stats(values):
    n = len(values)
    mean = sum(values) / n
    sigma = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1)) if n > 1 else 0.0
    return {"n": n, "mean": mean, "sigma": sigma, "min": min(values), "max": max(values)}


def monte_carlo(rows):
    paired = pairs(rows)
    out = {}
    for name, spec in MC_SETS.items():
        selected = [p for p in paired if p["set"] == f"mc-{name}"]
        expected = sorted(spec["seed"] + k for k in range(MC_SAMPLES))
        for port in spec["ports"]:
            mine = [p for p in selected if p["port"] == port]
            if not mine:
                continue
            sample = stats([p["added_ua"] for p in mine])
            frequencies = stats([p["frequency_mhz"] for p in mine])
            out[(name, port)] = {
                **sample,
                "mean_3sigma": sample["mean"] + 3 * sample["sigma"],
                "upper": max(sample["mean"] + 3 * sample["sigma"], sample["max"]),
                "over_limit": sum(p["added_ua"] > LIMIT_UA for p in mine),
                "max_pairing_ppm": max(abs(p["pairing_ppm"]) for p in mine),
                "frequency_sigma_pct": frequencies["sigma"] / frequencies["mean"] * 100,
                "seeds": sorted(int(p["inputs"]["seed"]) for p in mine),
                "expected_seeds": expected,
                "missing_seeds": sorted(set(expected) - {int(p["inputs"]["seed"]) for p in mine}),
            }
    return out


def summary(rows):
    paired = pairs(rows)
    by = {(p["set"], p["process"], p["port"], p["step_ns"]): p for p in paired}
    corners = {}
    for corner, (section, temp, logic, step, duration) in CORNERS.items():
        for port in PORTS:
            key = (f"corner-{corner}", section, port, step)
            if key in by:
                p = by[key]
                corners[(corner, port)] = {
                    "added_ua": p["added_ua"],
                    "frequency_mhz": p["frequency_mhz"],
                    "headroom_ua": LIMIT_UA - p["added_ua"],
                }
    step = {}
    for corner, half in HALF_STEP.items():
        full = CORNERS[corner][3]
        for port in PORTS:
            a, b = by.get((f"corner-{corner}", corner, port, full)), by.get(
                ("step-half", corner, port, half)
            )
            if a and b:
                step[port] = {"full_ua": a["added_ua"], "half_ua": b["added_ua"], "delta_ua": abs(a["added_ua"] - b["added_ua"])}
    mc = monte_carlo(rows)
    verdicts = {}
    for port in PORTS:
        corner_values = [c["added_ua"] for (corner, p), c in corners.items() if p == port]
        sets = {name: mc[(name, port)] for name in MC_SETS if (name, port) in mc}
        if not corner_values or port not in step or not sets:
            continue
        worst_corner = max(corner_values)
        mc_upper = max(s["upper"] for s in sets.values())
        sigma = max(s["sigma"] for s in sets.values())
        uncertainty = step[port]["delta_ua"] + sigma
        worst = max(worst_corner, mc_upper)
        verdicts[port] = {
            "worst_corner_ua": worst_corner,
            "mc_upper_ua": mc_upper,
            "step_delta_ua": step[port]["delta_ua"],
            "mc_sigma_ua": sigma,
            "uncertainty_ua": uncertainty,
            "worst_case_ua": worst,
            "worst_plus_uncertainty_ua": worst + uncertainty,
            "claimed": worst + uncertainty <= LIMIT_UA,
        }
    reads = {}
    for row in rows:
        if row["mode"] == "read":
            reads[(row["set"], int(row["port"]))] = row
    replay = {}
    committed = {}
    with (HERE / "measurements.csv").open() as stream:
        for row in csv.DictReader(stream):
            if row["vro"] == "1.8" and row["mode"] in ("isolated", "unloaded"):
                committed.setdefault(int(row["port"]), {})[row["mode"]] = row
    for port, group in committed.items():
        fresh = by.get(("corner-ff", "ff", port, CORNERS["ff"][3]))
        if fresh and len(group) == 2:
            replay[port] = fresh["added_ua"] - added_ua(group["isolated"], group["unloaded"])
    return {"corners": corners, "step": step, "mc": mc, "verdicts": verdicts, "reads": reads, "replay_delta_ua": replay}


def table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return lines


FAMILY = {0: "7T", 2: "9T", 3: "12T"}
CORNER_LABEL = {"ff": "FF, −40 °C, 3.6 V", "typical": "TT, 25 °C, 3.3 V", "ss": "SS, 125 °C, 3.0 V"}


def derive(rows=None):
    s = summary(rows or load())
    corner_order = lambda key: (list(CORNERS).index(key[0]), key[1])
    lines = table(
        ["Corner", "Port", "Added VRO current (µA)", "Headroom to 0.100 µA (µA)", "Isolated frequency (MHz)", "vs 0.100 µA"],
        [
            [
                CORNER_LABEL[corner],
                f"{port}, {FAMILY[port]}",
                f"{c['added_ua']:.5f}",
                f"{c['headroom_ua']:.5f}",
                f"{c['frequency_mhz']:.3f}",
                "pass" if c["added_ua"] <= LIMIT_UA else "fail",
            ]
            for (corner, port), c in sorted(s["corners"].items(), key=lambda item: corner_order(item[0]))
        ],
    )
    lines += [""] + table(
        ["Port", "Full step (µA)", "Half step (µA)", "\\|Δ\\| (µA)"],
        [
            [f"{port}, {FAMILY[port]}", f"{v['full_ua']:.5f}", f"{v['half_ua']:.5f}", f"{v['delta_ua']:.5f}"]
            for port, v in sorted(s["step"].items())
        ],
    )
    read_rows = []
    for corner, port in sorted(s["corners"], key=corner_order):
        r = s["reads"].get((f"corner-{corner}", port))
        if r:
            ok = int(r["windows_with_one_toggle"]) == int(r["capture_windows"]) > 0
            read_rows.append(
                [
                    CORNER_LABEL[corner],
                    f"{port}, {FAMILY[port]}",
                    r["capture_windows"],
                    r["windows_with_one_toggle"],
                    f"{float(r['rx_min']) * 1e3:.2f}",
                    f"{float(r['rx_max']):.3f}",
                    "pass" if ok else "fail",
                ]
            )
    lines += [""] + table(
        ["Corner", "Port", "Capture windows", "Windows with one toggle", "Receiver min (mV)", "Receiver max (V)", "Capture"],
        read_rows,
    )
    lines += [""] + table(
        [
            "MC set",
            "Port",
            "Samples",
            "Mean (µA)",
            "σ (µA)",
            "Min (µA)",
            "Max (µA)",
            "Mean + 3σ (µA)",
            "Samples > 0.100 µA",
            "Max \\|Δf/f\\| pairing (ppm)",
            "σ(f)/f (%)",
        ],
        [
            [
                name,
                f"{port}, {FAMILY[port]}",
                m["n"],
                f"{m['mean']:.5f}",
                f"{m['sigma']:.5f}",
                f"{m['min']:.5f}",
                f"{m['max']:.5f}",
                f"{m['mean_3sigma']:.5f}",
                m["over_limit"],
                f"{m['max_pairing_ppm']:.1f}",
                f"{m['frequency_sigma_pct']:.2f}",
            ]
            for (name, port), m in sorted(
                s["mc"].items(), key=lambda kv: (list(MC_SETS).index(kv[0][0]), kv[0][1])
            )
        ],
    )
    lines += [""] + table(
        [
            "Port",
            "Worst corner (µA)",
            "MC upper bound (µA)",
            "Step Δ (µA)",
            "MC σ (µA)",
            "Uncertainty (µA)",
            "Worst case + uncertainty (µA)",
            "Verdict at 1.8 V",
        ],
        [
            [
                f"{port}, {FAMILY[port]}",
                f"{v['worst_corner_ua']:.5f}",
                f"{v['mc_upper_ua']:.5f}",
                f"{v['step_delta_ua']:.5f}",
                f"{v['mc_sigma_ua']:.5f}",
                f"{v['uncertainty_ua']:.5f}",
                f"{v['worst_plus_uncertainty_ua']:.5f}",
                "claimed" if v["claimed"] else "not claimed",
            ]
            for port, v in sorted(s["verdicts"].items())
        ],
    )
    replay = []
    for port, delta in sorted(s["replay_delta_ua"].items()):
        fresh = s["corners"][("ff", port)]["added_ua"]
        replay.append([f"{port}, {FAMILY[port]}", f"{fresh:.5f}", f"{fresh - delta:.5f}", f"{delta:+.1e}"])
    lines += [""] + table(["Port", "This record, FF 1.8 V (µA)", "measurements.csv, FF 1.8 V (µA)", "Δ (µA)"], replay)
    return lines, s


def derive_command(args):
    lines, _ = derive()
    print("\n".join(lines))


def reduce(u, rows):
    logic, mode, duration = u[6], u[7], u[9]
    args = SimpleNamespace(voltage=VRO, logic_supply=logic, duration_ns=duration, disabled=False)
    if any(len(row) != 8 or not math.isfinite(row[7]) for row in rows):
        raise ValueError("Invalid receiver waveform")
    measured = MEASURE.ring_clock.measure([row[:7] for row in rows], args, True)
    edges = [t for t in MEASURE.ring_clock.crossings(rows, 1, VRO / 2, True) if t > 10.2e-9]
    samples = (
        [r[7] for r in rows if edges[1] <= r[0] <= edges[-1]] if mode != "unloaded" else [0]
    )
    return {**measured, "rx_min": min(samples), "rx_max": max(samples)}


def collect(args):
    outdir = Path(args.outdir)
    report = json.loads((outdir / "report.json").read_text())
    by_id = {entry["id"]: entry for entry in report["units"]}
    rows, failed = [], []
    for u in units(args.samples):
        name = deck_id(u)
        entry = by_id.get(name)
        wave = outdir / name / "wave.dat"
        if entry is None or entry["status"] != "pass" or not wave.exists():
            failed.append({"deck": name, "status": (entry or {}).get("status", "missing")})
            continue
        try:
            measured = reduce(u, waveform(wave))
        except ValueError as error:
            failed.append({"deck": name, "status": "unmeasured", "message": str(error)})
            continue
        rows.append(
            {
                **dict(zip(INPUTS, u)),
                "deck": name,
                "deck_sha256": entry["deck_sha256"],
                **measured,
            }
        )
    return report, rows, failed


def manifest(report, failed, rendered, shard_map):
    environment = report.get("environment", {})
    remote = environment.get("remote") or {}
    shards = remote.get("shards") or []
    engines = sorted(
        {entry["engine_version"] for entry in report["units"] if entry.get("engine_version")}
    )
    stamps = set()
    for shard in shards:
        stamp = ((shard.get("worker_environment") or {}).get("pdk") or {}).get("stamp_text")
        if stamp:
            stamps.add(stamp)
    return {
        "simulator": "ngspice " + engines[0] if len(engines) == 1 else engines,
        "pdk": PDK,
        "open_pdks": json.loads(MEASURE.ring_clock.PIN_FILE.read_text())["open_pdks"],
        "worker_pdk_stamps": sorted(stamps),
        "worker_pdk_comparison": remote.get("models_lib_comparison"),
        "klt_version": environment.get("klt_version"),
        "max_workers": environment.get("max_workers"),
        "batch": {
            "provider": remote.get("provider"),
            "request_sha256": (shard_map or {}).get("request_sha256"),
            "resumed_units": len((environment.get("resume") or {}).get("resumed_ids") or []),
            "shards": [
                {"job_id": s.get("job_id"), "state": s.get("state"), "units": len(s.get("unit_ids") or [])}
                for s in shards
            ],
        },
        "mc": {
            name: {
                "samples": MC_SAMPLES,
                "base_seed": spec["seed"],
                "seed_rule": ".options seed = base_seed + sample_index",
                "section": spec["section"],
                "sw_stat_global": spec["global"],
                "sw_stat_mismatch": spec["mismatch"],
                "mc_skew": spec["skew"],
                "temp": CORNERS[spec["corner"]][1],
                "logic": CORNERS[spec["corner"]][2],
                "step_ns": CORNERS[spec["corner"]][3],
                "duration_ns": CORNERS[spec["corner"]][4],
                "ports": list(spec["ports"]),
            }
            for name, spec in MC_SETS.items()
        },
        "paired_netlists_sha256": rendered["paired"],
        "deck_sha256": rendered["decks"],
        "units": len(report["units"]),
        "failed_units": failed,
        "sha256": {path: sha256(ROOT / path) for path in SOURCES},
    }


def write(args):
    report, rows, failed = collect(args)
    target = HERE / "measurements-1p8v.csv"
    with target.open("w", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=COLUMNS,
            lineterminator="\n",
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(rows)
    rendered = json.loads((Path(args.staging) / "rendered.json").read_text())
    shard_map_path = Path(args.outdir) / "batch-shards.json"
    shard_map = json.loads(shard_map_path.read_text()) if shard_map_path.exists() else None
    data = manifest(report, failed, rendered, shard_map)
    compressed = HERE / "measurements-1p8v.report.json.gz"
    with compressed.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as stream:
            stream.write(Path(args.outdir, "report.json").read_bytes())
    data["report_sha256"] = sha256(Path(args.outdir) / "report.json")
    data["sha256"]["design/ro-isolation/measurements-1p8v.report.json.gz"] = sha256(compressed)
    (HERE / "measurements-1p8v.manifest.json").write_text(json.dumps(data, indent=2) + "\n")
    print(f"Wrote {len(rows)} rows and {len(failed)} failed units to {target}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("render", "run"):
        p = sub.add_parser(name)
        p.add_argument("--staging", required=True)
        p.add_argument("--samples", type=int, default=MC_SAMPLES)
        p.add_argument("--select", nargs="*", default=[])
        p.add_argument("--timeout-s", type=int, default=2400)
        p.add_argument("--job-timeout-s", type=int, default=3500)
        p.add_argument("--workers", type=int, default=16)
        if name == "run":
            p.add_argument("--outdir", required=True)
            p.add_argument("--units-per-job", type=int, default=105)
            p.add_argument("--concurrent-jobs", type=int, default=6)
            p.add_argument("--capacity-wait", type=int, default=600)
            p.add_argument("--dry-run", action="store_true")
            p.add_argument("--resume", action="store_true")
    p = sub.add_parser("reduce")
    p.add_argument("--staging", required=True)
    p.add_argument("--outdir", required=True)
    p.add_argument("--samples", type=int, default=MC_SAMPLES)
    sub.add_parser("derive")
    args = parser.parse_args()
    {"render": run, "run": run, "reduce": write, "derive": derive_command}[args.command](args)


if __name__ == "__main__":
    main()
