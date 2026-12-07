"""The fit study: which specimens the shared die's region holds, and the outline
the full set needs.

    python3 -m layout.block.fit [--out layout/block/fit-study.json]

Every master's footprint is its LEF abstract's size. The study places the
macros with ``floorplan.place`` in each scenario the contract names and
measures the placement against the region the shared die's floorplan gives
the block (``contract.json``, pinned to the shared-die commit): the outline
it needs, the share of the outline the footprints take, and what is left for
routing, power and keepouts. For the scenario that keeps every specimen it
also scales the footprint by the occupancy of the carrier the routes were
attempted on, as a second estimate of the outline the full set needs.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from layout.block import interface
from layout.block import macros as catalogue
from layout.block.floorplan import SIDE_MARGIN_NM, place

HERE = Path(__file__).resolve().parent
SCHEMA = "gf180-cryo-char.layout.block-fit-study/1"
# The 45-macro carrier of flow/shuttle-stream/device-carrier: its macros take
# 50.21% of the 2,886.8 × 2,760.0 µm rectangle they stand in (README, "Carrier
# with the eleven specimen banks"), and that is the placement the array routes
# were trial-routed on (#330, PR #379).
CARRIER_OCCUPANCY = 0.5021
CARRIER_RECTANGLE_UM = (2886.8, 2760.0)


def _band(band: dict, placed) -> dict:
    """One band's place and what it leaves beside its macros."""
    used = band["width_nm"] if "width_nm" in band else max(row["width_nm"] for row in band["rows"])
    return {
        "name": band["name"],
        "bottom_um": band["bottom_nm"] / 1000,
        "height_um": band["height_nm"] / 1000,
        "used_width_um": used / 1000,
        "free_width_um": (placed.width_nm - 2 * SIDE_MARGIN_NM - used) / 1000,
    }


def study(work: Path | None = None) -> dict:
    contract = interface.load()
    macros = catalogue.catalogue(work)
    region = contract["region"]
    groups: dict[str, dict] = {}
    for macro in macros.values():
        entry = groups.setdefault(macro.group, {"macros": 0, "footprint_um2": 0.0, "codes": []})
        entry["macros"] += 1
        entry["footprint_um2"] += macro.area_nm2 / 1e6
        entry["codes"] += list(macro.codes)
    for entry in groups.values():
        entry["codes"] = sorted(set(entry["codes"]))
    full = sum(m.area_nm2 for m in macros.values()) / 1e6
    scenarios = {}
    for name in contract["scenarios"]:
        if name.startswith("_"):
            continue
        placed = place(name, macros, contract)
        footprint = sum(macros[n].area_nm2 for n in placed.kept) / 1e6
        area = placed.width_nm * placed.height_nm / 1e6
        cut_codes = sorted(code for n, m in macros.items() if n not in placed.kept for code in m.codes)
        scenarios[name] = {
            "cut_codes": cut_codes,
            "macros": len(placed.kept),
            "outline_um": {"width": placed.width_nm / 1000, "height": placed.height_nm / 1000},
            "footprint_um2": round(footprint, 4),
            "outline_area_um2": round(area, 4),
            "footprint_share": round(footprint / area, 4),
            "open_share": round(1 - footprint / area, 4),
            "fits_region": placed.width_nm <= region["width_um"] * 1000 and placed.height_nm <= region["height_um"] * 1000,
            "scaled_height_um_at_carrier_occupancy": round(footprint / CARRIER_OCCUPANCY / (placed.width_nm / 1000), 1),
            "north_margin_um": round(
                (placed.height_nm - max(b["bottom_nm"] + b["height_nm"] for b in placed.bands)) / 1000, 1
            ),
            "bands": [_band(band, placed) for band in placed.bands],
        }
    return {
        "schema": SCHEMA,
        "region": {k: region[k] for k in ("repo", "commit", "name", "width_um", "height_um", "status")},
        "groups": dict(sorted(groups.items())),
        "footprint_um2": {"all_macros": round(full, 4)},
        "carrier": {"rectangle_um": list(CARRIER_RECTANGLE_UM), "occupancy": CARRIER_OCCUPANCY},
        "scenarios": scenarios,
        "sources": interface.sources(contract),
        "_reading": "The `region` scenario is the delivered block: it sheds the two perimeter MIM specimens and fits the shared die's allocation. The `full` scenario keeps every specimen and states the outline it needs at this plan's channels; `scaled_height_um_at_carrier_occupancy` is the same footprint at the occupancy of the carrier the routes were attempted on. Both are placement estimates: the array routing of #330 is the open risk, and neither includes the shared die's own straps around the block.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="layout.block.fit", description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=HERE / "fit-study.json")
    args = parser.parse_args(argv)
    result = study()
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    for name, entry in result["scenarios"].items():
        print(
            f"{name}: {entry['macros']} macros, {entry['footprint_um2'] / 1e6:.3f} mm2 in "
            f"{entry['outline_um']['width']:.0f} x {entry['outline_um']['height']:.0f} um "
            f"({entry['footprint_share']:.1%} footprint), cut codes {entry['cut_codes']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
