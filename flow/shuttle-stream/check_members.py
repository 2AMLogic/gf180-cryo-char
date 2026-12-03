"""Compare the serialized physical stream against the separately archived mask sources."""

import argparse
from collections import Counter
import json
from pathlib import Path
import klayout.db as db

MARKS = {
    "sealring",
    "gf180mcu_ws_ip__shuttle_id",
    "gf180mcu_ws_ip__project_id",
    "gf180mcu_ws_ip__marker",
    "gf180mcu_ws_ip__logo",
    "gf180mcu_ws_ip__qrcode_id",
}
FRAME_LAYERS = {(0, 0), (81, 10)}
ROUTED_LAYERS = {34, 35, 36, 38, 42, 40, 46, 41, 81, 82, 53}


def read(p):
    layout = db.Layout()
    layout.read(str(p))
    return layout


def match(a, b):
    for item in a.layout().layer_infos():
        b.layout().layer(item)
    for item in b.layout().layer_infos():
        a.layout().layer(item)
    if not db.LayoutDiff().compare(a, b, 0, 0):
        raise ValueError(f"Different physical masks for {a.name} / {b.name}")


def footprint(c):
    return Counter(
        (i.cell.name, i.trans.to_s())
        for i in c.each_inst()
        if i.cell.name in MARKS or i.cell.name.startswith("gf180mcu_fd_io__")
    )


def layer_names(layers):
    return ", ".join(f"{layer}/{datatype}" for layer, datatype in sorted(layers))


def check_frame_layers(base):
    """Reject a carrier top cell that draws outside the two copied layers and
    the routing layers whose content the routed DEF replaces."""
    layout = base.layout()
    drawn = {
        (info.layer, info.datatype)
        for info in layout.layer_infos()
        if not base.shapes(layout.layer(info)).is_empty()
    }
    if FRAME_LAYERS - drawn:
        raise ValueError(
            f"Carrier top cell lacks the copied layers {layer_names(FRAME_LAYERS - drawn)}"
        )
    stray = drawn - FRAME_LAYERS - {(layer, 0) for layer in ROUTED_LAYERS}
    if stray:
        raise ValueError(
            f"Carrier top cell draws on layers the stream neither copies nor replaces: "
            f"{layer_names(stray)}"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("candidate", "frame", "inputs", "report"):
        parser.add_argument(key, type=Path)
    parser.add_argument(
        "--routed", type=Path, help="compare every placement to this DEF"
    )
    args = parser.parse_args()
    tested = read(args.candidate)
    frame = read(args.frame)
    top = tested.top_cell()
    base = frame.top_cell()
    if (
        top.name != "chip_top"
        or tested.dbu != 0.001
        or base.bbox() != top.bbox()
        or str(top.bbox()) != "(0,0;3932000,5122000)"
    ):
        raise ValueError("Incorrect die boundary")
    check_frame_layers(base)
    real = footprint(top)
    if real != footprint(base) or real.total() != 1146:
        raise ValueError("Configured pad, filler, seal or ID placements changed")
    masters = {m for m, _ in real}
    if len(masters) != 17:
        raise ValueError("Incorrect number of fixed frame masters")
    for m in sorted(masters):
        match(tested.cell(m), frame.cell(m))

    def labels(c):
        return sorted(s.to_s() for s in c.shapes(c.layout().layer(81, 10)).each())

    if labels(top) != labels(base) or len(labels(top)) != 148:
        raise ValueError("Package terminal labels or pin boxes differ")
    members = Counter(i.cell.name for i in top.each_inst())
    sources = {
        name: args.inputs / f"mim/layout/mim/{name}.gds"
        for name in [f"mim_{i}" for i in range(452, 456)]
    }
    sources["cryo_char_ctrl"] = (
        args.inputs / "controller/flow/readout/cryo_char_ctrl.gds"
    )
    for name, path in sources.items():
        if members[name] != 1:
            raise ValueError(f"Unexpected number of {name}")
        source = read(path)
        match(tested.cell(name), source.top_cell())
    std = read(args.inputs / "standard-cells/gds/gf180mcu_fd_sc_mcu7t5v0.gds")
    ties = {
        f"gf180mcu_fd_sc_mcu7t5v0__{name}": n
        for name, n in [("tiel", 255), ("tieh", 2), ("filltie", 47)]
    }
    for name, n in ties.items():
        if members[name] != n:
            raise ValueError(f"Incorrect {name} count")
        match(tested.cell(name), std.cell(name))
    unexpected = set(members) - set(sources) - masters - set(ties)
    if unexpected:
        raise ValueError(f"Unexpected source cells in the core: {unexpected}")
    if any("sram" in c.name.lower() for c in tested.each_cell()):
        raise ValueError("Diagnostic SRAM is still present")
    layers = {
        str(li): top.shapes(tested.layer(li)).size()
        for li in tested.layer_infos()
        if not top.shapes(tested.layer(li)).is_empty()
    }
    data = {
        "frame_instances": sum(real.values()),
        "package_terminal_shapes": len(labels(top)),
        "matching_master_hierarchies": len(masters) + len(ties) + len(sources),
        "integrated_macros": sorted(sources),
        "direct_mask_layers": layers,
        "top_bbox_nm": top.bbox().to_s(),
    }
    if args.routed:
        from assemble import check_placements, lef_files, lef_sizes, parse_components

        data["matching_def_placements"] = check_placements(
            top, parse_components(args.routed), lef_sizes(lef_files(args.routed.parent))
        )
    args.report.write_text(json.dumps(data, indent=2) + "\n")
    print(json.dumps(data))


if __name__ == "__main__":
    main()
