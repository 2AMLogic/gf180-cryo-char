# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14", "klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@3c6c55642fdeee22f3c0ef3d5b745d5152c83a1d"]
# ///
"""Simulate the whole extracted selection tree against the readout budget (issue #90).

Both models use the 5,284 extracted transistors of selection_top and the same
ideal pad instruments, decoder controls and adverse-rail ties. The original
transistor-only fleet campaign and its all-off reset replay live beside this
script. The routed/ bench includes the extractor's metal resistors, substrate
capacitors and individual vertical coupling capacitors.

    uv run --script sim/switch-loading/measure_tree.py --pdk "$PDK_ROOT/gf180mcuD"
    uv run --script sim/switch-loading/measure_tree.py --pdk "$PDK_ROOT/gf180mcuD" --routed

Replay verifies the extraction, simulator reports and reductions for the
selected model. --routed --record-screen regenerates the small FF/125 C
comparison. --routed --record submits the five-corner deterministic grid and
the seeded mismatch campaign to the Spot fleet. --dry-run validates their
expansion, --local exercises the local deck controls and --reduce refreshes
the summary from the reports. README.md describes the coverage of each record.
"""

import argparse
import gzip
import hashlib
from contextlib import contextmanager
import io
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
from layout.records import sha256_file as sha  # noqa: E402
from layout.selection import bus_interface, probe  # noqa: E402
from layout.selection import route, switch_banks as banks_module  # noqa: E402
from routed_bench import routed_bench  # noqa: E402
import tree_report as tr  # noqa: E402

KLT = Path(sys.executable).with_name("klt")
# The fleet refuses a client whose major.minor differs from its runner image's
# (0.10.0), so submission and the batch dry run use that release. Extraction,
# local controls and replay stay on the revision pinned in the header.
FLEET_KLT = ("uvx", "--from", "klayout-tools==0.10.0", "klt")
SELECTION = ROOT / "layout/selection"
BENCH = HERE / "tree.spice"
RECORD = HERE / "tree-loading.json"
RESET_REPORT = HERE / "tree-reset.report.json.gz"
RESET_REQUEST = HERE / "tree-reset.request.json"
TOP = "selection_top"
OPEN_PDKS = banks_module.OPEN_PDKS
AC_RMS = 0.01
TIE_ON, TIE_OFF = 1.0, 1e15                      # ohm: tied to the rail, or open
MC_SEED = 20251202
UNITS_PER_JOB = 174                              # the fleet's 3600 s ceiling admits 174 units at timeout_s 20
ROUTED_TIMEOUT_S = 45
ROUTED_UNITS_PER_JOB = 75                        # 75 units x 45 s + 120 s stays under the 3600 s ceiling


# ---------------------------------------------------------------- extraction


def extract(gds, pdk_root, scratch, *, parasitics=False):
    """The flat transistor extraction of the routed top in one `klt extract`
    run: every device with the metal that joins it. The pin-only sibling of
    route.py is not used. Checked here: the device count against the bank
    record, every device at the reference card's geometry, every body on its
    supply, and the connectivity probe on the extracted tree."""
    out = scratch / f"{TOP}.spice"
    proc = subprocess.run([KLT, "extract", str(gds), "--deck", "gf180mcu", "--top", TOP, "--pdk", "gf180mcuD",
                           "--pdk-root", str(pdk_root.parent), "--deck-option", "metal_top=11K",
                           *(["--parasitics"] if parasitics else []), "-o", str(out), "--format", "json"], cwd=HERE, capture_output=True, text=True)
    if proc.returncode:
        raise RuntimeError(f"extract: rc={proc.returncode}\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}")
    report = json.loads(proc.stdout)
    # The filled top carries the banks' density fill on the /4 datatype of every layer;
    # the deck's connectivity graph has no such layer, so it reports each as ignored.
    fill = [x for x in report["ignored_layers"] if x["datatype"] != 4]
    if report["status"] != "extracted" or fill or report["dead_metal"]:
        raise ValueError(f"{TOP}: extraction {report['status']}, ignored non-fill layers {fill}, "
                         f"dead metal {report['dead_metal'][:2]}")
    switches = sum(len(b["switches"]) for b in json.loads((SELECTION / "switch-banks.json").read_text())["banks"].values())
    if report["device_count"] != 2 * switches or report["device_counts"] != {"nfet": switches, "pfet": switches}:
        raise ValueError(f"{TOP}: {report['device_counts']}, expected {switches} NFETs and as many PFETs")
    geometry = banks_module.geometry_of(report, banks_module.switch_reference())
    bodies = sorted({d["nets"]["b"] for d in report["devices"]
                     if (d["class"] == "nfet" and d["nets"]["b"] != "vss") or (d["class"] == "pfet" and not d["nets"]["b"].startswith("vdd"))})
    if bodies:
        raise ValueError(f"{TOP}: bodies off their supply: {bodies[:4]}")
    model = banks_module.model_of(report)
    violations = probe.run(model, bus_interface.load())
    if violations:
        raise ValueError(f"the flat extraction fails the probe: {violations[:4]}")
    return report, model, {"devices": report["device_count"], "nets": report["net_count"], "switches": len(model["switches"]),
                           "geometry": geometry, "netlist_sha256": report["netlist_sha256"],
                           "klt": report["provenance"]["klt_version"], "klt_git_commit": report["provenance"]["klt_git_commit"],
                           "klayout": report["provenance"]["klayout_version"], "pdk": report["pdk"]["version"], "probe": violations}


