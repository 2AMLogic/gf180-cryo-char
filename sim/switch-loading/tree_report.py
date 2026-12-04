"""Reduce `klt sim` reports of the whole-tree selection bench (issue #90) to the per-class loading.

Pure functions over the report JSON and the extracted population; no klt, no
klayout, so the committed evidence replays in CI (`verification/test_tree_loading.py`).
`sim/switch-loading/measure_tree.py` runs the campaign and writes the record
through these; the prose is README.md beside it.
"""

import csv
import math

PADS = ("F1", "S1", "F2", "S2", "F3", "S3", "F4", "S4")
PROCESSES = ("typical", "ff", "ss", "fs", "sf")
TEMPERATURES = (-40, 25, 125)
RAIL = 3.3
POLARITIES = ((0.0, RAIL), (RAIL, 0.0))          # (instrument, far): the rail's charge into the instrument, and out
MC_N = 128
MC_CORNER = ("ff", 125)                          # the committed single-branch controls' worst condition
CALIBRATION = (510, 511)
RESET = -1                                      # a sel_bank no bank has: every tie closes, every control opens
BANK_SHIFT = 4

COLUMNS = ["selection", "process", "temperature_c", "instrument_v", "far_v", "sample", "seed", "mismatch"] + \
          [f"{q}_{p}" for p in PADS for q in ("dc", "re", "im")]


def rows_of(report):
    """One dict per unit: the condition, the sample and its seed, and every
    pad's signed DC, AC real and AC imaginary current in amperes. Any unit
    that did not pass, or any measurement without a value, is an error."""
    rows = []
    for c in report["corners"]:
        if c["status"] != "pass":
            raise ValueError(f"{c['corner_id']}: {c['status']} {[d.get('code') for d in c['diagnostics'][:3]]}")
        values = {m["name"]: m["value"] for m in c["measurements"]}
        if len(values) != 3 * len(PADS) or any(v is None for v in values.values()):
            raise ValueError(f"{c['corner_id']}: a measurement produced no value")
        mc = c.get("monte_carlo") or {}
        rows.append({"process": c["process"], "temperature_c": c["temperature_c"], "instrument_v": c["supply_v"]["VF1"],
                     "far_v": c["supply_v"]["Vfar"], "sample": mc.get("sample_index"), "seed": mc.get("seed"),
                     "mismatch": int(mc.get("mismatch_scale") == 1), "corner_id": c["corner_id"],
                     "sel_bank": c["params"]["sel_bank"], "sel_member": c["params"]["sel_member"],
                     **{f"{q}_{p}": values[f"op.i{p}"] if q == "dc" else values[f"ac.{q}{p}"] for p in PADS for q in ("dc", "re", "im")}})
    return rows


def p95_bound(values):
    """The committed control's distribution-free one-sided upper bound on the
    95th percentile: the k-th smallest of n for the least k with
    P[X_(k) >= q95] >= 0.95 (k = 126 of 128)."""
    n = len(values)
    k = next(k for k in range(1, n + 1) if sum(math.comb(n, i) * 0.95 ** i * 0.05 ** (n - i) for i in range(k)) >= 0.95)
    return sorted(values)[k - 1], k, n


def terminal(row, pin):
    """One selected terminal's loading: what its force instrument reads with a
    high-impedance sense, the force branch and the sense branch together (the
    sense branch's off current has the DUT-side node as its only way out).
    Signed as ngspice reports `i(Vpad)`: positive is current leaving the pad
    node through the instrument, the off branches delivering the rail's
    charge into it."""
    pair = pin[1]
    return {q: row[f"{q}_F{pair}"] + row[f"{q}_S{pair}"] for q in ("dc", "re", "im")}


def magnitude(ac):
    return math.hypot(ac["re"], ac["im"])


def pad_ac(row, pad):
    return math.hypot(row[f"re_{pad}"], row[f"im_{pad}"])


def sign_of(dc):
    return "the rail's charge into the instrument" if dc > 0 else "the instrument's charge into the rail"


