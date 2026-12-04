# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14"]
# ///
"""Rebuild the controller LEF and test its two supplies in a five-macro shuttle floorplan."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import klayout.db as db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from layout.records import sha256_file as sha  # noqa: E402
from flow import reproduce  # noqa: E402

ROUTE = HERE.parent / "readout"
PDK = {"route": "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7", "shuttle": "792ef67037d74c8c51811eab3ce23cf793491296"}
SCL = "gf180mcu_fd_sc_mcu7t5v0"
IMAGE = "openroad/orfs@sha256:bb7f31697fb8466ab61852fc796376cc16d9df38f762ccb733218b8a5e55824b"
# OPENROAD names a pinned binary to run in place of the Docker image: the
# batch fleet has no Docker, and the route's toolchain of record is the one
# that routed the DEF, so the abstract and the floorplan come from it too.
OPENROAD = shutil.which(os.environ["OPENROAD"]) if os.environ.get("OPENROAD") else None
TERMINALS = reproduce.port_count() + 2
LAYERS = {"Metal4": 46, "Via4": 41, "Metal5": 81}
RAILS = ("VDD", "VSS")
MIM_LEF_SHA = "885586bdedc93ed69ae53b7a75a382317edf2ce7d913fc5492858c5f505466a0"
CORE_AREA = ("442.4", "442.96", "3489.92", "4676.56")
DBU_PER_UM = 2000


def openroad_version():
    return subprocess.run([OPENROAD, "-version"], capture_output=True, text=True).stdout.strip()


def run_openroad(work, name, commands, negative=False):
    (work / "run.tcl").write_text(commands)
    if OPENROAD:
        command = [OPENROAD, "-no_init", "-exit", "run.tcl"]
    else:
        command = ["docker", "run", "--rm", "-i", "--platform", "linux/amd64",
                   "-v", f"{work}:/work", "-w", "/work", IMAGE,
                   "/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad",
                   "-no_init", "-exit", "run.tcl"]
    result = subprocess.run(command, cwd=work, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (work / (name + ".log")).write_text(result.stdout)
    if result.returncode and not negative:
        raise ValueError(result.stdout[-1800:])
    if negative:
        if f"NAMED_CONTROLLER_TERMINALS {TERMINALS}" not in result.stdout:
            raise ValueError(result.stdout[-1800:])
        for rail in RAILS:
            if f"Check connectivity failed on {rail}" not in result.stdout:
                raise ValueError(f"Missing no-hook {rail} failure")
    return result.stdout


def ports(path, layout):
    top = layout.top_cell()
    if top is None or top.name != "cryo_char_ctrl" or layout.dbu != 0.001:
        raise ValueError("Unexpected controller GDS")
    lef = path.read_text()
    size = re.search(r"^  SIZE ([.\d]+) BY ([.\d]+) ;$", lef, re.M)
    if not size or top.bbox() != db.Box(0, 0, *(round(float(s) * 1000) for s in size.groups())):
        raise ValueError("LEF outline differs from the routed GDS")
    pins = {}
    for name, body in re.findall(r"^  PIN (\S+)\n(.*?)^  END \1$", lef, re.M | re.S):
        layer = re.findall(r"LAYER (\w+) ;", body)
        rects = [db.Box(*(round(float(v) * 1000) for v in line.split()))
                 for line in re.findall(r"RECT\s+([.\d -]+) ;", body)]
        if name in pins or len(layer) != 1 or not rects:
            raise ValueError(f"Unexpected LEF port {name}")
        pins[name] = layer[0], rects
    labels = {}
    for layer, number in (("Metal2", 36), ("Metal5", 81)):
        idx = layout.layer(number, 10)
        pin_geom = db.Region(top.shapes(idx))
        mask = db.Region(top.begin_shapes_rec(layout.layer(number, 0))).merged()
        actual = Counter(p.bbox().to_s() for p in pin_geom.each() if p.area() == p.bbox().area())
        expected = Counter(b.to_s() for n, boxes in pins.values() if n == layer for b in boxes)
        if actual != expected or sum(actual.values()) != pin_geom.count() or not (pin_geom - mask).is_empty():
            raise ValueError(f"{layer} pin rectangles differ from the stream or lack drawing metal")
        for text in db.Texts(top.shapes(idx)).each():
            point = db.Point(text.x, text.y)
            if text.string in labels or text.string not in pins:
                raise ValueError(f"Unexpected GDS terminal {text.string}")
            n, boxes = pins[text.string]
            if n != layer or not any(b.contains(point) for b in boxes):
                raise ValueError(f"LEF terminal {text.string} misses the routed GDS label")
            labels[text.string] = point
    if len(pins) != TERMINALS or pins.keys() != labels.keys() or any(len(pins[name][1]) < 2 for name in RAILS):
        raise ValueError(f"Missing controller terminal or supply stripe: {len(pins)} of {TERMINALS}")
    return pins


def probe(path, layout, pins):
    meshes = {n: db.Region() for n in LAYERS}
    counts = {rail: {n: 0 for n in LAYERS} for rail in RAILS}
    port_seeds, instances = {}, {}
    with path.open() as f:
        if next(f).split() != ["UNITS", str(DBU_PER_UM)]:
            raise ValueError("Unexpected floorplan database unit")
        for line in f:
            kind, name, *coords = line.split()
            box = db.Box(*map(int, coords))
            if kind == "MACRO":
                if name in instances:
                    raise ValueError(f"Duplicate physical macro {name}")
                instances[name] = box
            elif kind in RAILS and name in meshes:
                meshes[name].insert(box)
                counts[kind][name] += 1
                if name == "Metal5" and box.width() > 3_000_000:
                    port_seeds[kind] = box.center()
            else:
                raise ValueError(f"Unexpected mesh geometry {kind}/{name}")
    if set(instances) != {"cryo_char_ctrl", *(f"mim_{code}_kelvin" for code in range(452, 456))}:
        raise ValueError("The five expected macro outlines are required")
    touching = [name for name, box in instances.items() if name.startswith("mim")
                and any(not (db.Region(box) & mesh).is_empty() for mesh in meshes.values())]
    if touching:
        raise ValueError(f"Mesh touches the outline of {touching[0]}")
    box = instances["cryo_char_ctrl"]
    move = db.ICplxTrans(2, 0, False, db.Vector(box.left, box.bottom))
    top = layout.top_cell()
    if top.bbox().transformed(move) != box:
        raise ValueError("Misplaced or resized controller")
    for name, number in LAYERS.items():
        meshes[name] += db.Region(top.begin_shapes_rec(layout.layer(number, 0))).transformed(move)
    graph = db.LayoutToNetlist("shuttle_power", 0.0005)
    for name, mesh in meshes.items():
        graph.register(mesh, name)
        graph.connect(mesh)
    graph.connect(meshes["Metal4"], meshes["Via4"])
    graph.connect(meshes["Via4"], meshes["Metal5"])
    graph.extract_netlist()

    def component(point):
        net = graph.probe_net(meshes["Metal5"], point)
        if net is None:
            raise ValueError(f"No physical power metal at {point}")
        return net.cluster_id

    if port_seeds.keys() != set(RAILS):
        raise ValueError("Missing parent rail probe location")
    supplies = {rail: component(port_seeds[rail]) for rail in RAILS}
    if supplies["VDD"] == supplies["VSS"]:
        raise ValueError("The physical VDD and VSS grids are shorted")
    reached = {}
    for rail in RAILS:
        ids = [component(move * b.center()) for b in pins[rail][1]]
        if len(set(ids)) != 1:
            raise ValueError(f"Disconnected pair of {rail} controller stripes")
        reached[rail] = next((r for r, ident in supplies.items() if ident == ids[0]), None)
    return reached, {"macro_bboxes_dbu": {n: [b.left, b.bottom, b.right, b.top] for n, b in instances.items()},
                     "mim_outlines_clear": not touching}, counts


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--route-pdk", required=True, type=Path, help="Routed macro gf180mcuD directory")
    p.add_argument("--shuttle-pdk", required=True, type=Path, help="wafer.space gf180mcuD directory")
    p.add_argument("--mim-lef", required=True, type=Path, help="Four Kelvin MIM macros from PR 29")
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--connected-shapes", type=Path, help="save the connected trial's OpenROAD rail geometry")
    args = p.parse_args()
    if sha(args.mim_lef) != MIM_LEF_SHA:
        raise ValueError("Kelvin macro abstract differs from the five-macro floorplan inputs")
    layout = db.Layout()
    gds = ROUTE / "cryo_char_ctrl.gds"
    layout.read(str(gds))
    pins = ports(ROUTE / "cryo_char_ctrl.lef", layout)
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch).resolve()
        shutil.copy(ROUTE / "cryo_char_ctrl.def", work / "ctrl.def")
        shutil.copy(HERE / "floorplan.v", work)
        shutil.copy(args.mim_lef, work / "mim.lef")
        libs = {}
        for mode, root in (("route", args.route_pdk), ("shuttle", args.shuttle_pdk)):
            if not re.search(r"^open_pdks\s+" + PDK[mode] + r"\b", (root / "SOURCES").read_text(), re.M):
                raise ValueError(f"Unexpected {mode} open_pdks revision")
            lib = root / "libs.ref" / SCL
            for file, source in (("tech.lef", lib / "techlef" / (SCL + "__nom.tlef")), ("cells.lef", lib / "lef" / (SCL + ".lef"))):
                shutil.copy(source, work / file)
            run_openroad(work, mode, "read_lef tech.lef\nread_lef cells.lef\nread_def ctrl.def\nwrite_abstract_lef ctrl.lef\n")
            if (work / "ctrl.lef").read_bytes() != (ROUTE / "cryo_char_ctrl.lef").read_bytes():
                raise ValueError(f"The {mode} PDK produced a different macro abstract")
            libs[mode] = {f: sha(work / f) for f in ("tech.lef", "cells.lef", "ctrl.lef")}
        cases, placements, shapes = {}, {}, {}
        for hook in (False, True):
            name = "connected" if hook else "without_macro_grid"
            script = ("set tech_lef tech.lef\nset macro_lef mim.lef\nset controller_lef ctrl.lef\n"
                      "set verilog floorplan.v\nset geometry shapes.txt\n"
                      "set expected_terms " + str(TERMINALS) + "\n"
                      "set core_area {" + " ".join(CORE_AREA) + "}\n"
                      f"set hook {int(hook)}\n" + (HERE / "floorplan.tcl").read_text())
            log = run_openroad(work, name, script, negative=not hook)
            if f"NAMED_CONTROLLER_TERMINALS {TERMINALS}" not in log:
                raise ValueError("OpenROAD did not verify all named controller terminals")
            reached, placements[name], shapes[name] = probe(work / "shapes.txt", layout, pins)
            if any(reached[r] != (r if hook else None) for r in RAILS):
                raise ValueError(f"Unexpected physical supply connection: {reached}")
            cases[name] = reached
        if placements["connected"] != placements["without_macro_grid"]:
            raise ValueError("The two floorplan cases place the macros differently")
        if args.connected_shapes:
            shutil.copyfile(work / "shapes.txt", args.connected_shapes)
        report = {"gds_sha256": sha(gds), "def_sha256": sha(work / "ctrl.def"),
                  "kelvin_lef_sha256": sha(args.mim_lef), "openroad_image": None if OPENROAD else IMAGE,
                  "openroad_binary": openroad_version() if OPENROAD else None,
                  "open_pdks": PDK, "libraries": libs, "named_terminals": len(pins),
                  "signal_pin_rectangles": sum(len(v[1]) for k, v in pins.items() if k not in RAILS),
                  "controller_supply_rectangles": sum(len(pins[r][1]) for r in RAILS), "supply_connections": cases,
                  "inputs_sha256": {"floorplan_tcl": sha(HERE / "floorplan.tcl"), "floorplan_v": sha(HERE / "floorplan.v")},
                  "core_dbu": [round(float(v) * DBU_PER_UM) for v in CORE_AREA], **placements["connected"],
                  "upper_supply_shapes": shapes}
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