def suffixed(model):
    """The same tree with every bank's global bus a node of its own (`F1@05`,
    the name route.py's model gives it), which is what `population` counts
    isolation switches by. The flat extraction has the real trunk, one net
    carrying every bank; only the count needs the copy."""
    switches = []
    for s in model["switches"]:
        s = dict(s)
        for end, other in (("a", "b"), ("b", "a")):
            m = re.match(r"^([FS][1-4])_B(\d{2})$", s[end])
            if m and s[other] == m[1]:
                s[other] = f"{m[1]}@{m[2]}"
        switches.append(s)
    return {"nets": model["nets"], "switches": switches}


# ---------------------------------------------------------------- bench


def bench(report):
    """The `klt sim` circuit body: the extracted transistors on the bench.

    Nets keep their contract names. The supplies and the member controls join
    by name, as the die's grid and the decoder join them (`vdd`, `vss`,
    `men<m>`, `men_b<m>`); each bank's enable is its own net, `ben{NN}` /
    `ben_b{NN}`. The report names every bank's `ben` net alike (the SPICE
    text tells them apart as `ben$N`; the device list does not), so an
    enable's bank is read from the isolation switch it gates: the switch's
    local-bus terminal, `F1_B28`, names it. The `ben` label itself sits
    beside its bank's outline, not inside it, so a position lookup would file
    it under the neighbour. The selected code is two parameters: every
    control and every tie is an expression of `sel_bank` and `sel_member`,
    which the request's `corners.params` axis sets. A bank-local bus is tied
    to the rail unless its bank is selected; a DUT pin unless its code is."""
    name = {}
    for net in report["nets"]:
        labels = sorted({p["text"] for p in net["label_positions_um"]})
        if "|" in net["name"]:                       # the 511 straps: one node, the F and the S label
            name[net["name"]] = next(l for l in labels if l.startswith("F"))
        else:
            name[net["name"]] = labels[0] if labels else net["name"]
    enables = {}
    for net in report["nets"]:
        for label in {p["text"] for p in net["label_positions_um"]} & {"ben", "ben_b"}:
            enables.setdefault(label, set()).add(net["net_id"])
    banks = sorted({int(m[1]) for net in name.values() if (m := re.match(r"^[FS][1-4]_B(\d{2})$", net))})
    if any(len(enables.get(label, ())) != len(banks) for label in ("ben", "ben_b")):
        raise ValueError(f"enable nets {({k: len(v) for k, v in enables.items()})} do not number {len(banks)}, one per bank")
    used = sorted(set(name.values()) | {f"{label}{b:02d}" for label in ("ben", "ben_b") for b in banks})
    lines = [
        "* Whole-tree loading bench of the analog selection path (issue #90): the transistors klt extract",
        "* reads from layout/selection/routing.gds (selection_top), every pad on an ideal instrument, every",
        "* inactive terminal on the adverse rail through its tie. Generated by sim/switch-loading/measure_tree.py.",
        ".param sel_bank=1 sel_member=0",
        ".param sw_stat_global=0 sw_stat_mismatch=0",
    ]
    lines += [f"V{p} {p} 0 0" for p in tr.PADS]
    lines += ["Vfar far 0 3.3", "Vvdd vdd 0 3.3", "Vvss vss 0 0"]
    for b in banks:
        lines.append(f"Vben{b:02d} ben{b:02d} 0 {{sel_bank == {b} ? 3.3 : 0}}")
        lines.append(f"Vben_b{b:02d} ben_b{b:02d} 0 {{sel_bank == {b} ? 0 : 3.3}}")
    for m in range(16):
        lines.append(f"Vmen{m:02d} men{m:02d} 0 {{sel_member == {m} ? 3.3 : 0}}")
        lines.append(f"Vmen_b{m:02d} men_b{m:02d} 0 {{sel_member == {m} ? 0 : 3.3}}")
    ties = {"local": 0, "dut": 0}
    for net in used:
        local = re.match(r"^([FS][1-4])_B(\d{2})$", net)
        dut = re.match(r"^[FS][1-4]_(\d{3})$", net)
        if local:
            lines.append(f"Rtie_{net} {net} far {{sel_bank == {int(local[2])} ? {TIE_OFF:g} : {TIE_ON:g}}}")
            ties["local"] += 1
        elif dut:
            code = int(dut[1])
            lines.append(f"Rtie_{net} {net} far {{sel_bank == {code >> 4} && sel_member == {code & 15} ? {TIE_OFF:g} : {TIE_ON:g}}}")
            ties["dut"] += 1
    enabled = 0
    for i, d in enumerate(report["devices"]):
        n = name.__getitem__
        gate = n(d["nets"]["g"])
        if gate in ("ben", "ben_b"):
            local = [n(d["nets"][t]) for t in ("s", "d") if re.match(r"^[FS][1-4]_B\d{2}$", n(d["nets"][t]))]
            if len(local) != 1:
                raise ValueError(f"{gate} gates a switch whose local bus is {local}")
            gate = f"{gate}{local[0][-2:]}"
            enabled += 1
        lines.append(f"X{'n' if d['class'] == 'nfet' else 'p'}{i} {n(d['nets']['d'])} {gate} {n(d['nets']['s'])} "
                     f"{n(d['nets']['b'])} {d['class']}_03v3 L=1U W=1U AS=0.5P AD=0.5P PS=3U PD=3U")
    if enabled != 2 * ties["local"]:
        raise ValueError(f"{enabled} enable-gated devices, expected two per isolation switch ({ties['local']})")
    return "\n".join(lines) + "\n", {"banks": len(banks), "nets": len(used), "ties": ties, "devices": len(report["devices"])}


