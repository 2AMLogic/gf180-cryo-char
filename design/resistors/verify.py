# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14", "klayout-tools==0.9.2"]
# ///
"""Replay the precision-resistor bank: identical streams, cell and bank DRC, LVS, the Kelvin wiring
and the bus landing window over every pin."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import klayout.db as db
from generate import (
    CODES, FORCED, HERE, LIBRARY, METAL1, REPLICAS, SAB, TERMINALS, TOP, generate, options, pin,
    pinned_fill, rows,
)
from layout.selection import landing

KLT = Path(sys.executable).with_name("klt")
NATIVE = ["--engine", "klayout", "--pdk", "gf180mcuD", "--deck-var", "variant=D",
          "--deck-var", "decks=all", "--deck-var", "threads=1"]
LABELS = '[{"name":"m1l","layer":[34,10],"conductor":"m1"},{"name":"m2l","layer":[36,10],"conductor":"m2"}]'
# Metal alone: a terminal may share copper with nothing but its own pin.
METAL = ('[{"name":"m1","layer":[34,0]},{"name":"m2","layer":[36,0]}]',
         '[{"name":"via1","layer":[35,0],"between":["m1","m2"]}]')
# Adding the salicided head (poly2 outside RES_MK, the deck's own contact layer) joins
# exactly the sense and force islands of one end; the body stays out of the stack.
HEADS = ('[{"name":"head","layer":[30,0],"not":[[110,5]]},{"name":"m1","layer":[34,0]},{"name":"m2","layer":[36,0]}]',
         '[{"name":"via1","layer":[35,0],"between":["m1","m2"]},'
         '{"name":"cont","layer":[33,0],"between":["head","m1"]}]')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(args, *, request=None, codes=(0,)):
    proc = subprocess.run(
        [KLT, *args, "--format", "json"],
        cwd=HERE,
        input=json.dumps(request) if request else None,
        capture_output=True,
        text=True,
    )
    if proc.returncode not in codes:
        raise RuntimeError(f"{args[:2]}: {proc.stdout[-900:]} {proc.stderr[-900:]}")
    return json.loads(proc.stdout)


def native_drc(gds, categories):
    report = run(["drc", gds, "--deck", "gf180mcu", "--top", TOP, *NATIVE,
                  "--expect-rule-categories-file", categories])
    checked = report["coverage"]["rules_checked"]
    if report["status"] != "clean" or report["violation_count"] != 0 or len(checked) != 763:
        raise ValueError(f"{gds.parent.name}/{gds.name}: native DRC {report['status']} {report['rule_counts']}")
    return {"status": "clean", "violations": 0, "checked_categories": len(checked),
            "deck": report["provenance"]["deck"]}


def curated_drc(gds):
    report = run(["drc", gds, "--deck", "gf180mcu", "--top", TOP])
    if report["status"] != "clean":
        raise ValueError(f"{gds.parent.name}/{gds.name}: curated DRC {report['rule_counts']}")
    return {"status": "clean", "rules": len(report["coverage"]["rules_checked"])}


def lvs_request(gds, reference):
    return {
        "layout": {"file": str(gds), "deck": "gf180mcu", "top": TOP,
                   "declared_pins": FORCED + ["vss"], "rename_declared_pins": True},
        "reference": {"netlist": str(reference), "top": TOP, "form": "subckt-call", "deck": "gf180mcu"},
        "options": {"flatten_layout": True, "flatten_reference": True, "combine_devices": False,
                    "anchor_top_level_pins": True,
                    "compare_parameters": {"ppolyf_u": ["L", "W"], "ppolyf_u_1k": ["L", "W"]}},
        "portable_paths": True,
    }


def lvs(gds, reference):
    report = run(["lvs", "-"], request=lvs_request(gds, reference))
    counts = report["counts"]
    if report["status"] != "match" or set(counts["nets"].values()) != {33} \
            or set(counts["devices"].values()) != {16} or set(counts["pins"].values()) != {33}:
        raise ValueError(f"{gds.name}: bank LVS {report['status']} {counts}")
    pairs = {(n["layout"].casefold(), n["reference"].casefold())
             for n in report["net_correspondence"] if n["pin"]}
    if pairs != {(n.casefold(), n.casefold()) for n in FORCED + ["vss"]}:
        raise ValueError(f"{gds.name}: pin correspondence differs: {sorted(pairs)[:4]}")
    coverage = {c["class"]: c["compared"] for c in report["device_parameter_coverage"]}
    if coverage != {"ppolyf_u": ["L", "W"], "ppolyf_u_1k": ["L", "W"]}:
        raise ValueError(f"{gds.name}: W/L not compared: {coverage}")
    return counts


def components(gds, stack):
    report = run(["components", gds, "--top", TOP, "--conductors", stack[0], "--vias", stack[1],
                  "--label-layers", LABELS])
    return sorted(tuple(sorted(c["labels"])) for c in report["components"])


def kelvin(gds):
    """Every terminal is its own metal net; every sense joins only its force head."""
    metal, heads = components(gds, METAL), components(gds, HEADS)
    if metal != sorted((n,) for n in TERMINALS + ["vss"]):
        raise ValueError(f"{gds.name}: a terminal shares metal with another net: "
                         f"{[c for c in metal if len(c) != 1][:3]}")
    expected = sorted((pin(c, r, "F" + end), pin(c, r, "S" + end))
                      for r in REPLICAS for c in CODES for end in "12") + [("vss",)]
    if heads != expected:
        raise ValueError(f"{gds.name}: a sense contact misses its force head: {heads[:3]}")
    return {"metal_components": len(metal), "head_pairs": len(heads) - 1}


def fault(gds, dest, name, boxes):
    """A deliberate Metal1 fault drawn over the committed bank; the checks must see it."""
    layout = db.Layout()
    layout.read(str(gds))
    shapes = layout.top_cell().shapes(layout.layer(*METAL1))
    for box in boxes:
        shapes.insert(box)
    path = dest / f"{name}.gds"
    layout.write(str(path), options())
    return path


def kelvin_controls(gds, dest, table, placements):
    cx, dy = placements["456_0"]
    half, length = round(table[456]["w_um"] * 1000) // 2, round(table[456]["l_um"] * 1000)
    controls = {}
    # The deck joins F1 and S1 on one head, so only the Kelvin probe sees the first fault;
    # the bridge across the body also shorts the DUT's two end nets, so LVS sees that one.
    for name, boxes, heads in (
        ("force_sense_strap", [db.Box(cx - half, dy + length + 260, cx - half + 200, dy + length + 1350)], 33),
        ("cross_end_bridge", [db.Box(cx + half + 100, dy - 1350, cx + half + 300, dy + length + 660),
                              db.Box(cx + half - 200, dy + length + 260, cx + half + 300, dy + length + 660),
                              db.Box(cx + half - 200, dy - 1350, cx + half + 300, dy - 950)], 32),
    ):
        path = fault(gds, dest, name, boxes)
        metal = components(path, METAL)
        report = run(["lvs", "-"], request=lvs_request(path, HERE / "pres_bank.spice"), codes=(0, 3))
        controls[name] = {
            "metal_components": len(metal), "head_components": len(components(path, HEADS)),
            "merged_metal_nets": [list(c) for c in metal if len(c) > 1],
            "lvs": report["status"],
        }
        if len(metal) != 64 or controls[name]["head_components"] != heads \
                or report["status"] != ("match" if name == "force_sense_strap" else "mismatch"):
            raise ValueError(f"{name} escaped: {controls[name]}")
    return controls


def pin_boxes(interface):
    """Every declared pin's box, and the first box per name: what the LEF abstract declares."""
    boxes = [db.Box(x0, y0, x1, y1) for _, x0, y0, x1, y1 in interface["pin_boxes_nm"]]
    first = {}
    for name, x0, y0, x1, y1 in interface["pin_boxes_nm"]:
        first.setdefault(name, db.Box(x0, y0, x1, y1))
    return boxes, first


