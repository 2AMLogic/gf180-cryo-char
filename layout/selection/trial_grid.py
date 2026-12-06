"""Compare the selection routing to the connected five-macro trial's power metal."""

import argparse
import json
import sys
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from layout.gds import write_gds  # noqa: E402

GRID = HERE / "trial-grid.gds"
TRIAL = HERE.parents[1] / "flow/controller-integration/evidence.json"
LAYERS = {"Metal4": 46, "Metal5": 81}
RAILS = ("VDD", "VSS")
# A 1 µm square clearance around routed metal also excludes edge-only contact.
CLEARANCE_NM = 1000


def export(shapes, output):
    """Save the connected trial's complete drawn M4/M5 union for each supply."""
    trial = json.loads(TRIAL.read_text())
    counts = {rail: dict.fromkeys(("Metal4", "Via4", "Metal5"), 0) for rail in RAILS}
    regions = {(rail, layer): db.Region() for rail in RAILS for layer in LAYERS}
    macros = {}
    with shapes.open() as f:
        if next(f).split() != ["UNITS", "2000"]:
            raise ValueError("expected the trial on its 2000 DBU/µm grid")
        for line in f:
            rail, layer, *words = line.split()
            coords = list(map(int, words))
            if rail == "MACRO":
                macros[layer] = coords
                continue
            counts[rail][layer] += 1
            if layer in LAYERS:
                if any(c % 2 for c in coords):
                    raise ValueError(f"{rail} {layer} falls off the selection stream's 1 nm grid")
                regions[rail, layer].insert(db.Box(*(c // 2 for c in coords)))
    if counts != trial["upper_supply_shapes"]["connected"] or macros != trial["macro_bboxes_dbu"]:
        raise ValueError("supply shape counts or macro placements differ from the connected trial")
    grid = db.Layout()
    grid.dbu = 0.001
    for rail in RAILS:
        cell = grid.create_cell(rail)
        for layer, number in LAYERS.items():
            cell.shapes(grid.layer(number, 0)).insert(regions[rail, layer].merged())
    write_gds(grid, output)


def rails():
    grid = db.Layout()
    grid.read(str(GRID))
    if grid.dbu != 0.001:
        raise ValueError("expected the power grid in nm")
    regions = {}
    for layer, number in LAYERS.items():
        for rail in RAILS:
            region = db.Region(grid.cell(rail).shapes(grid.layer(number, 0))).merged()
            if region.is_empty():
                raise ValueError(f"missing {rail} {layer} in the trial grid")
            regions[layer, rail] = region
    return regions


def continuous_stripes(band):
    """Extend the trial grid through vacated macro locations. The north and
    west edges of the placement band are clear of the trial's macros."""
    supplies = rails()
    for (layer, rail), supply in supplies.items():
        if layer == "Metal4":
            sample = db.Box(band.left, band.top - 1, band.right, band.top)
        else:
            sample = db.Box(band.left, band.bottom, band.left + 1, band.top)
        stripes = db.Region()
        for polygon in (supply & db.Region(sample)).each():
            b = polygon.bbox()
            if layer == "Metal4":
                stripes.insert(db.Box(b.left, band.bottom, b.right, band.top))
            else:
                stripes.insert(db.Box(band.left, b.bottom, band.right, b.top))
        if stripes.is_empty():
            raise ValueError(f"no {rail} {layer} stripes at the placement band")
        supplies[layer, rail] = (supply + stripes).merged()
    return supplies


def check(layout, top, dummy_clearance_nm):
    """Check all routed metal, MIM pin abstracts and dummy fill on the grid layers."""
    if layout.dbu != 0.001:
        raise ValueError("expected routing in nm")
    # Include the outside approaches to the MIM contacts. Sample the vertical
    # stripes at the banks' north edge, below the pad ring.
    north = max(i.bbox().top for i in top.each_inst() if i.cell.name.startswith("sw_bank_"))
    band = db.Box()
    for inst in top.each_inst():
        band += inst.bbox()
    for number in LAYERS.values():
        band += top.bbox_per_layer(layout.layer(number, 0))
    supplies = continuous_stripes(db.Box(band.left, band.bottom, band.right, north))
    for layer, number in LAYERS.items():
        metal = db.Region(top.begin_shapes_rec(layout.layer(number, 0))).merged()
        dummy = db.Region(top.begin_shapes_rec(layout.layer(number, 4))).merged()
        if metal.is_empty() or dummy.is_empty():
            raise ValueError(f"missing routed {layer} or its bank fill")
        for rail in RAILS:
            supply = supplies[layer, rail]
            for mask, gap, label in ((metal, CLEARANCE_NM, "routing"), (dummy, dummy_clearance_nm, "dummy")):
                hits = mask & supply.sized(gap)
                if not hits.is_empty():
                    raise ValueError(f"{rail} {layer}: {label} clearance below {gap} nm at {next(hits.each()).bbox()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shapes", type=Path, help="connected shapes from the controller-integration replay")
    parser.add_argument("output", type=Path, help="write the two rail cells as GDS")
    args = parser.parse_args()
    export(args.shapes, args.output)