def bench_components(text):
    """The generated flat deck has a preamble followed by numbered X instances."""
    lines = text.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if line.startswith("X")), len(lines))
    devices = []
    for line in lines[start:]:
        instance, terminals_and_model = line.split(" ", 1)
        if not re.fullmatch(r"X[np]\d+", instance):
            raise ValueError(f"unexpected transistor instance {instance}")
        devices.append(terminals_and_model)
    return lines[:start], sorted(devices)


def verify_inputs(committed, sources, extraction, text, bench_path):
    recorded = committed["sources"]
    expected = recorded.copy()
    expected_extraction = committed["extraction"].copy()
    if "layout_replay" in committed:
        replay = committed["layout_replay"]
        for key in ("routing_gds_sha256", "bench_sha256"):
            expected[key] = replay[key]
        expected_extraction["netlist_sha256"] = replay["netlist_sha256"]
        if bench_components(text) != bench_components(bench_path.read_text()):
            raise ValueError("the re-extracted circuit differs from the simulated bench")
    if sha(bench_path) != recorded["bench_sha256"]:
        raise ValueError("the simulated bench changed")
    # routing.json is a consumer: it embeds this campaign record's digest.
    for key in expected.keys() - {"routing_record_sha256"}:
        if sources[key] != expected[key]:
            raise ValueError(f"{key} moved under the committed record")
    if extraction != expected_extraction:
        raise ValueError("the extraction moved under the committed record")


# ---------------------------------------------------------------- requests


