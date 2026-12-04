"""Repair the 108 pad landings and two grounded Via4 pairs on the populated carrier."""

import argparse
import json
from pathlib import Path
import re
import tempfile

import klayout.db as db

from assemble import STACK, digest, on_stream_grid, parse_components, route_masks, stream
from layout.carrier import lef_files_in
from layout.selection import route
from prepare_carrier import rectangle, section, write_section

FINDINGS = Path(__file__).with_name("findings-93-five-macro-precheck.json")
STRAP = re.compile(r"NEW Metal2 8000 \+ SHAPE STRIPE \( (\d+) (\d+) \) \( (\d+) (\d+) \)")
VIA = re.compile(r"NEW Metal([234]) 0 \+ SHAPE STRIPE \( (\d+) (\d+) \) (\S+)")
STRIPE = re.compile(r"Metal4 10000 \+ SHAPE STRIPE \( (\d+) (\d+) \) \( (\d+) (\d+) \)")


def north_south_landing(x, y, width_um, stripes):
    """Fit a 4 µm strap inside the pad finger and outside nearby Metal4 mesh stripes."""
    # The ring is 25 µm wide. Account for stripes that terminate at either edge.
    edges = [(a - 5000, a + 5000) for a, b, c, d in stripes
             if a == c and min(b, d) - 50000 <= y <= max(b, d) + 50000]
    allowance = round(1000 * width_um) - 4000
    for count, half_width in ((4, 900), (2, 280)):
        clearance = half_width + 560  # 0.28 µm metal spacing, in half-nanometres
        candidates = {x, *(lo - clearance for lo, hi in edges), *(hi + clearance for lo, hi in edges)}
        for candidate in sorted(candidates, key=lambda value: (abs(x - value), value)):
            if abs(candidate - x) <= allowance and all(
                candidate + clearance <= lo or hi <= candidate - clearance for lo, hi in edges
            ):
                return candidate, count
    raise ValueError(f"No legal landing within the pad finger at {(x, y)}")


def finger_widths(lefs, master, pin):
    data = (lefs / (master + ".lef")).read_text().split("  PIN " + pin + "\n", 1)[1]
    port = data.split("  END " + pin + "\n", 1)[0]
    boxes = [tuple(map(float, coords.split())) for coords in
             re.findall(r"LAYER Metal2 ;\n        RECT ([.\d ]+) ;", port)]
    widths = [right - left for left, _, right, top in boxes if top == 350 and right - left >= 9.5]
    if len(widths) != 6:
        raise ValueError(f"Expected six supply fingers on {master}.{pin}")
    return widths


def landing(lines, site, master, width_um, stripes):
    x, y = [2 * v for v in site["via_centre_nm"]]
    wire = STRAP.fullmatch(lines[0].strip())
    endpoints = [(int(wire[1]), int(wire[2])), (int(wire[3]), int(wire[4]))]
    endpoints.remove((x, y))
    px, py = endpoints[0]
    layer = int(site["ring_layer"][-1])
    cuts = []
    for level, line in enumerate(lines[1:], 2):
        via = VIA.fullmatch(line.strip())
        suffix = "10_60_10_60" if level == 4 else "0_60_10_60"
        if not via or via.groups() != (str(level), str(x), str(y), f"Via{level}_2X2_{suffix}_H_H"):
            raise ValueError(f"Unexpected {site['pad']} finger {site['finger']} landing")
        cuts.append([level, 4])
    if len(cuts) != layer - 2 or (px == x) != (layer == 5) or (py == y) != (layer == 4):
        raise ValueError(f"Invalid supply strap geometry at {(x, y)}")
    if layer == 5:
        x, count = north_south_landing(x, y, width_um, stripes)
        px = x
        cuts = [[2, 4], [3, count], [4, count]]
    dx = 900 * ((x > px) - (x < px))
    dy = 900 * ((y > py) - (y < py))
    result = [f"NEW Metal2 8000 + SHAPE STRIPE ( {px} {py} ) ( {x} {y} )",
              f"NEW Metal2 8000 + SHAPE STRIPE ( {x} {y} ) ( {x + dx} {y + dy} )"]
    for level, count in cuts:
        suffix = "10_60_10_60" if level == 4 else "0_60_10_60"
        name = f"Via{level}_2X2_{suffix}_H_H" if count == 4 else f"Via{level}_2CUT_V"
        result.append(f"NEW Metal{level} 0 + SHAPE STRIPE ( {x} {y} ) {name}")
    pin = master.removeprefix("gf180mcu_fd_io__").upper()
    if pin != "D" + site["net"]:
        raise ValueError(f"Wrong supply pad master {master} for {site['net']}")
    return result, {"pad_m2": [px, py], "ring": [x, y], "ring_layer": site["ring_layer"], "cuts": cuts}