def condition(row):
    return {"process": row["process"], "temperature_c": row["temperature_c"],
            "instrument_v": row["instrument_v"], "far_v": row["far_v"]}


def selections(population):
    """The worst code of every class from the extracted population, then the
    calibration codes and the all-open reset, as `(label, sel_bank,
    sel_member, class, code)`."""
    out = [(f"{name}:{e['worst']['code']:03d}", e["worst"]["code"] >> BANK_SHIFT, e["worst"]["code"] & 15, name, e["worst"]["code"])
           for name, e in sorted(population["classes"].items(), key=lambda kv: int(kv[1]["worst"]["code"]))]
    out += [(f"calibration:{code:03d}", code >> BANK_SHIFT, code & 15, "calibration", code) for code in CALIBRATION]
    out.append(("reset", RESET, 0, "reset", 0))
    return out


def labelled(sel, rows):
    """The selection label of every row, from its `(sel_bank, sel_member)`."""
    lookup = {(b, m): s for s, b, m, _, _ in sel}
    if len(lookup) != len(sel):
        raise ValueError(f"two selections share a (sel_bank, sel_member): {sel}")
    return [dict(r, selection=lookup[(r["sel_bank"], r["sel_member"])]) for r in rows]


def summarize(rows, population):
    """Per class: the worst deterministic loading over the grid and the Monte
    Carlo bound at the adverse condition, each at both polarities, against the
    allocation; then the reset and the calibration codes. The figure compared
    is the class's kind, DC for the current classes and AC magnitude for the
    admittance classes, and the worse of the two determinations."""
    groups = {}
    for row in rows:
        groups.setdefault((row["sel_bank"], row["sel_member"]), []).append(row)
    grid = len(PROCESSES) * len(TEMPERATURES) * len(POLARITIES)
    classes = {}
    for name, entry in sorted(population["classes"].items(), key=lambda kv: int(kv[1]["worst"]["code"])):
        code = entry["worst"]["code"]
        group = groups[(code >> BANK_SHIFT, code & 15)]
        pins = [p for p in entry["worst"]["pins"] if p.startswith("F")]
        det = [r for r in group if not r["mismatch"]]
        mc = [r for r in group if r["mismatch"]]
        if len(det) != grid or len(mc) != MC_N * len(POLARITIES) or len({r["seed"] for r in mc}) != MC_N * len(POLARITIES):
            raise ValueError(f"{name}: {len(det)} deterministic and {len(mc)} Monte Carlo units ({grid} and {MC_N * len(POLARITIES)} expected)")

        def figure(term):
            return abs(term["dc"]) if entry["kind"] == "dc" else magnitude(term)

        by_pol = {}
        for inst, far in POLARITIES:
            value, pin, row = max(((figure(terminal(r, p)), p, r) for r in det if r["instrument_v"] == inst for p in pins), key=lambda t: t[0])
            by_pol[f"{inst:g}/{far:g}"] = {"loading_pa": value * 1e12, "terminal": pin[:2], "sign": sign_of(terminal(row, pin)["dc"]),
                                           "corner_id": row["corner_id"], **condition(row)}
        overall = max(by_pol.values(), key=lambda w: w["loading_pa"])
        mc_pol = {}
        for inst, far in POLARITIES:
            subset = [r for r in mc if r["instrument_v"] == inst]
            terms = [terminal(r, max(pins, key=lambda p: figure(terminal(r, p)))) for r in subset]
            dcs, acs = [abs(t["dc"]) for t in terms], [magnitude(t) for t in terms]
            # Keep the recorded moments reproducible across Python's float sum implementations.
            mean = math.fsum(dcs) / len(dcs)
            dc_bound, k, n = p95_bound(dcs)
            ac_bound, _, _ = p95_bound(acs)
            mc_pol[f"{inst:g}/{far:g}"] = {
                "n": n, "rank": k, "dc_mean_pa": mean * 1e12,
                "dc_sigma_pa": (math.fsum((d - mean) ** 2 for d in dcs) / (n - 1)) ** 0.5 * 1e12,
                "dc_signed_mean_pa": math.fsum(t["dc"] for t in terms) / n * 1e12,
                "dc_min_pa": min(dcs) * 1e12, "dc_max_pa": max(dcs) * 1e12, "dc_p95_bound_pa": dc_bound * 1e12,
                "ac_mean_pa": math.fsum(acs) / n * 1e12, "ac_p95_bound_pa": ac_bound * 1e12,
                "seeds": [min(r["seed"] for r in subset), max(r["seed"] for r in subset)]}
        key = "dc_p95_bound_pa" if entry["kind"] == "dc" else "ac_p95_bound_pa"
        mc_worst = max(mc_pol.values(), key=lambda m: m[key])
        loading = max(overall["loading_pa"], mc_worst[key])
        row = next(r for r in det if r["corner_id"] == overall["corner_id"])
        allocation = entry["allocation_pa"]
        # The worst terminal's own off branches, force and sense buses: the count the
        # population gives one pad pair, beside the per-DUT sum the bound reports.
        pair = overall["terminal"][1]
        branches = sum(entry["worst"]["by_bus"][b][k] for b in (f"F{pair}", f"S{pair}") for k in ("isolation_off", "member_off"))
        classes[name] = {
            "class": name, "measurement": entry["measurement"], "kind": entry["kind"], "allocation_pa": allocation,
            "code": code, "bank": entry["worst"]["bank"], "member": code & 15, "pins": list(entry["worst"]["pins"]),
            "off_branches": entry["worst"]["off_branches"], "terminal_off_branches": branches, "by_bus": entry["worst"]["by_bus"],
            "deterministic": {"worst": overall, "by_polarity": by_pol},
            "monte_carlo": {"condition": {"process": MC_CORNER[0], "temperature_c": MC_CORNER[1]}, "by_polarity": mc_pol},
            "loading_pa": round(loading, 4), "ratio": round(loading / allocation, 1), "verdict": "within" if loading <= allocation else "miss",
            "origin": "monte carlo p95 bound" if mc_worst[key] > overall["loading_pa"] else "deterministic worst",
            "per_pad_pa": {p: {"dc": row[f"dc_{p}"] * 1e12, "ac": pad_ac(row, p) * 1e12} for p in PADS},
        }
    others = {}
    for label, key in (("reset", (RESET, 0)), ("calibration:510", (510 >> BANK_SHIFT, 510 & 15)), ("calibration:511", (511 >> BANK_SHIFT, 511 & 15))):
        group = [r for r in groups[key] if not r["mismatch"]]
        if len(group) != grid:
            raise ValueError(f"{label}: {len(group)} units, expected {grid}")
        dc = max(group, key=lambda r: max(abs(r[f"dc_{p}"]) for p in PADS))
        ac = max(group, key=lambda r: max(pad_ac(r, p) for p in PADS))
        others[label] = {
            "units": len(group),
            "dc_corner": {"corner_id": dc["corner_id"], **condition(dc)},
            "pads_dc_pa": {p: dc[f"dc_{p}"] * 1e12 for p in PADS},
            "ac_corner": {"corner_id": ac["corner_id"], **condition(ac)},
            "pads_ac_pa": {p: pad_ac(ac, p) * 1e12 for p in PADS},
        }
    reset = {"dc": max(abs(v) for v in others["reset"]["pads_dc_pa"].values()),
             "ac": max(others["reset"]["pads_ac_pa"].values())}
    for name, c in classes.items():
        # Every branch the reset leaves open is one a selected code also leaves open, so the
        # all-open state cannot load a pad more than the worst selected code does.
        if c["deterministic"]["worst"]["loading_pa"] <= reset[c["kind"]]:
            raise ValueError(f"{name}: the all-open reset loads a pad more than the selected code does")
    return {"classes": classes, "others": others, "reset_below_every_class_pa": reset,
            "population": {k: v for k, v in population.items() if k != "classes"}}


def csv_row(row):
    return {k: ("" if row.get(k) is None else repr(row[k]) if isinstance(row[k], float) else str(row[k])) for k in COLUMNS}


def write_csv(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(csv_row(r) for r in rows)


def read_csv(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))
