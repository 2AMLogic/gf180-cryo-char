"""Compare core-to-core half-perimeter wirelength at the physical pin labels."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re

import klayout.db as db

from assemble import stream
from check_packing import measure
from prepare_carrier import section
from probe_carrier import placements


def wirelength(nets, offsets):
    total = 0
    for pins in nets:
        positions = [(x + offsets[name][0], y + offsets[name][1]) for name, x, y in pins]
        xs, ys = zip(*positions)
        total += max(xs) - min(xs) + max(ys) - min(ys)
    return total


def compare(gds, routed, lefs, files):
    layout = stream(gds)
    insts = placements(layout, layout.top_cell(), routed, lefs)
    labels = defaultdict(dict)
    master = {}
    origin = {}
    for name, inst in insts.items():
        cell = inst.cell
        if cell.name != "cryo_char_ctrl" and not cell.name.startswith(("dut_", "mim_", "sw_bank_")):
            continue
        master[name] = cell.name
        base = inst.bbox().p1
        origin[cell.name] = (base.x, base.y)
        for layer in (34, 36, 42, 46, 81):
            for sh in cell.shapes(layout.layer(layer, 10)).each():
                if sh.is_text():
                    pt = inst.trans * db.Point(sh.text.x, sh.text.y)
                    labels[name].setdefault(sh.text.string, set()).add((pt.x - base.x, pt.y - base.y))
    nets = []
    for entry in section(routed.read_text(), "NETS").values():
        pins = re.findall(r"\( (\S+) (\S+) \)", entry.split(" + USE ")[0])
        if any(name not in master for name, _ in pins):
            continue
        points = []
        for name, pin in pins:
            access = labels[name].get(pin, set())
            if len(access) != 1:
                raise ValueError(f"Expected one physical pin location at {name}.{pin}")
            points.append((master[name], *next(iter(access))))
        nets.append(points)
    result = {
        "regular_core_nets": len(nets),
        "pin_occurrences": sum(map(len, nets)),
        "current_hpwl_nm": wirelength(nets, origin),
        "candidates": [],
    }
    for path in files:
        geometry = measure(gds, path, 4000)
        with path.open() as f:
            positions = {r["id"]: (int(r["x_nm"]), int(r["y_nm"])) for r in csv.DictReader(f)}
        result["candidates"].append({
            "placement": path.name,
            "bounding_box_open_fraction": geometry["packing"]["open_fraction"],
            "hpwl_nm": wirelength(nets, positions),
        })
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("gds", "routed_def", "lefs"):
        parser.add_argument(field, type=Path)
    parser.add_argument("placements", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.gds, args.routed_def, args.lefs, args.placements), indent=2))