def request(kind, selections, *, routed=False, common_mode_only=False):
    """One `klt sim` request over the committed bench. `corners.params` zips
    `sel_bank` with `sel_member` (one point per selection), `corners.supply_v`
    moves the eight instruments against the far rail (both polarities), and
    the analysis steps solve the operating point and the 10 kHz admittance of the
    same elaborated circuit, so one Monte Carlo sample's DC and AC see one
    die. The Monte Carlo varies mismatch only (`sw_stat_global` stays 0) with
    the PDK's own per-instance switch at its nominal sigma."""
    req = {
        "netlist": BENCH.name,
        "netlist_source": "extracted",
        "models": {"pdk": "gf180mcuD", "lib": "libs.tech/ngspice/sm141064.ngspice",
                   "param_file": "libs.tech/ngspice/design.ngspice"},
        "corners": {
            "process": list(tr.PROCESSES) if kind == "corners" else [tr.MC_CORNER[0]],
            "temperature_c": list(tr.TEMPERATURES) if kind == "corners" else [tr.MC_CORNER[1]],
            "supply_v": {"Vfar": [far for _, far in tr.POLARITIES], **{f"V{p}": [v for v, _ in tr.POLARITIES] for p in tr.PADS}},
            "params": {"sel_bank": [b for b, _ in selections], "sel_member": [m for _, m in selections]},
        },
        "analysis_steps": [
            {"name": "op", "analysis": {"kind": "op", "args": ""},
             "measurements": [{"name": f"i{p}", "expr": f"i(V{p})", "unit": "A"} for p in tr.PADS]},
            {"name": "ac", "analysis": {"kind": "ac", "args": "lin 1 10k 10k"}, "alter": {f"V{p}.ac": AC_RMS for p in tr.PADS},
             "measurements": [{"name": f"{q}{p}", "expr": f"-{q}(i(V{p}))", "unit": "A"} for p in tr.PADS for q in ("re", "im")]},
        ],
        "measurements": [],
        "options": {"timeout_s": 20, "ngspice_init": ["set numdgt=12"],
                    "ngspice_options": {"abstol": 1e-17, "gmin": 1e-18, "reltol": 1e-6}},
    }
    if not common_mode_only:
        ac = req["analysis_steps"][1]
        # Pair 1 is the gate, top plate or anode. Specify every other pad's
        # AC ground explicitly. Each step retains the same DC bias and sample.
        req["analysis_steps"].append(dict(ac, name="common"))
        ac["alter"] = {f"V{p}.ac": AC_RMS if p in ("F1", "S1") else 0.0 for p in tr.PADS}
    if routed:
        # Star resistance legs carry currents set by tiny voltage differences.
        # The routed screen uses 10 ppm relative tolerance and the control's
        # 10 aA absolute tolerance and 1e-18 S junction conductance.
        req["options"]["timeout_s"] = 180
        req["options"]["ngspice_options"]["reltol"] = 1e-5
    if kind == "montecarlo":
        req["monte_carlo"] = {"n": tr.MC_N, "seed": MC_SEED, "vary": "mismatch", "mismatch_scale": 1,
                              "seed_scope": "point", "quantiles": [50, 95]}
    return req


def routed_campaign_solver(req):
    """Solver settings of the routed fleet requests (issue #307). The screen
    and the local deck check keep `request`'s own.

    The extracted metal has resistors down to 1 mohm. With the default SPARSE
    solver and a 10 aA `abstol`, points with the measured pads at 3.3 V did not
    converge: 19 of the first 95 units hit the 180 s limit. KLU alone, and a
    looser `abstol` alone at 1e-15, left a probed case unsolved; KLU with a
    10 fA `abstol` solved the four probed cases in about 10 s each. `abstol` is
    a convergence tolerance, above the 5 fA design target of the DC classes,
    so a DC reading near that target is not resolved by these runs."""
    req["options"]["timeout_s"] = ROUTED_TIMEOUT_S
    req["options"]["ngspice_init"] = [*req["options"]["ngspice_init"], "option klu"]
    req["options"]["ngspice_options"]["abstol"] = 1e-14
    return req


# ---------------------------------------------------------------- running


def klt(args, *, cwd=HERE, codes=(0,), client=(KLT,)):
    proc = subprocess.run([*client, *args], cwd=cwd, capture_output=True, text=True)
    text = proc.stdout.strip()
    envelope = json.loads(text) if text.startswith("{") else None
    if proc.returncode not in codes or envelope is None:
        raise RuntimeError(f"klt {' '.join(args[:2])}: rc={proc.returncode}\n{proc.stdout[-3000:]}\n{proc.stderr[-3000:]}")
    return envelope


