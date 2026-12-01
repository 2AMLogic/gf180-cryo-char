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
import subprocess
import sys
import tempfile
import zipfile

import klayout.db as db

from generate import classify, read_map

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from layout.klt import KLT, native_options, run, sha  # noqa: E402

MAP = HERE.parents[1] / "spec" / "structure-map.md"
WORKERS = 2
ARCHIVE_SHA = "3a2cd00d40a059ade77b36afbeb45bc819e77ca80858668226809e3e932a03e3"
DENSITY_LAYERS = {"COMP": (22, 0), "POLY2": (30, 0), "Metal1": (34, 0), "Metal2": (36, 0),
                  "Metal3": (42, 0), "Metal4": (46, 0), "Metal5": (81, 0), "MetalTop": (53, 0)}
TABLE_BEGIN, TABLE_END = "<!-- codes:begin -->", "<!-- codes:end -->"


def envelope(report, pdk):
    """Render a KLT envelope with the PDK install root recorded as $PDK_ROOT, as the committed decks do."""
    return json.dumps(report, indent=2).replace(str(pdk.parent) + "/", "$PDK_ROOT/") + "\n"


RUN_SPECIFIC = ("ambiguous_sources",)


def reproducible(text):
    """An envelope rendered as envelope() renders it, minus the provenance.pdk fields klt marks run-specific."""
    report = json.loads(text)
    pdk = report.get("provenance", {}).get("pdk")
    if isinstance(pdk, dict):
        for key in RUN_SPECIFIC:
            pdk.pop(key, None)
    return json.dumps(report, indent=2) + "\n"


def store_envelopes(envelopes, record):
    """Under --record write the envelopes in place; on a replay, fail if any differs from its committed file."""
    stale = []
    for name, text in envelopes.items():
        path = HERE / name
        if record:
            path.write_text(text)
        elif not path.exists() or reproducible(path.read_text()) != reproducible(text):
            stale.append(name)
    if stale:
        raise ValueError(f"Envelopes differ from the recorded results: {stale}")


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


def categories(pdk, scratch):
    listing = subprocess.run(
        [KLT, "drc", "--deck", "gf180mcu", *native_options(decks="all,-density"), "--list-rule-categories"],
        capture_output=True, text=True, check=True,
    )
    path = scratch / "categories.txt"
    path.write_text(listing.stdout)
    names = listing.stdout.split()
    if len(names) != len(set(names)):
        raise ValueError("duplicate rule categories")
    return path, names


def drc(gds, top, pdk, manifest):
    curated = run(["drc", str(gds), "--deck", "gf180mcu", "--top", top], codes=(0, 3), cwd=HERE)
    native = run(["drc", str(gds), "--deck", "gf180mcu", "--top", top, *native_options(decks="all,-density"),
                  "--expect-rule-categories-file", str(manifest)], codes=(0, 3), cwd=HERE)
    if native["violation_count"] != len(native["violations"]):
        raise ValueError(f"{top}: truncated native report")
    return curated, native


def lvs_request(family, gds, reference, device_map=None):
    text = Path(reference).read_text()
    pins = re.search(r"^\.SUBCKT \S+ (.*)$", text, re.M)[1].split()
    request = {
        "layout": {"file": str(gds), "deck": "gf180mcu", "top": family, "deck_options": {"metal_top": "11K"},
                   "declared_pins": pins},
        "reference": {"netlist": str(reference), "top": family, "form": "subckt-call", "deck": "gf180mcu"},
        "options": {"flatten_layout": True, "flatten_reference": True, "combine_devices": False,
                    "anchor_top_level_pins": True,
                    "compare_parameters": {"nfet": ["L", "W"], "pfet": ["L", "W"]}},
        "portable_paths": True,
    }
    if device_map:
        request["reference"]["device_map"] = device_map
    return request


def lvs(family, gds, reference, *, device_map=None, fault=False):
    """Run one LVS compare, demand a complete match (or the swapped-geometry property fault) and return its report."""
    report = run(["lvs", "-"], request=lvs_request(family, gds, reference, device_map), codes=(3,) if fault else (0,), cwd=HERE)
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


def runset(family, gds, reference, pdk, dest, *, flavour="nfet_06v0_nvt"):
    """The PDK's own LVS runset, which recognises the native-Vt implant the curated deck cannot."""
    top = "array_" + family
    lines = []
    for line in Path(reference).read_text().splitlines():
        card = re.match(r"^Xc(\d+) (\S+) (\S+) (\S+) (\S+) (\S+) L=(\S+)U W=(\S+)U$", line)
        if card:
            c, d, g, s, b, _, length, width = card.groups()
            line = f"Mc{c} {d} {g} {s} {b} {flavour} m=1 w={float(width) * 1e-6:.3e} l={float(length) * 1e-6:.3e} nf=1"
        elif line.startswith((".SUBCKT", ".ENDS")):
            line = line.lower()
        lines.append(line)
    path = Path(dest)
    path.write_text("\n".join(lines) + "\n")
    request = {"layout": {"file": str(gds), "top": top}, "reference": {"netlist": str(path), "top": top},
               "engine": "klayout-runset", "deck_vars": {"top_lvl_pins": "true"},
               "deck_file": str(pdk / "libs.tech/klayout/tech/lvs/gf180mcu.lvs"), "portable_paths": True}
    return run(["lvs", "-", "--no-progress"], request=request, codes=(0, 3), cwd=HERE)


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


def check_cells(cells, gds, pdk, manifest):
    def one(cell):
        curated, native = drc(gds, cell, pdk, manifest)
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
    cell_results = check_cells(cells, gds, pdk, manifest)
    curated, native = drc(gds, "array_" + family, pdk, manifest)
    if native["status"] != "clean" or native["violation_count"]:
        raise ValueError(f"{family}: the foundry deck reported {native['rule_counts']}")
    envelopes = {f"array_{family}.{name}.json": envelope(report, pdk)
                 for name, report in (("drc-native", native), ("drc-curated", curated))}
    device_map = {"nfet_06v0_nvt": "nfet"} if family == "nnative" else None
    lvs_report = lvs("array_" + family, gds, reference, device_map=device_map)
    counts = lvs_report["counts"]
    envelopes[f"array_{family}.lvs.json"] = envelope(lvs_report, pdk)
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
        report = runset(family, gds, reference, pdk, scratch / "array_nnative.runset.spice")
        plain = runset(family, gds, reference, pdk, scratch / "array_nnative.plain.spice", flavour="nfet_06v0")
        for name, result in (("lvs-runset", report), ("lvs-runset-plain6v", plain)):
            envelopes[f"array_nnative.{name}.json"] = envelope(result, pdk)
        expected = {"nets": len(bank["pins"]), "devices": devices, "pins": len(bank["pins"])}
        if report["status"] != "match" or any(set(report["counts"][k].values()) != {n} for k, n in expected.items()):
            raise ValueError(f"native-Vt runset LVS failed: {report['counts']}")
        if plain["status"] != "mismatch":
            raise ValueError("a plain 6 V NFET reference matched the native-Vt bank")
        runset_result = {"status": report["status"], "counts": report["counts"], "plain_6v_reference": plain["status"],
                         "deck_file": report["provenance"]["runset"]["deck_file"],
                         "deck_sha256": report["provenance"]["runset"]["content_hash"]}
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
        manifest, names = categories(pdk, scratch)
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
    store_envelopes(envelopes, args.record)
    print("Reproduced cell and bank DRC, five LVS matches, five swapped-geometry faults and the native-Vt runset check.")


if __name__ == "__main__":
    main()
