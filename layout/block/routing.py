"""Routing helpers shared by ``build_v1`` and ``build_v2``.

Each builder places and assembles its own block, then hands the unrouted
layout to these helpers: the inset Metal5 rings, the OpenROAD router inputs,
the two-pass route and the canonical DEF. What differs between the two
blocks (the ring top, the North Metal5 keepout, the Metal5-capable nets and
the route options) is passed in, so a routing fix lands here once.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))

from assemble import route_masks  # noqa: E402
from layout.block import build as block_build  # noqa: E402
from layout.block import interface  # noqa: E402
from layout.block.macros import CONTROLLER, Macro  # noqa: E402

PDK_ROOT = Path(os.environ.get("PDK_ROOT", Path.home() / ".ciel"))
TECH_LEF = PDK_ROOT / "gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/techlef/gf180mcu_fd_sc_mcu7t5v0__nom.tlef"
KLAYOUT_LYT = PDK_ROOT / "gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
DUMMY_CLEARANCE_NM = 2_000


@dataclass(frozen=True)
class RouteProfile:
    """The values that differ between the v1 and the v2 two-pass route."""

    version: str
    m5_capable_nets: frozenset[str]
    require_all_m5_nets: bool
    pass2_congestion_iterations: int
    pass2_droute_end_iter: int


def inset_rings(width_nm: int, north_top_nm: int) -> list[tuple[str, db.Region, list[db.Box]]]:
    """Closed Metal5 VSS and VDD rings with the North edge inset to ``north_top_nm``."""
    rw = interface.RING_WIDTH_NM
    rs = interface.RING_SPACE_NM

    def make_ring(inset: int):
        outer = db.Box(inset, inset, width_nm - inset, north_top_nm - inset)
        inner = db.Box(
            inset + rw,
            inset + rw,
            width_nm - inset - rw,
            north_top_nm - inset - rw,
        )
        rects = [
            db.Box(outer.left, outer.bottom, outer.right, inner.bottom),   # South leg
            db.Box(outer.left, inner.top, outer.right, outer.top),         # North leg (inset)
            db.Box(outer.left, inner.bottom, inner.left, inner.top),       # West leg
            db.Box(inner.right, inner.bottom, outer.right, inner.top),     # East leg
        ]
        return db.Region(outer) - db.Region(inner), rects

    vss_reg, vss_rects = make_ring(0)
    vdd_reg, vdd_rects = make_ring(rw + rs)
    return [("VSS", vss_reg, vss_rects), ("VDD", vdd_reg, vdd_rects)]


def prepare_router_files(
    work: Path,
    layout: db.Layout,
    top: db.Cell,
    placement,
    macros: dict[str, Macro],
    contract: dict,
    pins: dict[str, list[db.Box]],
    bound: dict,
    ring_rects: dict[str, list[db.Box]],
    nets: dict[str, list[tuple[str, str]]],
    north_m5_keepout_y_nm: int,
) -> tuple[Path, Path]:
    """Write scratch LEFs (with supply pins marked USE SIGNAL so TritonRoute routes them) and router_input.def (2000 DBU/um)."""
    lef_dir = work / "router_lefs"
    if lef_dir.exists():
        shutil.rmtree(lef_dir)
    lef_dir.mkdir(parents=True)

    shutil.copyfile(TECH_LEF, lef_dir / "00_tech.lef")
    seen_lefs = set()
    for name in placement.kept:
        src_lef = macros[name].lef
        if src_lef not in seen_lefs:
            seen_lefs.add(src_lef)
            txt = src_lef.read_text()
            # Convert USE POWER / USE GROUND / USE ANALOG -> USE SIGNAL in router copy so TritonRoute routes VDD/VSS + analog pins!
            txt = re.sub(r"\bUSE\s+(?:POWER|GROUND|ANALOG)\s*;", "USE SIGNAL ;", txt)
            (lef_dir / f"10_{src_lef.stem}_{len(seen_lefs)}.lef").write_text(txt)

    # Compute dummy-fill (datatype 4) keepout blockages enlarged by 2.0 um (4000 DBU at 2000 DBU/um),
    # plus the North Metal5 keepout (y >= north_m5_keepout_y_nm) so all Metal5 stays below the limit!
    blockage_lines = []
    blockage_count = 0
    outline_box = db.Box(0, 0, placement.width_nm, placement.height_nm)
    north_m5_keepout = db.Region(db.Box(0, north_m5_keepout_y_nm, placement.width_nm, placement.height_nm))
    for layer_num, layer_name in ((34, "Metal1"), (36, "Metal2"), (42, "Metal3"), (46, "Metal4"), (81, "Metal5")):
        li = layout.find_layer(layer_num, 4)
        reg = db.Region()
        if li is not None:
            reg = (db.Region(top.begin_shapes_rec(li)).sized(DUMMY_CLEARANCE_NM) & db.Region(outline_box)).merged()
        if layer_name == "Metal5":
            reg = (reg + north_m5_keepout).merged()
        if reg.is_empty():
            continue
        rects = []
        for poly in reg.each():
            for part in poly.decompose_trapezoids():
                b = part.bbox()
                rects.append(f"      RECT ( {b.left * 2} {b.bottom * 2} ) ( {b.right * 2} {b.top * 2} )")
        if rects:
            rects[-1] += " ;"
            blockage_count += 1
            blockage_lines.append(f"   - LAYER {layer_name}")
            blockage_lines.extend(rects)

    # Build router_input.def at UNITS DISTANCE MICRONS 2000 (matching techlef & assemble.route_masks)
    w2 = placement.width_nm * 2
    h2 = placement.height_nm * 2
    lines = [
        "VERSION 5.8 ;",
        'DIVIDERCHAR "/" ;',
        'BUSBITCHARS "[]" ;',
        f"DESIGN {contract['top']} ;",
        "UNITS DISTANCE MICRONS 2000 ;",
        f"DIEAREA ( 0 0 ) ( {w2} {h2} ) ;",
    ]
    for lname in ("Metal1", "Metal2", "Metal3", "Metal4"):
        lines.append(f"TRACKS X 560 DO {w2 // 1120 - 1} STEP 1120 LAYER {lname} ;")
        lines.append(f"TRACKS Y 560 DO {h2 // 1120 - 1} STEP 1120 LAYER {lname} ;")
    lines.append(f"TRACKS X 900 DO {w2 // 1800 - 1} STEP 1800 LAYER Metal5 ;")
    lines.append(f"TRACKS Y 900 DO {h2 // 1800 - 1} STEP 1800 LAYER Metal5 ;")

    lines.append(f"COMPONENTS {len(placement.kept)} ;")
    for name in placement.kept:
        x, y = placement.macros[name]
        inst = block_build.CONTROLLER_INSTANCE if name == CONTROLLER else name
        lines.append(f"   - {inst} {macros[name].lef_master} + FIXED ( {x * 2} {y * 2} ) N ;")
    lines.append("END COMPONENTS")

    order = interface.pin_names(contract)
    lines.append(f"PINS {len(order)} ;")
    for name in order:
        spec = contract["pins"][name]
        lines.append(f"   - {name} + NET {name} + DIRECTION {spec['direction']} + USE SIGNAL")
        if name in ("VDD", "VSS"):
            # ONE + PORT with multiple + LAYER shapes (1 dbBPin, avoiding DRT-0302!)
            lines.append("     + PORT")
            for rbox in ring_rects[name]:
                lines.append(f"       + LAYER Metal5 ( {rbox.left * 2} {rbox.bottom * 2} ) ( {rbox.right * 2} {rbox.top * 2} )")
            if name == "VDD":
                for tbox in pins["VDD"]:
                    lines.append(f"       + LAYER Metal4 ( {tbox.left * 2} {tbox.bottom * 2} ) ( {tbox.right * 2} {tbox.top * 2} )")
            lines.append("       + FIXED ( 0 0 ) N")
        else:
            lines.append("     + PORT")
            for box in pins[name]:
                lines.append(f"       + LAYER {spec['layer']} ( {box.left * 2} {box.bottom * 2} ) ( {box.right * 2} {box.top * 2} )")
            lines.append("       + FIXED ( 0 0 ) N")
        lines[-1] += " ;"
    lines.append("END PINS")

    if blockage_count:
        lines.append(f"BLOCKAGES {blockage_count} ;")
        lines.extend(blockage_lines)
        lines.append("END BLOCKAGES")

    lines.append(f"NETS {len(nets)} ;")
    for nname, terms in sorted(nets.items()):
        t_str = " ".join(f"( {i} {p} )" for i, p in terms)
        if nname in bound and nname != "RO_READ":
            stub = pins[nname][0]
            cx2 = stub.left + stub.right
            hw2 = stub.width()  # 280 nm -> 280 DBU half-width at 2000 DBU/um
            lines.append(f"   - {nname} {t_str} + USE SIGNAL")
            lines.append(f"     + FIXED Metal2 ( {cx2} {hw2} ) ( * {stub.top * 2 - hw2} ) ;")
        else:
            lines.append(f"   - {nname} {t_str} + USE SIGNAL ;")
    lines.append("END NETS")
    lines.append("SPECIALNETS 0 ;")
    lines.append("END SPECIALNETS")
    lines.append("END DESIGN")

    router_def = work / "router_input.def"
    router_def.write_text("\n".join(lines) + "\n")
    return lef_dir, router_def


def run_openroad_block_route(work: Path, lef_dir: Path, router_def: Path, placement, profile: RouteProfile) -> Path:
    """Two-pass routing:
    Pass 1 routes ONLY ``profile.m5_capable_nets`` (the nets with Metal5 pins) on Metal1-Metal5.
    Pass 2 adds 0.60 um Metal1..Metal4 keepouts around Pass 1 + full-die Metal5 blockage and routes
    all remaining signal nets strictly on Metal1-Metal4.
    """
    version = profile.version
    out_dir = work / "or_out"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    lef_loads = "\n".join(f'read_lef "{p}"' for p in sorted(lef_dir.glob("*.lef")))
    env = dict(os.environ, PDK_ROOT=str(PDK_ROOT))

    def parse_nets_sec(text: str) -> dict[str, str]:
        sec = text.split("\nNETS ", 1)[1].split("\nEND NETS", 1)[0]
        body = sec.split(";\n", 1)[1]
        out: dict[str, str] = {}
        for item in body.split(";"):
            s = item.strip()
            if not s:
                continue
            assert s.startswith("- "), f"Unexpected DEF net entry: {s[:60]}"
            name, rest_entry = s[2:].strip().split(None, 1)
            out[name] = rest_entry
        return out

    # Build Pass 1 DEF containing only the Metal5-capable nets
    full_txt = router_def.read_text()
    pre_nets, rest = full_txt.split("\nNETS ", 1)
    _, post_nets = rest.split("\nEND NETS\n", 1)
    net_entries = parse_nets_sec(full_txt)
    m5_nets = profile.m5_capable_nets
    if not profile.require_all_m5_nets:
        m5_nets = m5_nets.intersection(net_entries)

    p1_lines = [pre_nets, f"NETS {len(m5_nets)} ;"]
    for nname in sorted(m5_nets):
        p1_lines.append(f"   - {nname} {net_entries[nname]} ;")
    p1_lines.append("END NETS")
    p1_lines.append(post_nets)
    p1_def = work / "router_pass1_m5.def"
    p1_def.write_text("\n".join(p1_lines))

    p1_out = out_dir / "pass1_routed.def"
    p1_drc = out_dir / "pass1.drc"
    p1_tcl = work / "route_pass1.tcl"
    p1_tcl.write_text(f"""
{lef_loads}
read_def "{p1_def}"
set_thread_count 8
set_routing_layers -signal Metal1-Metal5 -clock Metal2-Metal5
pin_access
global_route -allow_congestion -congestion_iterations 40 -verbose
detailed_route -output_drc "{p1_drc}" -droute_end_iter 40 -verbose 1
write_def "{p1_out}"
puts "PASS1_IS_ROUTED: [design_is_routed -verbose]"
""")
    p1_log = out_dir / "openroad_pass1.log"
    with p1_log.open("w") as logf:
        subprocess.run(["openroad", "-no_init", "-exit", str(p1_tcl)], env=env, check=True, stdout=logf, stderr=subprocess.STDOUT)
    if "PASS1_IS_ROUTED: 1" not in p1_log.read_text() or p1_drc.read_text().strip():
        print("PASS1 LOG TAIL:\n", "\n".join(p1_log.read_text().splitlines()[-40:]))
        raise RuntimeError(f"Pass 1 ({', '.join(sorted(m5_nets))}) routing failed or left DRC violations!")

    # Extract Pass 1 routed masks, add 0.60 um keepout blockages on Metal1..Metal4 for Pass 2,
    # and route all remaining signal nets strictly on Metal1-Metal4!
    lefs_for_masks = sorted(lef_dir.glob("*.lef"))
    p1_masks = route_masks(p1_out, KLAYOUT_LYT, lefs=lefs_for_masks)
    adj_vias = {
        "Metal1": ("Via1",),
        "Metal2": ("Via1", "Via2"),
        "Metal3": ("Via2", "Via3"),
        "Metal4": ("Via3", "Via4"),
    }
    extra_blk_lines = []
    extra_blk_count = 0
    w2 = placement.width_nm * 2
    h2 = placement.height_nm * 2
    outline_2x = db.Region(db.Box(0, 0, w2, h2))
    for lname in ("Metal1", "Metal2", "Metal3", "Metal4"):
        reg = p1_masks[lname].dup() if lname in p1_masks else db.Region()
        for vname in adj_vias[lname]:
            if vname in p1_masks:
                reg += p1_masks[vname]
        if reg.is_empty():
            continue
        # p1_masks is already in 0.5 nm DBU (2000 DBU/um); size by 1200 DBU = 0.60 um!
        reg = (reg.sized(1200) & outline_2x).merged()
        rects = []
        for poly in reg.each():
            for part in poly.decompose_trapezoids():
                b = part.bbox()
                rects.append(f"      RECT ( {b.left} {b.bottom} ) ( {b.right} {b.top} )")
        if rects:
            rects[-1] += " ;"
            extra_blk_count += 1
            extra_blk_lines.append(f"   - LAYER {lname}")
            extra_blk_lines.extend(rects)

    # Also block 100% of Metal5 across the entire block in Pass 2 so signal nets use 0 um of Metal5,
    # while keeping Metal1-Metal5 active in TritonRoute's layer vector (avoiding Via4 vector bounds assert)!
    extra_blk_count += 1
    extra_blk_lines.append("   - LAYER Metal5")
    extra_blk_lines.append(f"      RECT ( 0 0 ) ( {w2} {h2} ) ;")

    if "\nBLOCKAGES " in pre_nets:
        b_head, b_rest = pre_nets.split("\nBLOCKAGES ", 1)
        old_cnt_str, b_body_rest = b_rest.split(" ;\n", 1)
        b_body, b_after = b_body_rest.split("\nEND BLOCKAGES", 1)
        new_pre_nets = (
            f"{b_head}\nBLOCKAGES {int(old_cnt_str) + extra_blk_count} ;\n"
            f"{b_body}\n" + "\n".join(extra_blk_lines) + f"\nEND BLOCKAGES{b_after}"
        )
    else:
        new_pre_nets = pre_nets + f"\nBLOCKAGES {extra_blk_count} ;\n" + "\n".join(extra_blk_lines) + "\nEND BLOCKAGES"

    rem_nets = {k: v for k, v in net_entries.items() if k not in m5_nets}
    p2_lines = [new_pre_nets, f"NETS {len(rem_nets)} ;"]
    for nname in sorted(rem_nets):
        p2_lines.append(f"   - {nname} {rem_nets[nname]} ;")
    p2_lines.append("END NETS")
    p2_lines.append(post_nets)
    p2_def = work / "router_pass2_m14.def"
    p2_def.write_text("\n".join(p2_lines))

    routed_def = out_dir / "routed.def"
    drc_rpt = out_dir / "detail.drc"
    cong_rpt = out_dir / "congestion.rpt"
    tcl = work / f"route_block_{version}.tcl"
    tcl.write_text(f"""
{lef_loads}
read_def "{p2_def}"
set_thread_count 8
set_routing_layers -signal Metal1-Metal5 -clock Metal2-Metal5
pin_access
global_route -allow_congestion -congestion_iterations {profile.pass2_congestion_iterations} -congestion_report_file "{cong_rpt}" -verbose
detailed_route -output_drc "{drc_rpt}" -droute_end_iter {profile.pass2_droute_end_iter} -verbose 1
write_def "{routed_def}"
set complete [design_is_routed -verbose]
puts "BLOCK_{version.upper()}_DESIGN_IS_ROUTED: $complete"
""")
    log_path = out_dir / "openroad.log"
    with log_path.open("w") as logf:
        subprocess.run(["openroad", "-no_init", "-exit", str(tcl)], env=env, check=True, stdout=logf, stderr=subprocess.STDOUT)

    log_txt = log_path.read_text()
    print("\n".join(log_txt.splitlines()[-35:]))
    if f"BLOCK_{version.upper()}_DESIGN_IS_ROUTED: 1" not in log_txt:
        raise RuntimeError(f"OpenROAD reported unrouted nets in cryo_char_block {version}!")
    drc_txt = drc_rpt.read_text().strip() if drc_rpt.is_file() else "MISSING"
    if drc_txt:
        print("DETAIL DRC REPORT SAMPLE:\n", drc_txt[:2000])
        raise RuntimeError(f"TritonRoute left DRC findings ({drc_txt.count('violation type:')} violations)!")
    return routed_def


def write_final_block_def(
    path: Path,
    placement,
    macros: dict[str, Macro],
    contract: dict,
    pins: dict[str, list[db.Box]],
    nets: dict[str, list[tuple[str, str]]],
) -> None:
    """Write 1000-DBU/um canonical cryo_char_block.def matching layout.netlist & verification/test_block*.py."""
    order = interface.pin_names(contract)
    lines = [
        "VERSION 5.8 ;",
        f"DESIGN {contract['top']} ;",
        "UNITS DISTANCE MICRONS 1000 ;",
        f"DIEAREA ( 0 0 ) ( {placement.width_nm} {placement.height_nm} ) ;",
        f"COMPONENTS {len(placement.kept)} ;",
    ]
    for name in placement.kept:
        x, y = placement.macros[name]
        inst = block_build.CONTROLLER_INSTANCE if name == CONTROLLER else name
        lines.append(f"   - {inst} {macros[name].lef_master} + FIXED ( {x} {y} ) N ;")
    lines.append("END COMPONENTS")
    lines.append(f"PINS {len(order)} ;")
    for name in order:
        spec = contract["pins"][name]
        lines.append(f"   - {name} + NET {name} + DIRECTION {spec['direction']} + USE {spec['use']}")
        for box in pins[name]:
            lines.append(f"     + PORT + LAYER {spec['layer']} ( 0 0 ) ( {box.width()} {box.height()} )")
            lines.append(f"       + FIXED ( {box.left} {box.bottom} ) N")
        lines[-1] += " ;"
    lines.append("END PINS")

    sig_nets = [k for k in sorted(nets) if k not in ("VDD", "VSS")]
    lines.append(f"NETS {len(sig_nets)} ;")
    for nname in sig_nets:
        use = contract["pins"][nname]["use"] if nname in contract["pins"] else "SIGNAL"
        t_str = " ".join(f"( {i} {p} )" for i, p in nets[nname])
        lines.append(f"   - {nname} {t_str} + USE {use} ;")
    lines.append("END NETS")

    lines.append("SPECIALNETS 2 ;")
    for sname, use in (("VDD", "POWER"), ("VSS", "GROUND")):
        t_str = " ".join(f"( {i} {p} )" for i, p in nets[sname])
        lines.append(f"   - {sname} {t_str} + USE {use} ;")
    lines.append("END SPECIALNETS")
    lines.append("END DESIGN")
    path.write_text("\n".join(lines) + "\n")
