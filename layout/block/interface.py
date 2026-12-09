"""The block's interface as geometry: where on its outline each pin leaves.

``contract.json`` names the pins and their sides; this module gives the
positions. The nine north pins stand under the shared die's north pads, at the
pad centers the selection routing already records
(``layout/selection/routing.json``, shifted from die to block coordinates), so
the shared die drops straight down from each pad. The supply pins are four
segments on each of the east and west edges, which face the template's supply
pads. The south pins are wherever the controller's own pins are: each is the
controller pin it extends, and the builder finds it in the controller's GDS.
"""

from __future__ import annotations

import json
from pathlib import Path

from layout.records import sha256_file

HERE = Path(__file__).resolve().parent
CONTRACT = HERE / "contract.json"
ROUTING = HERE.parent / "selection/routing.json"
SCHEMA = "gf180-cryo-char.layout.block-contract/1"
# The die's core origin (flow/shuttle-stream/README.md: 442.40, 442.96 µm): the
# block's origin is the core's south-west corner.
CORE_ORIGIN_NM = (442_400, 442_960)
METAL5 = (81, 0)
METAL5_TEXT = (81, 10)
METAL4 = (46, 0)
METAL4_TEXT = (46, 10)
METAL2 = (36, 0)
METAL2_TEXT = (36, 10)
BUS_PIN_WIDTH_NM = 3_000
BUS_PIN_LENGTH_NM = 20_000
# Two closed Metal5 rings: VSS flush with the boundary, VDD inside it.
RING_WIDTH_NM = 12_000
RING_SPACE_NM = 4_000
# Each east and west edge has four VSS segments and four VDD tabs.
SUPPLY_SEGMENTS_PER_EDGE = 4
VDD_TAB_HALF_WIDTH_NM = 2_000
SUPPLY_GAP_NM = 4_000
SUPPLY_INSET_NM = 30_000


def load(path: Path = CONTRACT) -> dict:
    contract = json.loads(path.read_text())
    if contract.get("schema") != SCHEMA:
        raise ValueError(f"{path} is not a {SCHEMA} document")
    return contract


def pin_names(contract: dict) -> list[str]:
    """Every pin of the contract, in the order the edges list them: north,
    then south, then the supplies."""
    order = contract["pin_order"]
    return [*order["north"], *order["south"], "VDD", "VSS"]


def north_pin_x(contract: dict, routing: Path = ROUTING) -> dict[str, int]:
    """``{bus: x}`` for the nine north pins, under the pad each runs to.

    The selection routing records each north pad's stub x in die coordinates;
    the block's origin is the core's, so the stub less the core origin is
    where the pad sits over the block. The pads' west-to-east order must be
    the contract's north order.
    """
    pads = {pad["bus"]: pad["stub_x_nm"] for pad in json.loads(routing.read_text())["floorplan"]["pads"]}
    order = contract["pin_order"]["north"]
    if sorted(pads) != sorted(order):
        raise ValueError("the north pads the selection routing records are not the contract's north pins")
    if [bus for bus, _ in sorted(pads.items(), key=lambda item: item[1])] != order:
        raise ValueError("the contract's north order is not the west-to-east order of the shared die's pads")
    return {bus: x - CORE_ORIGIN_NM[0] for bus, x in pads.items()}


def supply_segments(width_nm: int, height_nm: int) -> list[tuple[str, "db.Box"]]:
    """Four landing sites per side. VSS is on the outer Metal5 ring. Each
    VDD Metal4 tab reaches the edge beneath VSS and ends over the inner ring."""
    import klayout.db as db

    span = height_nm - 2 * SUPPLY_INSET_NM
    count = SUPPLY_SEGMENTS_PER_EDGE
    length = (span - (count - 1) * SUPPLY_GAP_NM) // count
    used = count * length + (count - 1) * SUPPLY_GAP_NM
    bottom = SUPPLY_INSET_NM + (span - used) // 2
    segments = []
    inner_center = RING_WIDTH_NM + RING_SPACE_NM + RING_WIDTH_NM // 2
    for side in ("W", "E"):
        for index in range(count):
            y0 = bottom + index * (length + SUPPLY_GAP_NM)
            mid = y0 + length // 2
            vss = db.Box(0, y0, RING_WIDTH_NM, y0 + length)
            vdd = db.Box(0, mid - VDD_TAB_HALF_WIDTH_NM, inner_center + VDD_TAB_HALF_WIDTH_NM,
                         mid + VDD_TAB_HALF_WIDTH_NM)
            if side == "E":
                vss = db.Box(width_nm - vss.right, vss.bottom, width_nm, vss.top)
                vdd = db.Box(width_nm - vdd.right, vdd.bottom, width_nm, vdd.top)
            segments.extend((("VSS", vss), ("VDD", vdd)))
    return segments


def rings(width_nm: int, height_nm: int) -> list[tuple[str, "db.Region", int]]:
    """The two closed Metal5 supply rings as ``(net, ring, inset)``: VSS flush
    with the boundary and VDD one spacing inside it."""
    import klayout.db as db

    def ring(inset):
        outer = db.Box(inset, inset, width_nm - inset, height_nm - inset)
        inner = db.Box(inset + RING_WIDTH_NM, inset + RING_WIDTH_NM,
                       width_nm - inset - RING_WIDTH_NM, height_nm - inset - RING_WIDTH_NM)
        return db.Region(outer) - db.Region(inner)

    inset = RING_WIDTH_NM + RING_SPACE_NM
    return [("VSS", ring(0), 0), ("VDD", ring(inset), inset)]


def sources(contract: dict) -> dict:
    """The committed inputs the contract and the builder read, by sha256."""
    return {
        "contract": {"name": CONTRACT.name, "sha256": sha256_file(CONTRACT)},
        "selection_routing": {"name": str(ROUTING.relative_to(HERE.parents[1])), "sha256": sha256_file(ROUTING)},
    }
