"""Read a native antenna report of a carrier stream and name the wire under each marker."""

import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from klayout import db

from assemble import digest, read_route
from layout.carrier import lef_files_in

METAL = {"ANT.2": "Metal1", "ANT.3": "Metal2", "ANT.4": "Metal3", "ANT.5": "Metal4",
         "ANT.6": "Metal5"}

GATE_TOLERANCE = 1e-3


def marker_nets(polygon, gate_area, wires, dbu):
    """Whether a marker is the gate's own, and the nets whose wire lies under it.

    The deck marks the gate next to the metal that carries the charge. A gate marker
    is no metal: an unrelated wire passing over the gate is not on the failing net."""
    if abs(polygon.area() - gate_area) <= GATE_TOLERANCE * gate_area:
        return True, []
    mask = db.Region(polygon.to_itype(dbu))
    return False, sorted({name for name, wire in wires if not (wire & mask).is_empty()})


def read(report, gds, routed, lefs, tech):
    rdb = ET.parse(report)
    rules = sorted(c.findtext("name") for c in rdb.findall("categories/category")
                   if c.findtext("name").startswith("ANT."))
    route = read_route(routed, tech, lefs=lef_files_in(lefs))
    wires = {}
    for index in route.layer_indices():
        name = route.get_info(index).name
        if name in METAL.values():
            wires[name] = [(shape.property(1), db.Region(shape.polygon))
                           for shape in route.top_cell().shapes(index).each()
                           if shape.property(1) and shape.polygon]
    markers = []
    for item in rdb.findall("items/item"):
        rule = item.findtext("category").strip("'")
        (polygon,) = [v.text.removeprefix("polygon: ") for v in item.findall("values/value")
                      if v.text.startswith("polygon: ")]
        gate_area = float(next(v.text.split(":", 1)[1] for v in item.findall("values/value")
                               if v.text.startswith("[#GATE_AREA]")))
        layer = METAL.get(rule.rsplit("_", 1)[-1])
        dpolygon = db.DPolygon.from_s(polygon)
        mask = db.Region(dpolygon.to_itype(route.dbu))
        gate, nets = marker_nets(dpolygon, gate_area, wires.get(layer, ()), route.dbu)
        box = mask.bbox()
        markers.append({"rule": rule, "layer": layer, "gate": gate, "nets": nets,
                        "bbox_um": [round(side * route.dbu, 3) for side in
                                    (box.left, box.bottom, box.right, box.top)]})
    counts = {}
    for marker in markers:
        counts[marker["rule"]] = counts.get(marker["rule"], 0) + 1
    return {"gds_sha256": digest(gds), "def_sha256": digest(routed), "categories": len(rules),
            "status": "fail" if markers else "pass", "markers": counts,
            "locations": sorted(markers, key=lambda m: (m["rule"], m["bbox_um"]))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("report", "gds", "routed", "lefs", "tech"):
        parser.add_argument(field, type=Path)
    print(json.dumps(read(**vars(parser.parse_args())), indent=2))
