# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14", "klayout-tools==0.9.2"]
# ///
"""Replay cell and bank DRC, bank LVS and the native-Vt runset check, and write the code table.

Every array cell and every assembled bank runs against the foundry's own GF180D deck
(all rule decks except the whole-die density deck) and against the curated deck. Each
bank is compared with the reference netlist generated from the same map rows, with a
swapped-geometry negative control, and the native-Vt bank also against the PDK's LVS runset.
"""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

import klayout.db as db

from generate import THIN_OXIDE_NATIVE_CODES, THIN_OXIDE_NATIVE_MODEL, classify, read_map

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from layout.klt import (  # noqa: E402
    curated_drc, envelope, lvs_request, native_drc, rule_categories, run, sha, store_envelopes,
)

MAP = HERE.parents[1] / "spec" / "structure-map.md"
WORKERS = 2
ARCHIVE_SHA = "3a2cd00d40a059ade77b36afbeb45bc819e77ca80858668226809e3e932a03e3"
DENSITY_LAYERS = {"COMP": (22, 0), "POLY2": (30, 0), "Metal1": (34, 0), "Metal2": (36, 0),
                  "Metal3": (42, 0), "Metal4": (46, 0), "Metal5": (81, 0), "MetalTop": (53, 0)}
TABLE_BEGIN, TABLE_END = "<!-- codes:begin -->", "<!-- codes:end -->"


HOST_TOOLCHAIN = ("klayout_cli",)


def physical(record):
    """Drop the toolchain fields that name the host rather than the evidence, so a replay compares physical results only."""
    toolchain = {k: v for k, v in record["toolchain"].items() if k not in HOST_TOOLCHAIN}
    return {**record, "toolchain": toolchain}


def differing(recorded, fresh, path=""):
    """JSON paths at which a replay differs from the recorded results."""
    if isinstance(recorded, dict) and isinstance(fresh, dict):
        return [p for k in sorted(set(recorded) | set(fresh))
                for p in differing(recorded.get(k), fresh.get(k), k if not path else f"{path}.{k}")]
    if isinstance(recorded, list) and isinstance(fresh, list) and len(recorded) == len(fresh):
        return [p for i, (a, b) in enumerate(zip(recorded, fresh)) for p in differing(a, b, f"{path}[{i}]")]
    return [] if recorded == fresh else [path]


def drc(gds, top, manifest):
    """Both decks on one stream. The cells' native reports come back unread: `check_cells` names
    every cell the foundry deck failed, not the first."""
    curated = curated_drc(gds, top, codes=(0, 3), cwd=HERE)
    native = native_drc(
        gds, top, manifest, decks="all,-density", codes=(0, 3), cwd=HERE, clean=False
    )
    if native["violation_count"] != len(native["violations"]):
        raise ValueError(f"{top}: truncated native report")
    return curated, native


def lvs(family, gds, reference, *, device_map=None, fault=False):
    """Run one LVS compare, demand a complete match (or the swapped-geometry property fault) and return its report."""
    pins = re.search(r"^\.SUBCKT \S+ (.*)$", Path(reference).read_text(), re.M)[1].split()
    request = lvs_request(gds, family, reference, pins, device_map=device_map,
                          compare={"nfet": ["L", "W"], "pfet": ["L", "W"]})
    report = run(["lvs", "-"], request=request, codes=(3,) if fault else (0,), cwd=HERE)
    counts = report["counts"]
    if fault:
        if report["status"] != "mismatch" or report["category_error_counts"].get("device.property", 0) < 2:
            raise ValueError(f"{family}: swapped geometry escaped LVS: {report['category_error_counts']}")
    elif report["status"] != "match" or any(len(set(c.values())) != 1 for c in counts.values()):
        raise ValueError(f"{family}: incomplete LVS: {counts}")
    return report


def swapped(reference, dest):
    """Exchange the W/L of the first and last device so every swapped code must fail."""
    lines = Path(reference).read_text().splitlines()
    cards = [i for i, line in enumerate(lines) if line.startswith("Xc")]
    first, last = lines[cards[0]], lines[cards[-1]]
    tail = lambda line: line[line.index(" nfet_") if " nfet_" in line else line.index(" pfet_"):]
    lines[cards[0]] = first[: len(first) - len(tail(first))] + tail(last)
    lines[cards[-1]] = last[: len(last) - len(tail(last))] + tail(first)
    Path(dest).write_text("\n".join(lines) + "\n")


