"""Build matched OpenROAD inputs for the carrier, compact and spread core placements."""

import argparse
import csv
from fractions import Fraction
from pathlib import Path
import re

from assemble import parse_components
from fixture_routes import PIN, ROUTING
from prepare_carrier import section


def spread(coordinate, width):
    # Spread macro centers by 7%, then snap lower-left corners to the 5 nm mask grid.
    return 5 * round((Fraction(107, 100) * coordinate + Fraction(7, 200) * width) / 5)


def prepare(definition, placement, directory, case):
    source = definition.read_text()
    if "UNITS DISTANCE MICRONS 2000 ;" not in source:
        raise ValueError("Expected the GF180 carrier on its 0.5 nm DEF grid")
    with placement.open() as csvfile:
        rows = list(csv.DictReader(csvfile))
    boxes = {r["id"]: tuple(int(r[key]) for key in ("x_nm", "y_nm", "width_nm", "height_nm"))
             for r in rows}
    if len(rows) != len(boxes) or len(boxes) != 45:
        raise ValueError("Expected the 45 distinct measured core footprints")
    components = {}
    for name, (master, x, y, orient) in parse_components(definition).items():
        key = master.removesuffix("_kelvin")
        if key not in boxes:
            continue
        if orient != "N" or x % 2 or y % 2:
            raise ValueError(f"Unexpected orientation or off-grid origin for {name}")
        px, py, width, height = boxes[key]
        if case == "carrier":
            px, py = x // 2, y // 2
        elif case == "spread":
            px, py = spread(px, width), spread(py, height)
        components[name] = (master, px, py, width, height)
    if len(components) != len(boxes):
        raise ValueError("Carrier is missing a measured macro")
    nets = []
    pins = 0
    for item in section(source, "NETS").values():
        declaration = ROUTING.split(item, maxsplit=1)[0]
        terminals = PIN.findall(declaration)
        if terminals and all(instance in components for instance, _ in terminals):
            nets.append(declaration)
            pins += len(terminals)
    if (len(nets), pins) != (1363, 3472):
        raise ValueError(f"Unexpected core netlist with {len(nets)} nets and {pins} pins")
    x0 = min(x for _, x, _, _, _ in components.values())
    y0 = min(y for _, _, y, _, _ in components.values())
    width = max(x + w for _, x, _, w, _ in components.values()) - x0
    height = max(y + h for _, _, y, _, h in components.values()) - y0
    lines = ["VERSION 5.8 ;", 'DIVIDERCHAR "/" ;', 'BUSBITCHARS "[]" ;',
             f"DESIGN {case}_core ;", "UNITS DISTANCE MICRONS 2000 ;",
             f"DIEAREA ( 0 0 ) ( {2 * width} {2 * height} ) ;"]
    for y in range(0, 2 * height - 7839, 7840):
        orient = "FS" if y // 7840 % 2 else "N"
        lines.append(f"ROW ROW_{y} GF018hv5v_mcu_sc7 0 {y} {orient} "
                     f"DO {2 * width // 1120} BY 1 STEP 1120 0 ;")
    tracks = re.findall(r"^TRACKS ([XY]) (\d+) DO \d+ STEP (\d+) LAYER (Metal[1-5]) ;$", source, re.M)
    if len(tracks) != 10:
        raise ValueError("Expected the original ten GF180 track grids")
    for axis, origin, pitch, layer in tracks:
        span = 2 * (width if axis == "X" else height)
        count = (span - int(origin)) // int(pitch) + 1
        lines.append(f"TRACKS {axis} {origin} DO {count} STEP {pitch} LAYER {layer} ;")
    lines.append(f"COMPONENTS {len(components)} ;")
    for name, (master, x, y, _, _) in components.items():
        lines.append(f"- {name} {master} + FIXED ( {2 * (x - x0)} {2 * (y - y0)} ) N ;")
    lines.extend(["END COMPONENTS", f"NETS {len(nets)} ;", *[f"- {net} ;" for net in nets],
                  "END NETS", "END DESIGN"])
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "input.def").write_text("\n".join(lines) + "\n")
    return width, height


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_def", type=Path)
    parser.add_argument("placement", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    for case in ("carrier", "packed", "spread"):
        print(case, *prepare(args.source_def, args.placement, args.output / case, case), "nm")