@contextmanager
def campaign_inputs(bench_path, text, paths, requests):
    # Reports record repository-relative input paths. Use the final names and
    # restore previous input bytes if simulation or reduction fails.
    inputs = {bench_path: text, **{paths[k]: json.dumps(r, indent=1) + "\n" for k, r in requests.items()}}
    previous = {path: path.read_bytes() if path.exists() else None for path in inputs}
    try:
        for path, value in inputs.items():
            path.write_text(value)
        yield
    except BaseException:
        for path, value in previous.items():
            if value is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(value)
        raise


def simulate_fleet(wait, jobs, paths, units_per_job, *, resume=False):
    """Both requests as one `--batch-set` on the fleet, `--wait-for-capacity`
    on every member and two retries of a capacity refusal. A job's bound is
    `timeout_s x units`, so each request is split into shards the 3600 s
    ceiling admits, `jobs` of them in flight; the member directories and
    shard maps land under `.klt/sim/` beside the requests. `resume` reads those
    maps, collects finished shards and submits only the rest."""
    envelope = klt(["sim", "--batch-set", *(str(p) for p in paths.values()), "--wait-for-capacity", str(wait),
                    "--capacity-retries", "2", "--max-units-per-job", str(units_per_job), "--max-concurrent-jobs", str(jobs),
                    "--max-in-flight", "2", "--format", "json", *(["--resume"] if resume else [])], codes=(0, 3, 4), client=FLEET_KLT)
    reports = {}
    for member in envelope["requests"]:
        if not member.get("report"):
            raise RuntimeError(f"fleet request failed: {member}")
        kind = next(k for k, p in paths.items() if p.name.removesuffix(".request.json") in Path(member["report"]).parts)
        reports[kind] = json.loads(Path(member["report"]).read_text())
    return envelope, reports


def trimmed(kind, selection, *, n=3, scale=1.0, routed=False):
    """One selection at one condition, both polarities, for the local deck
    check; the Monte Carlo form with `n` samples at `scale`."""
    req = request(kind, [(selection[1], selection[2])], routed=routed)
    req["corners"]["process"], req["corners"]["temperature_c"] = [tr.MC_CORNER[0]], [tr.MC_CORNER[1]]
    req["options"]["timeout_s"] = max(120, req["options"]["timeout_s"])
    if kind == "montecarlo":
        req["monte_carlo"].update(n=n, mismatch_scale=scale)
    return req


def deck_check(sel, directory, text, pdk_root, *, routed=False):
    """The local controls, a handful of units on the local backend: the deck
    solves and every measurement parses; mismatch at nominal sigma moves the
    loading from seed to seed; mismatch scaled to zero holds it fixed (the
    `klt sim` determinism control). Returns the timings and the readings."""
    worst = next(s for s in sel if s[3] == "fet_substrate")
    (directory / BENCH.name).write_text(text)
    out = {}
    for label, kind, n, scale in (("deck", "corners", 0, 1.0), ("mismatch", "montecarlo", 3, 1.0), ("nominal", "montecarlo", 3, 0.0)):
        path = directory / f"{label}.request.json"
        path.write_text(json.dumps(trimmed(kind, worst, n=n, scale=scale, routed=routed)))
        envelope = klt(["sim", str(path), "--backend", "local", "--pdk-root", str(pdk_root.parent), "--format", "json",
                        "--report-out", str(directory / f"{label}.report.json")], cwd=directory, codes=(0, 3))
        rows = tr.rows_of(envelope)
        per_pol = {}
        for inst, far in tr.POLARITIES:
            per_pol[f"{inst:g}/{far:g}"] = [tr.terminal(r, "F1_016")["dc"] for r in rows if r["instrument_v"] == inst]
        mc = envelope["environment"].get("monte_carlo") or {}
        out[label] = {"units": len(rows), "runtime_s": [c["runtime_s"] for c in envelope["corners"]], "F1_S1_dc_a": per_pol,
                      "family_mismatch": mc.get("family_mismatch"), "mismatch_param": mc.get("mismatch_param"),
                      "seeds": [(c.get("monte_carlo") or {}).get("seed") for c in envelope["corners"]]}
        if label == "mismatch" and not all(len(set(v)) == len(v) for v in per_pol.values()):
            raise ValueError(f"mismatch at nominal sigma does not move the loading: {per_pol}")
        if label == "nominal" and not all(len(set(v)) == 1 for v in per_pol.values()):
            raise ValueError(f"mismatch scaled to zero still moves the loading: {per_pol}")
    return out