def _runset_env(scratch):
    """Provide a minimal `pmap` shim on non-Linux hosts so unmodified `gf180mcu.lvs` logger formatting runs."""
    if shutil.which("pmap") is not None:
        return None
    bindir = scratch / "bin"
    bindir.mkdir(exist_ok=True)
    shim = bindir / "pmap"
    shim.write_text("#!/bin/sh\nprintf ' total          0K                                            \\n'\n")
    shim.chmod(0o755)
    return {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"}


def _patched_lvs_deck(pdk, scratch):
    """Copy `gf180mcu.lvs` into `scratch` and add unofficial thin-oxide native NMOS (`nfet_03v3_nvt_unofficial`) extraction."""
    src_dir = pdk / "libs.tech/klayout/tech/lvs"
    unmodified_includes = {
        "rule_decks/mos_derivations.lvs": f"sha256:{sha(src_dir / 'rule_decks/mos_derivations.lvs')}",
        "rule_decks/mos_extraction.lvs": f"sha256:{sha(src_dir / 'rule_decks/mos_extraction.lvs')}",
    }
    lvs_dir = scratch / "lvs_patched_thin_native"
    if not lvs_dir.exists():
        shutil.copytree(src_dir, lvs_dir)
        deriv = lvs_dir / "rule_decks/mos_derivations.lvs"
        deriv_text = deriv.read_text()
        anchor_d = "ngate_nat = ngate_6v_n_dw.and(nat).not(nmos_exclude_)"
        if anchor_d not in deriv_text:
            raise ValueError("unexpected mos_derivations.lvs layout")
        deriv.write_text(
            deriv_text.replace(
                anchor_d,
                anchor_d + "\n"
                "# Unofficial thin-oxide (no Dualgate) Native Vt NMOS gate (not a PDK device)\n"
                "ngate_nat_lv_unofficial = ngate_lv_n_dw.and(nat).not(nmos_exclude_)",
                1,
            )
        )
        extr = lvs_dir / "rule_decks/mos_extraction.lvs"
        extr_text = extr.read_text()
        anchor_e = (
            "extract_devices(mos4('nfet_06v0_nvt'),\n"
            "                { 'SD' => nsd, 'G' => ngate_nat, 'tS' => nsd, 'tD' => nsd, 'tG' => poly2_con, 'W' => sub })"
        )
        if anchor_e not in extr_text:
            raise ValueError("unexpected mos_extraction.lvs layout")
        extr.write_text(
            extr_text.replace(
                anchor_e,
                anchor_e + "\n\n"
                "# Unofficial thin-oxide (no Dualgate) Native Vt NMOS transistor (not a PDK device)\n"
                f"extract_devices(mos4('{THIN_OXIDE_NATIVE_MODEL}'),\n"
                "                { 'SD' => nsd, 'G' => ngate_nat_lv_unofficial, 'tS' => nsd, 'tD' => nsd, 'tG' => poly2_con, 'W' => sub })",
                1,
            )
        )
    patched_includes = {
        "rule_decks/mos_derivations.lvs": f"sha256:{sha(lvs_dir / 'rule_decks/mos_derivations.lvs')}",
        "rule_decks/mos_extraction.lvs": f"sha256:{sha(lvs_dir / 'rule_decks/mos_extraction.lvs')}",
    }
    return lvs_dir / "gf180mcu.lvs", unmodified_includes, patched_includes


def runset(family, gds, reference, pdk, dest, *, flavour="nfet_06v0_nvt", deck_file=None,
           include_thin_native=False, force_all_flavour=False, env=None):
    """Run the PDK `gf180mcu.lvs` runset (unmodified by default, or locally patched when `deck_file` is supplied)."""
    top = "array_" + family
    cards = []
    kept_ports = []
    has_vss = False
    for line in Path(reference).read_text().splitlines():
        card = re.match(r"^Xc(\d+) (\S+) (\S+) (\S+) (\S+) (\S+) L=(\S+)U W=(\S+)U$", line)
        if card:
            c, d, g, s, b, model, length, width = card.groups()
            if model == THIN_OXIDE_NATIVE_MODEL and not include_thin_native:
                continue
            chosen = flavour if (force_all_flavour or model != THIN_OXIDE_NATIVE_MODEL) else model
            cards.append(
                f"Mc{c} {d} {g} {s} {b} {chosen} m=1 w={float(width) * 1e-6:.3e} l={float(length) * 1e-6:.3e} nf=1"
            )
            kept_ports.extend([d, g, s])
            if b == "VSS":
                has_vss = True
            else:
                kept_ports.append(b)
    if has_vss:
        kept_ports.append("VSS")
    lines = [
        f"* {top}: runset reference ({len(cards)} extracted transistors)",
        f".subckt {top} {' '.join(kept_ports)}",
        *cards,
        f".ends {top}",
    ]
    path = Path(dest)
    path.write_text("\n".join(lines) + "\n")
    chosen_deck = deck_file if deck_file is not None else (pdk / "libs.tech/klayout/tech/lvs/gf180mcu.lvs")
    request = {"layout": {"file": str(gds), "top": top}, "reference": {"netlist": str(path), "top": top},
               "engine": "klayout-runset", "deck_vars": {"top_lvl_pins": "true"},
               "deck_file": str(chosen_deck), "portable_paths": True}
    return run(["lvs", "-", "--no-progress"], request=request, codes=(0, 3), cwd=HERE, env=env)


def densities(gds):
    layout = db.Layout()
    layout.read(str(gds))
    top = layout.top_cell()
    area = top.bbox().area()
    return {name: round(db.Region(top.begin_shapes_rec(layout.layer(*layer))).merged().area() / area, 4)
            for name, layer in DENSITY_LAYERS.items()}


def read_archive(archive):
    if archive is None:
        return None
    if sha(archive) != ARCHIVE_SHA:
        raise ValueError("unexpected MPW-5 archive checksum")
    with zipfile.ZipFile(archive) as z:
        return set(z.namelist())


def traced(archive, rows):
    """Selection codes whose NIST transistor module has an IDVG and an IDVD trace."""
    names = read_archive(archive)
    if names is None:
        return {c: r["module"] not in ("nthick", "pthick") and r["ident"] != "pthin/17_6" for c, r in rows.items()}
    traces = {}
    for code, row in rows.items():
        stem = f"MPW-5 Test Tile/transistormodule/{row['ident']}_"
        traces[code] = f"{stem}IDVG.mdm" in names and f"{stem}IDVD.mdm" in names
    return traces


TAP_RULES = {"nplus.enclosing.comp.1", "nplus.space.pcomp.1", "nplus.space.pcomp.far.1",
             "pplus.enclosing.comp.1", "pplus.enclosing.comp.far.1", "pplus.space.ncomp.1"}


def check_cells(cells, gds, manifest):
    def one(cell):
        curated, native = drc(gds, cell, manifest)
        return cell, curated["rule_counts"], native["status"], native["violation_count"]
    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(one, cells))
    if any(s != "clean" or n for _, _, s, n in results):
        raise ValueError(f"{gds.name}: a cell failed the foundry deck: {[(c, s, n) for c, _, s, n in results if s != 'clean']}")
    if any(set(r) - TAP_RULES for _, r, _, _ in results):
        raise ValueError(f"{gds.name}: the curated deck flagged a cell beyond the butted-tap rules")
    bare = Counter()
    for _, rules, _, _ in results:
        bare.update(rules)
    return {
        "curated_rules_per_cell": dict(sorted(Counter(json.dumps(r, sort_keys=True) for _, r, _, _ in results).items())),
        "curated_markers": dict(sorted(bare.items())),
        "native": {"clean": len(results), "total": len(results)},
    }


