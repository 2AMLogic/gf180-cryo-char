"""Join the two grounded Via4 pairs on the 428-signal carrier and record its 108 pad landings.

The carrier's parent is the committed passive-bank stream, and `build` refuses
another. Its 108 pad straps already cover their landing pads: the placement fits
them when it prepares the carrier. This stage reads them as drawn, refuses a
strap that stops short of its landing or whose Via2 pad leaves it, and writes the
finger plan the checkers in `flow/padframe-power` read. The only metal it adds
is two Metal4 rectangles on VSS."""

import argparse
import json
from pathlib import Path
import re

import klayout.db as db

import carrier_repair
from assemble import STACK as STACK, digest, parse_components, route_masks, stream
from layout.carrier import lef_files_in
from layout.pad_straps import PAD_REACH, via_name
from prepare_carrier import rectangle, section, write_section

HERE = Path(__file__).parent
PARENT = HERE / "passive-routing/routing.json"
FINDINGS = HERE / "findings-93-five-macro-precheck.json"
STRAP = re.compile(r"NEW Metal2 8000 \+ SHAPE STRIPE \( (\d+) (\d+) \) \( (\d+) (\d+) \)")
VIA = re.compile(r"NEW Metal([234]) 0 \+ SHAPE STRIPE \( (\d+) (\d+) \) (\S+)")
ARRAY = "via4_5_10000_10000_4_4_1240_1240"
# Two pairs of 4x4 Via4 arrays on VSS, 2.48 µm apart in y, leave 0.24 µm between
# their Metal4 pads. Centre of each pair, in nanometres.
PAIRS = ((1360980, 3313110), (1360980, 3388110))
OUTPUTS = ("candidate.def", "candidate.gds", "pads.json")