def over_pins(path, boxes, keepout=None):
    """Dummy metal over `boxes` (and under `keepout`, when given) and the metal
    density of the stream at `path`."""
    layout = db.Layout()
    layout.read(str(path))
    top = layout.top_cell()
    dummy = landing.dummy_regions(layout, top)
    hits, shares = landing.covered(boxes, dummy)
    view = {
        "pins_with_dummy": hits,
        "pin_coverage_pct": {layer: [round(min(v), 2), round(max(v), 2)] for layer, v in shares.items()},
        "density_percent": landing.density(layout, top),
        "dummy_um2": {layer: round(region.area() / 1e6, 3) for layer, region in dummy.items()},
    }
    if keepout is not None:
        view["window_under_dummy_um2"] = {layer: round((keepout & region).area() / 1e6, 3)
                                          for layer, region in dummy.items()}
    return view


def landing_evidence(control, committed, interface, track, bounds):
    """The bus landing window at every declared pin: dummy over every pin on the untrimmed
    control, none on the committed stream, and the metal density before and after the cut."""
    boxes, declared = pin_boxes(interface)
    if declared != landing.lef_pins(HERE / "pres_bank.lef"):
        raise ValueError("the LEF pin rectangles differ from the generator's pin boxes")
    keepout = landing.window(boxes, db.Box(*interface["outline_nm"]), track)
    before, after = (over_pins(path, boxes, keepout) for path in (control, committed))
    removed = {layer: round(before["dummy_um2"][layer] - after["dummy_um2"][layer], 3) for layer in after["dummy_um2"]}
    if before["pins_with_dummy"] != len(boxes) or after["pins_with_dummy"] \
            or any(after["window_under_dummy_um2"].values()):
        raise ValueError(f"the landing window is not clear at every pin: {after}")
    low = {layer: pct for layer, pct in after["density_percent"].items() if pct < bounds[layer]}
    if low:
        raise ValueError(f"the trim took a metal under its density bound: {low}")
    return {"clearance_nm": landing.clearance(track), "layers": [list(layer) for layer in landing.DUMMY_METALS],
            "pins": len(boxes), "window_um2": round(keepout.area() * 1e-6, 3), "removed_um2": removed,
            "untrimmed": before, "trimmed": after}