def check_bank(family, gds, reference, pdk, manifest, scratch, interface):
    bank = interface["banks"][family]
    cells = sorted(bank["cells"])
    cell_results = check_cells(cells, gds, manifest)
    curated, native = drc(gds, "array_" + family, manifest)
    if native["status"] != "clean" or native["violation_count"]:
        raise ValueError(f"{family}: the foundry deck reported {native['rule_counts']}")
    envelopes = {f"array_{family}.{name}.json": envelope(report, pdk.parent)
                 for name, report in (("drc-native", native), ("drc-curated", curated))}
    device_map = {"nfet_06v0_nvt": "nfet", THIN_OXIDE_NATIVE_MODEL: "nfet"} if family == "nnative" else None
    lvs_report = lvs("array_" + family, gds, reference, device_map=device_map)
    counts = lvs_report["counts"]
    envelopes[f"array_{family}.lvs.json"] = envelope(lvs_report, pdk.parent)
    fault = scratch / f"array_{family}-swapped.spice"
    swapped(reference, fault)
    fault_counts = lvs("array_" + family, gds, fault, fault=True, device_map=device_map)["category_error_counts"]
    devices = len(cells)
    if counts["devices"]["matched"] != devices or counts["nets"]["matched"] != len(bank["pins"]):
        raise ValueError(f"{family}: LVS counts differ from the interface: {counts}")
    if curated["rule_counts"] != cell_results["curated_markers"] or set(curated["rule_counts"]) - TAP_RULES:
        raise ValueError(f"{family}: the curated deck flagged the bank beyond its bare foundry cells: {curated['rule_counts']}")
    runset_result = None
    if family == "nnative":
        env = _runset_env(scratch)
        thick_devices = devices - len(THIN_OXIDE_NATIVE_CODES)
        thick_pins = 3 * thick_devices + 1
        report = runset(family, gds, reference, pdk, scratch / "array_nnative.runset.spice", env=env)
        plain = runset(family, gds, reference, pdk, scratch / "array_nnative.plain.spice",
                       flavour="nfet_06v0", env=env)
        patched_deck, unmodified_includes, patched_includes = _patched_lvs_deck(pdk, scratch)
        patched = runset(family, gds, reference, pdk, scratch / "array_nnative.patched.spice",
                         deck_file=patched_deck, include_thin_native=True, env=env)
        patched_all6v = runset(family, gds, reference, pdk, scratch / "array_nnative.patched-all6v.spice",
                               deck_file=patched_deck, include_thin_native=True, force_all_flavour=True, env=env)
        for rep in (report, plain):
            rep["provenance"]["runset"]["include_sha256"] = unmodified_includes
        for rep in (patched, patched_all6v):
            rep["provenance"]["runset"]["unmodified_include_sha256"] = unmodified_includes
            rep["provenance"]["runset"]["patched_include_sha256"] = patched_includes
        for name, result in (
            ("lvs-runset", report),
            ("lvs-runset-plain6v", plain),
            ("lvs-runset-patched", patched),
            ("lvs-runset-patched-all6v", patched_all6v),
        ):
            envelopes[f"array_nnative.{name}.json"] = envelope(result, pdk.parent)
        expected_unmod = {"nets": thick_pins, "devices": thick_devices, "pins": thick_pins}
        if report["status"] != "match" or any(set(report["counts"][k].values()) != {n} for k, n in expected_unmod.items()):
            raise ValueError(f"native-Vt unmodified runset LVS failed: {report['counts']}")
        if plain["status"] != "mismatch":
            raise ValueError("a plain 6 V NFET reference matched the native-Vt bank")
        expected_patched = {"nets": len(bank["pins"]), "devices": devices, "pins": len(bank["pins"])}
        if patched["status"] != "match" or any(set(patched["counts"][k].values()) != {n} for k, n in expected_patched.items()):
            raise ValueError(f"native-Vt patched runset LVS failed: {patched['counts']}")
        if patched_all6v["status"] != "mismatch" or patched_all6v["counts"]["devices"]["matched"] != thick_devices:
            raise ValueError(f"all-6V native reference unexpectedly matched patched thin-oxide native runset: {patched_all6v['counts']}")
        runset_result = {
            "status": report["status"],
            "counts": report["counts"],
            "omitted_thin_oxide_native_codes": sorted(THIN_OXIDE_NATIVE_CODES),
            "plain_6v_reference": plain["status"],
            "deck_file": report["provenance"]["runset"]["deck_file"],
            "deck_sha256": report["provenance"]["runset"]["content_hash"],
            "include_sha256": unmodified_includes,
            "patched_thin_oxide_native": {
                "unofficial_model": THIN_OXIDE_NATIVE_MODEL,
                "status": patched["status"],
                "counts": patched["counts"],
                "thick_oxide_devices": thick_devices,
                "thin_oxide_native_devices": len(THIN_OXIDE_NATIVE_CODES),
                "all_6v_native_reference": patched_all6v["status"],
                "unmodified_include_sha256": unmodified_includes,
                "patched_include_sha256": patched_includes,
            },
        }
    return {
        "gds_sha256": sha(gds), "reference_sha256": sha(reference),
        "outline_nm": bank["outline_nm"], "area_um2": bank["area_um2"],
        "devices": devices, "pins": len(bank["pins"]), "body": bank["body"],
        "lvs": counts, "lvs_swapped_geometry": fault_counts, "lvs_runset": runset_result,
        "drc": {
            "bank": {"curated": {"status": curated["status"], "rules": curated["rule_counts"]},
                     "native": {"status": native["status"], "violations": native["violation_count"],
                                "checked_categories": len(manifest.read_text().split()),
                                "deck": native["provenance"]["deck"]}},
            "cells": cell_results,
        },
        "density": densities(gds),
    }, envelopes