def landing(lines, sites):
    """Read one strap and its via stack. `sites` are the rail's recorded finger centres.

    Returns the site and the finger as the checkers read it, in DEF units of 0.5 nm."""
    wire = STRAP.fullmatch(lines[0].strip())
    via = VIA.fullmatch(lines[1].strip()) if len(lines) > 1 else None
    if not wire or not via:
        raise ValueError(f"Missing pad strap or landing at {lines[0].strip()}")
    px, py, ex, ey = map(int, wire.groups())
    x, y = int(via[2]), int(via[3])
    if (px == ex) == (py == ey):
        raise ValueError(f"Expected a straight pad strap at {(px, py)}")
    # The strap has to run on to the far edge of the 2x2 Via2 pad: V2.3b. A north
    # or south stack may slide across its 4 µm strap while that pad stays on it.
    if px == ex:
        layer = 5
        covered = abs(x - px) <= 4000 - PAD_REACH and ey == y + PAD_REACH * ((y > py) - (y < py))
    else:
        layer = 4
        covered = y == py and ex == x + PAD_REACH * ((x > px) - (x < px))
    if not covered:
        raise ValueError(f"Pad strap from {(px, py)} does not cover its landing at {(x, y)}")
    centre = [(px if layer == 5 else x) // 2, y // 2]
    found = [site for site in sites
             if site["via_centre_nm"] == centre and site["ring_layer"] == f"Metal{layer}"]
    if len(found) != 1 or px % 2 or x % 2 or y % 2:
        raise ValueError(f"The strap from {(px, py)} is on {len(found)} recorded pad fingers")
    cuts = []
    for level, line in enumerate(lines[1:], 2):
        stack = VIA.fullmatch(line.strip())
        counts = [n for n in ((4,) if level == 2 else (4, 2)) if stack
                  and stack.groups() == (str(level), str(x), str(y), via_name(level, n))]
        if not counts:
            raise ValueError(f"Unexpected Via{level} stack at {(x, y)}")
        cuts.append([level, counts[0]])
    if len(cuts) != layer - 2 or len({count for _, count in cuts[1:]}) > 1:
        raise ValueError(f"Invalid via stack at {(x, y)}")
    return found[0], {"pad_m2": [px, py], "ring": [x, y], "ring_layer": f"Metal{layer}", "cuts": cuts}


def fingers(special, components):
    """The 108 supply fingers of the 18 package pads, read from the drawn special wiring."""
    sites = json.loads(FINDINGS.read_text())["findings"]["V2.3b"]["locations"]
    pads = {}
    seen = 0
    for rail in ("VDD", "VSS"):
        lines = special[rail].splitlines()
        own = [site for site in sites if site["net"] == rail]
        for i, line in enumerate(lines):
            wire = STRAP.fullmatch(line.strip())
            if not wire:
                continue
            count = 3 if wire[1] == wire[3] else 2  # North and south straps reach Metal5.
            site, finger = landing(lines[i:i + 1 + count], own)
            master = components[site["pad"]][0]
            if master.removeprefix("gf180mcu_fd_io__").upper() != "D" + rail:
                raise ValueError(f"Wrong supply pad master {master} for {rail}")
            info = pads.setdefault(site["pad"], {"net": rail, "master": master,
                                   "pin": "D" + rail, "fingers": [None] * 6})
            if info["fingers"][site["finger"]] is not None:
                raise ValueError(f"Two straps on {site['pad']} finger {site['finger']}")
            info["fingers"][site["finger"]] = finger
            seen += 1
    if seen != len(sites) or len(pads) != 18 or any(None in p["fingers"] for p in pads.values()):
        raise ValueError("Missing one or more of the 108 package supply fingers")
    return pads


def bridges(vss, pairs=PAIRS):
    """Metal4 across the 0.24 µm between the pads of each grounded Via4 pair: M4.2a."""
    added = []
    for x, y in pairs:
        for center_y in (y - 1240, y + 1240):
            stack = f"Metal4 0 + SHAPE STRIPE ( {2 * x} {2 * center_y} ) {ARRAY}"
            if vss.count(stack) != 1:
                raise ValueError(f"Missing grounded Via4 array at {x / 1000} µm, {center_y / 1000} µm")
        wire = rectangle(46, db.Box(x - 1260, y - 130, x + 1260, y + 130))
        if wire in vss:
            raise ValueError(f"The Via4 pair at {x / 1000} µm, {y / 1000} µm is already joined")
        added.append(wire)
    return added


def repaired(definition, components, pairs=PAIRS):
    special = section(definition, "SPECIALNETS")
    pads = fingers(special, components)
    for wire in bridges(special["VSS"], pairs):
        special["VSS"] += "\n      " + wire
    return write_section(definition, "SPECIALNETS", special), pads


def changed(layer, old, new):
    """Mask area the repair adds to and removes from one layer. Refuses any other change."""
    gain, loss = new - old, old - new
    area = gain.area(), loss.area()
    if not loss.is_empty() or bool(area[0]) != (layer == "Metal4"):
        raise ValueError(f"The repair removed metal or changed a layer other than Metal4: {layer}")
    return area


def rewritten(layer):
    """The saved stream takes every route layer from the repaired DEF."""
    return True


def stream_repair(parent_def, parent_gds, lefs, tech, out):
    text, pads = repaired(parent_def.read_text(), parse_components(parent_def))
    routed = out / "candidate.def"
    routed.write_text(text)
    layout = stream(parent_gds)
    libs = lef_files_in(lefs.resolve())
    before = route_masks(parent_def, tech.resolve(), lefs=libs)
    after = route_masks(routed, tech.resolve(), lefs=libs)
    gds = out / "candidate.gds"
    added, _ = carrier_repair.install(layout, before, after, gds, changed, rewritten)
    (out / "pads.json").write_text(json.dumps(pads, sort_keys=True, indent=2) + "\n")
    return {"parent_def_sha256": digest(parent_def), "parent_gds_sha256": digest(parent_gds),
            "def_sha256": digest(routed), "gds_sha256": digest(gds),
            "added_mask_area_nm2": added}


def build(parent_def, parent_gds, lefs, tech, out, record=PARENT):
    return carrier_repair.build(parent_def, parent_gds, lefs, tech, out, stream_repair, OUTPUTS, record)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("parent_def", "parent_gds", "lefs", "tech", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(build(**vars(args)), indent=2))