def repaired(definition, components, lefs):
    sites = json.loads(FINDINGS.read_text())["findings"]["V2.3b"]["locations"]
    by_point = {tuple(2 * value for value in s["via_centre_nm"]): s for s in sites}
    special = section(definition, "SPECIALNETS")
    pads = {}
    stripes = [tuple(map(int, box)) for rail in ("VDD", "VSS") for box in STRIPE.findall(special[rail])]
    widths = {}
    for rail in ("VDD", "VSS"):
        lines = special[rail].splitlines()
        result = []
        i = 0
        while i < len(lines):
            line = lines[i]
            i += 1
            if not STRAP.fullmatch(line.strip()):
                result.append(line)
                continue
            via = VIA.fullmatch(lines[i].strip()) if i < len(lines) else None
            site = by_point.pop((int(via[2]), int(via[3])), None) if via else None
            if not site or site["net"] != rail:
                raise ValueError(f"Unrecognized or previously repaired {rail} finger at {line.strip()}")
            count = int(site["ring_layer"][-1]) - 2
            master = components[site["pad"]][0]
            if master not in widths:
                widths[master] = finger_widths(lefs, master, "D" + rail)
            wires, finger = landing([line, *lines[i:i + count]], site, master, widths[master][site["finger"]], stripes)
            i += count
            result.extend("      " + wire for wire in wires)
            info = pads.setdefault(site["pad"], {"net": rail, "master": master,
                                   "pin": "D" + rail, "fingers": [None] * 6})
            info["fingers"][site["finger"]] = finger
        special[rail] = "\n".join(result)
    if by_point or len(pads) != 18 or any(None in p["fingers"] for p in pads.values()):
        raise ValueError("Missing one or more of the 108 package supply fingers")
    for y in (3313110, 3388110):
        for center_y in (y - 1240, y + 1240):
            stack = (f"Metal4 0 + SHAPE STRIPE ( 2721960 {2 * center_y} ) "
                     "via4_5_10000_10000_4_4_1240_1240")
            if special["VSS"].count(stack) != 1:
                raise ValueError(f"Missing grounded Via4 array at 1360.98 µm, {center_y / 1000} µm")
        bridge = db.Box(1359720, y - 130, 1362240, y + 130)
        special["VSS"] += "\n      " + rectangle(46, bridge)
    return write_section(definition, "SPECIALNETS", special), pads


def stream_repair(parent_def, parent_gds, lefs, tech, out):
    text, pads = repaired(parent_def.read_text(), parse_components(parent_def), lefs)
    routed = out / "candidate.def"
    routed.write_text(text)
    layout = stream(parent_gds)
    top = layout.top_cell()
    libs = lef_files_in(lefs.resolve())
    before = route_masks(parent_def, tech.resolve(), lefs=libs)
    after = route_masks(routed, tech.resolve(), lefs=libs)
    if set(before) != set(after):
        raise ValueError("Repaired DEF changed the foundry layer stack")
    for layer in sorted(after):
        number = STACK[layer]
        shapes = top.shapes(layout.layer(number, 0))
        if not (db.Region(shapes) ^ on_stream_grid(layer, before[layer])).is_empty():
            raise ValueError(f"Parent DEF and GDS disagree on {layer}")
        mask = on_stream_grid(layer, after[layer])
        shapes.clear()
        shapes.insert(mask.merged() if layer == "Metal4" else mask)
    opts = route.options()
    opts.select_cell(top.cell_index())
    gds = out / "candidate.gds"
    layout.write(str(gds), opts)
    saved = stream(gds)
    for layer in sorted(after):
        number = STACK[layer]
        actual = db.Region(saved.top_cell().shapes(saved.layer(number, 0)))
        if not (actual ^ on_stream_grid(layer, after[layer])).is_empty():
            raise ValueError(f"Repaired DEF and saved GDS disagree on {layer}")
    (out / "pads.json").write_text(json.dumps(pads, sort_keys=True, indent=2) + "\n")
    return {"parent_def_sha256": digest(parent_def), "parent_gds_sha256": digest(parent_gds),
            "def_sha256": digest(routed), "gds_sha256": digest(gds)}


def build(parent_def, parent_gds, lefs, tech, out):
    out.mkdir(parents=True, exist_ok=True)
    if parent_def.resolve() == (out / "candidate.def").resolve() or parent_gds.resolve() == (out / "candidate.gds").resolve():
        raise ValueError("Choose an output directory separate from the parent carrier")
    with tempfile.TemporaryDirectory(dir=out) as directory:
        work = Path(directory)
        hashes = stream_repair(parent_def, parent_gds, lefs, tech, work)
        for name in ("candidate.def", "candidate.gds", "pads.json"):
            (work / name).replace(out / name)
    return hashes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("parent_def", "parent_gds", "lefs", "tech", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(build(**vars(args)), indent=2))