def code_table(rows, interface, traces):
    """Status of every selection code 1-400 against the generated cells."""
    cells = {c["code"]: (family, name, c) for family, b in interface["banks"].items()
             for name, c in b["cells"].items()}
    codes = {}
    for code, row in rows.items():
        status, info = classify(row)
        entry = {"ident": row["ident"], "status": status, "nist_trace": traces[code]}
        if status == "built":
            family, cell, geometry = cells.get(code, (None, None, None))
            if cell is None:
                entry.update(status="cut", reason="no cell was generated for this code")
            else:
                body = "VSS" if family.startswith("n") else f"c{code:03d}_B"
                entry.update(family=family, cell=cell, model=geometry["model"], w_um=geometry["w_um"],
                             l_um=geometry["l_um"], source_pins=dict(re.findall(r"(\d+)=([BGSD])", row["terminals"])),
                             pins={"D": f"c{code:03d}_D", "G": f"c{code:03d}_G", "S": f"c{code:03d}_S", "B": body})
        else:
            entry["reason"] = info
        codes[code] = entry
    return codes


def table(codes):
    lines = ["| Code | NIST module / specimen | GF180 device | Drawn W × L (µm) | Pins D, G, S, B | NIST I–V trace | Status |",
             "|---:|---|---|---|---|---|---|"]
    for code, e in codes.items():
        if e["status"] == "built":
            geometry = f"{e['w_um']:g} × {e['l_um']:g}"
            pins = ", ".join(e["pins"][t] for t in "DGSB")
            trace = "yes" if e["nist_trace"] else "**none**"
            status = "built"
        else:
            geometry = pins = "—"
            trace = "n/a"
            status = f"{e['status']}: {e['reason']}"
        lines.append(f"| {code} | {e['ident']} | {e.get('model', '—')} | {geometry} | {pins} | {trace} | {status} |")
    return lines