def cell_views(gds, scratch, fill, pdk, categories, table, bounds):
    """A solo macro per code (both replicas in the bank frame) and the cell's bank extraction."""
    views = {}
    for code in CODES:
        solo = scratch / f"solo{code}"
        solo.mkdir()
        interface = generate(solo, fill, scratch, codes=[code])
        report = json.loads((solo / "pres_bank.fill.json").read_text())
        if not report["all_pass"]:
            raise ValueError(f"{code}: solo macro density {[(r['name'], r['total_pct']) for r in report['layers']]}")
        extracted = run(["extract", gds, "--deck", "gf180mcu", "--top", f"pres_{code}",
                         "--pdk", "gf180mcuD", "--pdk-root", pdk.parent, "-o", scratch / f"{code}.spice"])
        device = extracted["devices"]
        row = table[code]
        if len(device) != 1 or device[0]["class"] != row["device"] \
                or (device[0]["params"]["l_um"], device[0]["params"]["w_um"]) != (row["l_um"], row["w_um"]):
            raise ValueError(f"{code}: extraction differs from the map row: {device}")
        stream = solo / "pres_bank.gds"
        boxes, _ = pin_boxes(interface)
        cleared = over_pins(stream, boxes)
        low = {layer: pct for layer, pct in cleared["density_percent"].items() if pct < bounds[layer]}
        if cleared["pins_with_dummy"] or low:
            raise ValueError(f"{code}: solo macro landing window {cleared['pins_with_dummy']} covered, {low}")
        views[str(code)] = {
            "device": device[0]["class"], "l_um": device[0]["params"]["l_um"], "w_um": device[0]["params"]["w_um"],
            "density": {r["name"]: round(r["total_pct"], 2) for r in report["layers"]},
            "native": native_drc(stream, categories), "curated": curated_drc(stream),
            "landing": cleared,
        }
    return views


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--fill-script", type=Path, help="offline copy of the pinned GF180 density-fill script")
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    pdk, table = args.pdk.resolve(), rows()
    committed = HERE / "pres_bank.gds"
    streams = ("pres_bank.gds", "pres_bank.spice", "pres_bank.socket.json", "pres_bank.fill.json")
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        fill = scratch / "fill_partitions.py"
        fill.write_bytes(pinned_fill(args.fill_script))
        categories = scratch / "categories.txt"
        categories.write_text(subprocess.check_output(
            [KLT, "drc", "--deck", "gf180mcu", *NATIVE, "--list-rule-categories"], text=True))
        # Two fresh builds must agree with each other and with the committed streams; a third
        # without the landing trim is the control that must show dummy over every pin.
        builds = []
        for i in range(2):
            builds.append(scratch / f"build{i}")
            builds[-1].mkdir()
            interface = generate(builds[-1], fill, scratch)
        for name in streams:
            fresh = (builds[0] / name).read_bytes()
            if fresh != (builds[1] / name).read_bytes() or fresh != (HERE / name).read_bytes():
                raise ValueError(f"{name} differs from a fresh build")
        control = scratch / "control"
        control.mkdir()
        generate(control, fill, scratch, trim=False)
        bounds = {r["name"]: r["bound"] for r in json.loads((HERE / "pres_bank.fill.json").read_text())["layers"]
                  if r["name"] in landing.METALS}
        socket = run(["socket-check", committed, "--socket", HERE / "pres_bank.socket.json", "--top", TOP])
        if socket["status"] != "pass":
            raise ValueError(f"socket check {socket['status']}: {socket['checks']}")
        lef = scratch / "pres_bank.lef"
        abstract = run(["lef-abstract", committed, "--socket", HERE / "pres_bank.socket.json", "--macro-name", TOP,
                        "--cell-library", LIBRARY, "--pdk", "gf180mcuD", "--pdk-root", pdk.parent, "--top", TOP,
                        "--symmetry", "X Y", "-o", lef])
        if abstract["pin_count"] != len(TERMINALS) + 1 or abstract["unroutable_pins"] \
                or abstract["self_check"]["status"] != "pass":
            raise ValueError(f"abstract covers {abstract['pin_count']} pins: {abstract['self_check']}")
        if lef.read_bytes() != (HERE / "pres_bank.lef").read_bytes():
            raise ValueError("the committed abstract differs from a fresh one")
        # Removing one SAB deletes both replicas of that resistor from extraction.
        layout = db.Layout()
        layout.read(str(committed))
        layout.cell("pres_458").shapes(layout.layer(*SAB)).clear()
        cut = scratch / "sab_cut.gds"
        layout.write(str(cut), options())
        opened = run(["lvs", "-"], request=lvs_request(cut, HERE / "pres_bank.spice"), codes=(3,))
        if opened["status"] != "mismatch" or (opened["counts"]["devices"]["layout"],
                                              opened["counts"]["devices"]["reference"]) != (14, 16):
            raise ValueError(f"the SAB cut escaped LVS: {opened['counts']}")
        results = {
            "gds_sha256": sha(committed),
            "reference_sha256": sha(HERE / "pres_bank.spice"),
            "socket_sha256": sha(HERE / "pres_bank.socket.json"),
            "lef_sha256": sha(HERE / "pres_bank.lef"),
            "fill_sha256": sha(HERE / "pres_bank.fill.json"),
            "outline_nm": interface["outline_nm"],
            "area_um2": interface["outline_nm"][2] * interface["outline_nm"][3] / 1e6,
            "replicas": list(REPLICAS),
            "cells": cell_views(committed, scratch, fill, pdk, categories, table, bounds),
            "bank": {
                "native": native_drc(committed, categories),
                "curated": curated_drc(committed),
                "lvs": lvs(committed, HERE / "pres_bank.spice"),
                "sab_cut_lvs": opened["counts"],
                "kelvin": kelvin(committed),
                "kelvin_controls": kelvin_controls(committed, scratch, table, interface["placements_nm"]),
                "landing": landing_evidence(control / "pres_bank.gds", committed, interface, landing.tracks(), bounds),
                "abstract_pins": abstract["pin_count"],
            },
            "pins_nm": interface["pins_nm"],
        }
    report = HERE / "verification.json"
    if args.record:
        report.write_text(json.dumps(results, indent=2) + "\n")
    elif json.loads(report.read_text()) != results:
        raise ValueError("The physical evidence differs from the recorded results")
    print("Reproduced the bank and eight solo macros: DRC clean, LVS matched, Kelvin wiring proven, "
          "every pin's landing window clear.")


if __name__ == "__main__":
    main()
