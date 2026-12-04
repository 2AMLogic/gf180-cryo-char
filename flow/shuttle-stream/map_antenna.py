"""Attribute the baseline Metal3 antenna polygons to named DEF wires on the filled GDS."""

import argparse
import json
import xml.etree.ElementTree as ET
from itertools import pairwise
from pathlib import Path

from assemble import digest, read_route, stream
from klayout import db

HERE = Path(__file__).resolve().parent
RULE = "ANT.16_ii_ANT.4"


def map_markers(gds, routed, tech, report):
    baseline = json.loads((HERE / "findings-93-five-macro-precheck.json").read_text())
    if (digest(gds), digest(routed)) != (
        baseline["gds_sha256"],
        baseline["routed_def_sha256"],
    ):
        raise ValueError("Expected the failing filled GDS and its routed DEF")
    layout = stream(gds)
    top = layout.top_cell()
    rdb = ET.parse(report)
    if top.name != rdb.findtext("top-cell"):
        raise ValueError("Report and stream top cells differ")
    markers = []
    for item in rdb.findall("items/item"):
        if item.findtext("category") != repr(RULE) or item.findtext("cell") != top.name:
            raise ValueError("Unexpected category or cell in the baseline report")
        (polygon,) = [
            v.text.removeprefix("polygon: ")
            for v in item.findall("values/value")
            if v.text.startswith("polygon: ")
        ]
        markers.append(db.Region(db.DPolygon.from_s(polygon).to_itype(layout.dbu)))
    if len(markers) != baseline["findings"][RULE]["count"]:
        raise ValueError("Marker count differs from the official baseline")

    # A continuous metal/contact path suffices to identify each marker. Stop at
    # Metal3, the fabrication stage checked by this rule.
    network = db.LayoutToNetlist(db.RecursiveShapeIterator(layout, top, []))
    layers = [
        network.make_polygon_layer(layout.layer(n, 0), str(n))
        for n in (30, 33, 34, 35, 36, 38, 42)
    ]
    for layer in layers:
        network.connect(layer)
    for lower, upper in pairwise(layers):
        network.connect(lower, upper)
    network.extract_netlist()
    poly2, metal3 = layers[0], layers[-1]

    # Seed the attribution only where a DEF wire overlaps a reported polygon.
    route = read_route(routed, tech)
    (metal,) = [i for i in route.layer_indices() if route.get_info(i).name == "Metal3"]
    marker_mask = db.Region()
    for marker in markers:
        marker_mask += marker
    masks = {}
    for wire in route.top_cell().shapes(metal).each():
        if not wire.property(1) or not wire.polygon:
            continue
        wire_nm = wire.polygon.to_dtype(route.dbu).to_itype(layout.dbu)
        overlap = db.Region(wire_nm) & marker_mask
        for trap in overlap.decompose_trapezoids_to_region().each():
            net = network.probe_net(metal3, trap.bbox().center())
            if net is None or net.circuit().name != top.name:
                raise ValueError("Named DEF wire has no matching top-level Metal3 net")
            key = (wire.property(1), net.cluster_id)
            if key not in masks:
                masks[key] = {
                    name: network.shapes_of_net(net, layer, True)
                    for name, layer in (("Poly2", poly2), ("Metal3", metal3))
                }

    rows = []
    for marker in markers:
        ((name, layers),) = [
            (name, masks_by_layer)
            for (name, _), masks_by_layer in masks.items()
            if (
                marker - (masks_by_layer["Poly2"] + masks_by_layer["Metal3"])
            ).is_empty()
        ]
        box = marker.bbox()
        rows.append(
            {
                "net": name,
                "bbox_nm": [box.left, box.bottom, box.right, box.top],
                "layers": [
                    key
                    for key, mask in layers.items()
                    if not (marker & mask).is_empty()
                ],
            }
        )
    return sorted(rows, key=lambda row: (row["net"], row["bbox_nm"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("gds", "routed", "technology", "report"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            map_markers(args.gds, args.routed, args.technology, args.report), indent=2
        )
    )