def write_table(codes):
    readme = HERE / "README.md"
    text = readme.read_text()
    head, rest = text.split(TABLE_BEGIN)
    _, tail = rest.split(TABLE_END)
    readme.write_text(f"{head}{TABLE_BEGIN}\n\n" + "\n".join(table(codes)) + f"\n\n{TABLE_END}{tail}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--nist-archive", type=Path, help="MPW-5 Test Tile.zip, to derive the no-trace codes")
    args = parser.parse_args()
    if args.record and args.nist_archive is None:
        parser.error("--record requires --nist-archive to verify the per-code trace evidence")
    pdk = args.pdk.resolve()
    os.environ["PDK_ROOT"] = str(pdk.parent)
    interface = json.loads((HERE / "interface.json").read_text())
    rows = read_map()
    traces = traced(args.nist_archive, rows)
    codes = code_table(rows, interface, traces)
    missing = [c for c, e in codes.items() if e["status"] == "built" and not e["nist_trace"]]
    if len(missing) != 113 or any(codes[c]["family"] not in ("nthick", "pthick") and c != 134 for c in missing):
        raise ValueError("the no-trace set disagrees with the map's statement")
    results, envelopes = {}, {}
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        manifest, names = rule_categories(
            scratch / "categories.txt", decks="all,-density", expected=None
        )
        for family, bank in interface["banks"].items():
            results[family], found = check_bank(family, HERE / bank["gds"], HERE / bank["reference"], pdk, manifest,
                                                scratch, interface)
            envelopes.update(found)
    version = run(["version"], cwd=HERE)
    klayout = subprocess.run(["klayout", "-v"], capture_output=True, text=True).stdout.strip()
    record = {
        "toolchain": {"klt": version["version"], "klt_commit": version["git_commit"], "klayout_cli": klayout,
                      "pdk": (pdk / "SOURCES").read_text().strip(),
                      "drc_deck": results["nthin"]["drc"]["bank"]["native"]["deck"],
                      "drc_decks": "all except density: DCF.1b, DCF.1d, PL.8, M1.4-M5.4 and MT.3 are whole-die rules",
                      "rule_categories": len(names),
                      "nist_archive_checked": args.nist_archive is not None},
        "families": results,
        "codes": {str(c): e for c, e in codes.items()},
    }
    report = HERE / "verification.json"
    if args.record:
        report.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
        write_table(codes)
        print(f"Recorded {sum(f['devices'] for f in results.values())} cells and five banks.")
    else:
        recorded = physical(json.loads(report.read_text()))
        if recorded != physical(record):
            raise ValueError(
                f"The physical evidence differs from the recorded results: {differing(recorded, physical(record))}"
            )
    store_envelopes(envelopes, HERE, record=args.record, pdk_root=pdk.parent)
    print("Reproduced cell and bank DRC, five LVS matches, five swapped-geometry faults and the native-Vt runset check.")


if __name__ == "__main__":
    main()