def gzip_bytes(data):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as g:
        g.write(data)
    return buf.getvalue()


def read_report(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def screen_record(directory, elements, results):
    return {"model": "extracted metal star resistance, capacitance to powered substrate and vertical coupling",
            "routing_gds_sha256": sha(SELECTION / "routing.gds"), "bench_sha256": sha(directory / BENCH.name),
            "request_sha256": sha(directory / "screen.request.json"), "report_sha256": sha(directory / "screen.report.json.gz"),
            "elements": elements, **results}


def screen_evidence(directory, text, req, sel, population, built, pdk_root, *, record):
    bench_path = directory / BENCH.name
    request_path = directory / "screen.request.json"
    report_path = directory / "screen.report.json.gz"
    summary_path = directory / "screen.json"
    if record:
        with campaign_inputs(bench_path, text, {"screen": request_path}, {"screen": req}):
            with tempfile.TemporaryDirectory() as tmp:
                report = klt(["sim", str(request_path), "--backend", "local-parallel", "--max-workers", "4",
                              "--pdk-root", str(pdk_root.parent), "--format", "json",
                              "--report-out", str(Path(tmp) / "screen.json")], cwd=directory)
            results = tr.screen_summary(sel, report, population)
            report_path.write_bytes(gzip_bytes(json.dumps(report, indent=1).encode()))
    else:
        if bench_path.read_text() != text or json.loads(request_path.read_text()) != req:
            raise ValueError("routed screening inputs differ from the extracted bench or the request")
        check = klt(["sim", "--check", str(report_path), "--root", str(ROOT), "--format", "json"], codes=(0, 3))
        if check["status"] != "match":
            raise ValueError(f"routed screening report failed verification: {check.get('diagnosis')}")
        results = tr.screen_summary(sel, read_report(report_path), population)
    summary = screen_record(directory, built["metal_rc"], results)
    if record:
        summary_path.write_text(json.dumps(summary, indent=1) + "\n")
    elif json.loads(summary_path.read_text()) != summary:
        raise ValueError("routed screening summary differs from the solved cases")
    print(f"Verified {summary['units']} routed screening cases")


def environment_of(reports):
    mc = reports["montecarlo"]["environment"]
    build = mc.get("engine_build") or {}
    remote = {}
    for kind, rep in reports.items():
        r = rep["environment"].get("remote") or {}
        remote[kind] = {k: r.get(k) for k in ("job_ids", "split", "shard_count", "max_concurrent_jobs", "image_profile", "runner_compatibility") if k in r}
        remote[kind]["fleet"] = [{"job_id": f.get("job_id"), "instance_type": f.get("instance_type"), "state": f.get("state"),
                                  "runner_klt_version": f.get("runner_klt_version")} for f in r.get("fleet", [])]
    return {"engine_version": mc.get("engine_version"), "engine_host": mc.get("engine_host"),
            "engine_build": {k: build.get(k) for k in ("version_banner", "binary_sha256", "probe")},
            "backend": mc.get("backend"), "ngspice_init": mc.get("ngspice_init"), "ngspice_options": mc.get("ngspice_options"),
            "monte_carlo": mc.get("monte_carlo"), "pdk": mc.get("pdk"), "remote": remote}


# ---------------------------------------------------------------- main


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True, help="pinned gf180mcuD directory")
    parser.add_argument("--routed", action="store_true", help="use the extracted metal RC bench under routed/")
    parser.add_argument("--record-screen", action="store_true", help="record the 28-point routed FF/125 C comparison locally")
    parser.add_argument("--record", action="store_true", help="run the fleet campaign and rewrite the record")
    parser.add_argument("--resume", action="store_true", help="with --record, continue from the shard maps under .klt/sim/")
    parser.add_argument("--reduce", action="store_true", help="re-derive the record from the committed reports; run nothing")
    parser.add_argument("--dry-run", action="store_true", help="validate both requests and report their expansion; submit nothing")
    parser.add_argument("--local", action="store_true", help="development: the deck check and determinism controls on the local backend")
    parser.add_argument("--jobs", type=int, default=4, help="shard jobs in flight at once on the fleet")
    parser.add_argument("--wait", type=int, default=600, help="--wait-for-capacity seconds")
    args = parser.parse_args()
    pdk_root = args.pdk.resolve()
    if OPEN_PDKS not in (pdk_root / "SOURCES").read_text():
        raise ValueError("the PDK is not the pinned open_pdks revision")
    routed = args.routed or args.record_screen
    directory = HERE / "routed" if routed else HERE
    bench_path, record_path = directory / BENCH.name, directory / RECORD.name
    paths = {k: directory / f"tree-{k}.request.json" for k in ("corners", "montecarlo")}
    report_paths = {k: directory / f"tree-{k}.report.json.gz" for k in paths}
    samples = directory / "tree-samples.csv"
    interface = bus_interface.load()
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        report, model, extraction = extract(SELECTION / "routing.gds", pdk_root, scratch, parasitics=routed)
        text, built = bench(report)
        if routed:
            preamble = text.split("\nX", 1)[0] + "\n"
            text = routed_bench(report, (scratch / f"{TOP}.spice").read_text(), preamble)
            built["metal_rc"] = {k: report["parasitics"][k] for k in ("r_count", "c_count", "cc_count")}
        population = route.population(suffixed(model), interface)
    sel = tr.selections(population)
    check_inputs = not (args.record or args.dry_run or args.local or args.record_screen)
    committed = json.loads(record_path.read_text()) if check_inputs and record_path.exists() else {}
    if args.reduce and not committed:
        parser.error(f"no full campaign to reduce in {directory.name}")
    reset_replay = committed.get("reset_replay")
    corners = [(b, 0 if reset_replay and b == tr.RESET else m) for _, b, m, _, _ in sel]
    legacy = bool(reset_replay)  # The archived transistor campaign predates the pair-1 AC step.
    requests = {"corners": request("corners", corners, routed=routed, common_mode_only=legacy),
                "montecarlo": request("montecarlo", [(b, m) for _, b, m, c, _ in sel if c not in ("reset", "calibration")],
                                      routed=routed, common_mode_only=legacy)}
    if routed:
        requests = {kind: routed_campaign_solver(req) for kind, req in requests.items()}
        if args.record_screen or (check_inputs and not args.reduce):
            screen = request("corners", [(b, m) for _, b, m, _, _ in sel], routed=True)
            screen["corners"].update(process=[tr.MC_CORNER[0]], temperature_c=[tr.MC_CORNER[1]])
            screen_evidence(directory, text, screen, sel, population, built, pdk_root, record=args.record_screen)
            if args.record_screen or not committed:
                # Publish the exact inputs the fleet worker can submit even
                # while the routed campaign is still awaiting capacity.
                for kind, req in requests.items():
                    expected = json.dumps(req, indent=1) + "\n"
                    if args.record_screen and not record_path.exists():
                        paths[kind].write_text(expected)
                    elif paths[kind].read_text() != expected:
                        raise ValueError(f"{paths[kind].name} differs from the generated fleet request")
                return 0
    sources = {"routing_gds_sha256": sha(SELECTION / "routing.gds"), "routing_record_sha256": sha(SELECTION / "routing.json"),
               "interface_sha256": sha(bus_interface.JSON), "switch_reference_sha256": sha(ROOT / "spec/switch-reference.spice"),
               "bench_sha256": hashlib.sha256(text.encode()).hexdigest(),
               "requests_sha256": {k: hashlib.sha256(json.dumps(r, indent=1).encode() + b"\n").hexdigest() for k, r in requests.items()},
               "open_pdks_commit": OPEN_PDKS, "klt": extraction["klt"], "klt_git_commit": extraction["klt_git_commit"], "klayout": extraction["klayout"]}
    if check_inputs:
        verify_inputs(committed, sources, extraction, text, bench_path)
        for kind, req in requests.items():
            if paths[kind].read_text() != json.dumps(req, indent=1) + "\n":
                raise ValueError(f"tree-{kind}.request.json differs from the request rebuilt from the tree")
        if reset_replay:
            if (sha(RESET_REPORT) != reset_replay["report_sha256"] or sha(RESET_REQUEST) != reset_replay["request_sha256"]
                    or json.loads(RESET_REQUEST.read_text()) != request("corners", [(tr.RESET, tr.RESET)], common_mode_only=True)):
                raise ValueError("all-off reset request or report changed")
    if args.dry_run or args.local:
        # The request names the bench beside it, so both go into one directory.
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / BENCH.name).write_text(text)
            if args.dry_run:
                for kind, req in requests.items():
                    # No --pdk-root on batch: the runner resolves gf180mcuD from its own store,
                    # which the fleet pins to the same open_pdks revision as this repo.
                    path = Path(tmp) / paths[kind].name
                    path.write_text(json.dumps(req, indent=1) + "\n")
                    envelope = klt(["sim", str(path), "--dry-run", "--format", "json"], cwd=tmp, client=FLEET_KLT)
                    print(f"{kind}: {envelope['status']}, {envelope['unit_count']} units, backend {envelope['backend']}, "
                          f"first {envelope['units'][0]['corner_id']}")
            if args.local:
                print(json.dumps(deck_check(sel, Path(tmp), text, pdk_root, routed=routed), indent=1))
        return 0
    if args.record:
        with campaign_inputs(bench_path, text, paths, requests):
            envelope, reports = simulate_fleet(args.wait, args.jobs, paths, ROUTED_UNITS_PER_JOB if routed else UNITS_PER_JOB, resume=args.resume)
            rows = tr.campaign_rows(sel, reports)
            tr.summarize(rows, population)
            for kind, rep in reports.items():
                if rep["status"] not in ("pass", "characterized"):
                    raise ValueError(f"{kind}: klt sim status {rep['status']}")
            for kind, rep in reports.items():
                report_paths[kind].write_bytes(gzip_bytes(json.dumps(rep, indent=1).encode()))
        base = {"sources": sources, "extraction": extraction, "bench": built, "selections": [list(s) for s in sel],
                "environment": environment_of(reports), "units": {k: len(r["corners"]) for k, r in reports.items()},
                "set": {k: envelope.get(k) for k in ("status", "refused_codes", "job_ids")}}
    elif args.reduce:
        # The record is a function of the committed reports; re-derive it after a change to
        # the reduction alone. The sources must not have moved, and the replay still guards it.
        reports = {k: read_report(path) for k, path in report_paths.items()}
        rows = tr.campaign_rows(sel, reports, read_report(RESET_REPORT) if reset_replay else None)
        base = {k: committed[k] for k in ("sources", "extraction", "layout_replay", "reset_replay") if k in committed}
        base.update(bench=built, selections=[list(s) for s in sel], environment=environment_of(reports),
                    units={k: len(r["corners"]) for k, r in reports.items()}, set=committed["set"])
    if args.record or args.reduce:
        record = {"schema_version": 2, "model": "routed metal RC" if routed else "transistor-only",
                  "method": "whole-tree klt sim of the extracted selection tree: deterministic grid "
                  "and seeded mismatch Monte Carlo, per class against the allocation of spec/selection-readout.md", **base,
                  **tr.summarize(rows, population)}
        record_path.write_text(json.dumps(record, indent=1) + "\n")
        tr.write_csv(samples, rows)
        print(f"recorded {RECORD.name}: {record['units']}; " + "; ".join(
            f"{n} {c['loading_pa']} pA vs {c['allocation_pa']} ({c['verdict']})" for n, c in record["classes"].items()))
        return 0
    for kind, path in (dict(report_paths, reset=RESET_REPORT) if reset_replay else report_paths).items():
        check = klt(["sim", "--check", str(path), "--root", str(ROOT), "--format", "json"], codes=(0, 3))
        if check.get("status") != "match":
            raise ValueError(f"{kind}: klt sim --check {check.get('status')} {check.get('diagnosis')}")
    rows = tr.campaign_rows(sel, {k: read_report(p) for k, p in report_paths.items()}, read_report(RESET_REPORT) if reset_replay else None)
    again = tr.summarize(rows, population)
    if again != {k: committed[k] for k in again}:
        raise ValueError("the record re-derived from the committed reports differs from tree-loading.json")
    if tr.read_csv(samples) != [tr.csv_row(r) for r in rows]:
        raise ValueError("tree-samples.csv differs from the committed reports")
    print(f"Replayed the whole-tree campaign: {len(rows)} units, reports intact")
    return 0


if __name__ == "__main__":
    sys.exit(main())
