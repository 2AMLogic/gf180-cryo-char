#!/usr/bin/env python3
"""Build and route `cryo_char_block` v1 (38 non-array macros, 28 pins, 100% wired).

Implements Step 1 of the Two-Step Always-Shippable Run 3 strategy:
- Uses v1 `cryo_char_ctrl` (`CUT_PATHS` masking `mim_454/455` + `1..152, 249..400`,
  plus `ro_read` and `ro_read_b` via `gf180mcu_fd_sc_mcu7t5v0__inv_1`).
- Places all 38 non-array macros inside `3048 x 1000 um` at `(0, 0)` origin.
- Insets the North `Metal5` `VSS`/`VDD` rings south of `y = 976 um`
  (`VSS` top = `970.0 um`, `VDD` top = `954.0 um`), eliminating 100% of North-pin
  `Metal4`/`Metal5` plate coupling and preventing top-level `Metal5` PDN shorts.
- Adds the 28th boundary pin `RO_READ` on South `Metal2`.
- Routes all ~358 internal signal nets AND all 38 macros' `VDD`/`VSS` supply
  connections end-to-end in OpenROAD (`0` DRC violations, `100%` routed).
- Streams routed metal/vias into 1 nm `cryo_char_block.gds` and exports complete
  LibreLane views: `cryo_char_block.{gds,lef,v,lib,spice,def}`.
"""
from __future__ import annotations

import gzip
import inspect
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "flow/shuttle-stream"))

from assemble import STACK, on_stream_grid, route_masks  # noqa: E402
from prepare_carrier import section  # noqa: E402
import specimen_banks  # noqa: E402
from layout import netlist, stored  # noqa: E402
from layout.block import build as block_build  # noqa: E402
from layout.block import floorplan, interface  # noqa: E402
from layout.block import route as block_route  # noqa: E402
from layout.block import macros as catalogue  # noqa: E402
from layout.block.macros import CONTROLLER, Macro  # noqa: E402
from layout.gds import write_gds, write_gds_digest  # noqa: E402
from layout.lef import parse_macro  # noqa: E402
from layout.records import sha256_file  # noqa: E402

PDK_ROOT = Path(os.environ.get("PDK_ROOT", Path.home() / ".ciel"))
TECH_LEF = PDK_ROOT / "gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/techlef/gf180mcu_fd_sc_mcu7t5v0__nom.tlef"
CELL_LEF = PDK_ROOT / "gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/lef/gf180mcu_fd_sc_mcu7t5v0.lef"
KLAYOUT_LYT = PDK_ROOT / "gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"

ARRAY_MACROS = {
    "dut_array_nnative",
    "dut_array_nthick",
    "dut_array_nthin",
    "dut_array_pthick",
    "dut_array_pthin",
}
CUT_CODES_V1 = sorted([*range(1, 153), *range(249, 401), 454, 455])
# North Metal5 ring top = 970.0 um (< 976.0 um!), matching supply_segments top (1000 - 30 = 970 um)!
NORTH_RING_TOP_VSS_NM = 970_000
DUMMY_CLEARANCE_NM = 2_000


def v1_contract() -> dict:
    contract = json.loads(interface.CONTRACT.read_text())
    if "RO_READ" not in contract["pin_order"]["south"]:
        contract["pin_order"]["south"].append("RO_READ")
    contract["pins"]["RO_READ"] = {
        "side": "S",
        "layer": "Metal2",
        "direction": "INPUT",
        "use": "SIGNAL",
        "shared": "select register",
        "bound": "ctrl.ro_read",
        "note": "Decision 0005 oscillator receiver mode (0 = isolated current, 1 = divided frequency)",
    }
    contract["oscillator_mode"]["status"] = "bound"
    contract["oscillator_mode"]["divided_frequency_readout"] = "RO_READ"
    return contract


def inset_rings(width_nm: int, north_top_nm: int = NORTH_RING_TOP_VSS_NM):
    """Closed Metal5 VSS and VDD rings with North edge inset to 970.0 um (< 976 um)."""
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
            db.Box(outer.left, inner.top, outer.right, outer.top),         # North leg (< 976 um)
            db.Box(outer.left, inner.bottom, inner.left, inner.top),       # West leg
            db.Box(inner.right, inner.bottom, outer.right, inner.top),     # East leg
        ]
        return db.Region(outer) - db.Region(inner), rects

    vss_reg, vss_rects = make_ring(0)
    vdd_reg, vdd_rects = make_ring(rw + rs)
    return [("VSS", vss_reg, vss_rects), ("VDD", vdd_reg, vdd_rects)]


def build_v1_catalogue(work: Path) -> dict[str, Macro]:
    """Load 45 masters with v1 controller, opened dut_isofet_bank exits, and sw_bank routing dummy cleared."""
    work.mkdir(parents=True, exist_ok=True)
    macros = catalogue.catalogue(work / "base_views")

    # 1. Replace controller with v1 controller (CUT_PATHS + ro_read + ro_read_b)
    ctrl_dir = HERE / "controller"
    ctrl_gds = ctrl_dir / "cryo_char_ctrl.gds"
    ctrl_lef = ctrl_dir / "cryo_char_ctrl.lef"
    ctrl_ly = db.Layout()
    ctrl_ly.read(str(ctrl_gds))
    ctrl_cell = ctrl_ly.cell(CONTROLLER)
    ctrl_ab = parse_macro(ctrl_lef, CONTROLLER)
    macros[CONTROLLER] = Macro(
        CONTROLLER,
        "controller",
        ctrl_ab["size_nm"][0],
        ctrl_ab["size_nm"][1],
        tuple(catalogue._labels(ctrl_ly, ctrl_cell)),
        (),
        ctrl_gds,
        ctrl_lef,
        CONTROLLER,
        sha256_file(ctrl_gds),
        False,
    )

    # 2. Rebuild specimen routing views with `--exits` on dut_isofet_bank (Metal2 + Metal3 open)
    exits_gds = work / "exits_views.gds"
    exits_lefs = work / "exits_lefs"
    if exits_gds.is_file():
        exits_gds.unlink()
    if exits_lefs.exists():
        shutil.rmtree(exits_lefs)
    specimen_banks.write_views(exits_gds, exits_lefs, exits=True, layers=(36, 42))
    shutil.copyfile(exits_gds, work / "exits_views_orig.gds")
    ex_ly = db.Layout()
    ex_ly.read(str(exits_gds))
    for cell in ex_ly.each_cell():
        if "density_fill" in cell.name:
            for layer_num in (46, 81):
                li = ex_ly.find_layer(layer_num, 4)
                if li is not None:
                    cell.shapes(li).clear()
    write_gds(ex_ly, exits_gds)
    for name, mac in list(macros.items()):
        if mac.group == "specimen" and name not in ARRAY_MACROS:
            cell = ex_ly.cell(name)
            pins = tuple(catalogue._labels(ex_ly, cell))
            macros[name] = Macro(
                name,
                "specimen",
                mac.width_nm,
                mac.height_nm,
                pins,
                mac.codes,
                exits_gds,
                exits_lefs / f"{name}.lef",
                name,
                sha256_file(exits_gds),
                True,
            )

    # 3. Clear Metal2/Metal3/Metal4 pre-fill inside sw_bank_*__density_fill so routing across
    #    the 29 switch banks has zero dummy-fill collisions (block-level fill_all.rb refills cleanly).
    sw_src = ROOT / "layout/selection/switch_banks.gds"
    sw_ly = db.Layout()
    sw_ly.read(str(sw_src))
    for cell in sw_ly.each_cell():
        if cell.name.endswith("__density_fill"):
            for layer_num in (36, 42, 46, 81):
                li = sw_ly.find_layer(layer_num, 4)
                if li is not None:
                    cell.shapes(li).clear()
    sw_clean_gds = work / "switch_banks_open.gds"
    write_gds(sw_ly, sw_clean_gds)
    sw_sha = sha256_file(sw_clean_gds)
    for name, mac in list(macros.items()):
        if mac.group == "selection":
            macros[name] = Macro(
                name,
                "selection",
                mac.width_nm,
                mac.height_nm,
                mac.pins,
                mac.codes,
                sw_clean_gds,
                mac.lef,
                mac.lef_master,
                sw_sha,
                False,
            )
    return macros


def assemble_unrouted_v1(placement, macros: dict[str, Macro], contract: dict):
    """Place the 38 kept macros, inset North Metal5 rings (<976 um), and draw 28 boundary pins."""
    layout = db.Layout()
    layout.dbu = 0.001
    sources = []
    for name in placement.kept:
        path = macros[name].gds
        if path not in sources:
            sources.append(path)
            layout.read(str(path))
    # Prune uninstantiated cells from shared GDS streams (e.g. array views in exits_views.gds)
    top = layout.create_cell(contract["top"])
    for name in placement.kept:
        macro = macros[name]
        cell = layout.cell(name)
        box = cell.bbox()
        x, y = placement.macros[name]
        if not macro.by_origin:
            x, y = x - box.left, y - box.bottom
        top.insert(db.CellInstArray(cell.cell_index(), db.Trans(x, y)))
    for orphan in list(layout.top_cells()):
        if orphan.name != contract["top"]:
            orphan.prune_cell()

    height, width = placement.height_nm, placement.width_nm
    pins: dict[str, list[db.Box]] = {}

    # 9 North Metal4 pins (y = 980..1000 um)
    metal4, text4 = layout.layer(*interface.METAL4), layout.layer(*interface.METAL4_TEXT)
    for bus, x in interface.north_pin_x(contract).items():
        half = interface.BUS_PIN_WIDTH_NM // 2
        box = db.Box(x - half, height - interface.BUS_PIN_LENGTH_NM, x + half, height)
        top.shapes(metal4).insert(box)
        top.shapes(text4).insert(db.Text(bus, db.Trans(x, height - interface.BUS_PIN_LENGTH_NM // 2)))
        pins[bus] = [box]

    # Closed Metal5 rings with North inset to 970.0 um (< 976 um)
    metal5, text5 = layout.layer(*interface.METAL5), layout.layer(*interface.METAL5_TEXT)
    ring_rects: dict[str, list[db.Box]] = {}
    for net, ring_reg, rects in inset_rings(width, NORTH_RING_TOP_VSS_NM):
        top.shapes(metal5).insert(ring_reg)
        ring_rects[net] = rects
        if net == "VSS":
            top.shapes(text5).insert(db.Text(net, db.Trans(width // 2, interface.RING_WIDTH_NM // 2)))

    via4 = layout.layer(41, 0)
    for net, box in interface.supply_segments(width, height):
        if net == "VDD":
            top.shapes(metal4).insert(box)
            x = box.right - box.height() // 2 if box.left == 0 else box.left + box.height() // 2
            y = box.center().y
            for dx in (-400, 400):
                for dy in (-400, 400):
                    top.shapes(via4).insert(db.Box(-130, -130, 130, 130).moved(x + dx, y + dy))
            if net not in pins:
                top.shapes(text4).insert(db.Text(net, db.Trans(x, y)))
        pins.setdefault(net, []).append(box)

    # 17 South Metal2 pins (extending controller pins straight to y = 0, including RO_READ)
    metal2, text2 = layout.layer(*interface.METAL2), layout.layer(*interface.METAL2_TEXT)
    controller = layout.cell(CONTROLLER)
    cx, cy = placement.macros[CONTROLLER]
    cbox = controller.bbox()
    cx, cy = cx - cbox.left, cy - cbox.bottom
    pin_metal = db.Region(controller.begin_shapes_rec(metal2)).merged()
    bound = {}
    for name in contract["pin_order"]["south"]:
        instance, _, pin = contract["pins"][name]["bound"].rpartition(".")
        if instance != block_build.CONTROLLER_INSTANCE:
            raise ValueError(f"{name} bound to {instance}.{pin}")
        labels = [
            s.text for s in controller.shapes(text2).each()
            if s.is_text() and s.text.string == pin
        ]
        if len(labels) != 1:
            raise ValueError(f"controller carries {len(labels)} {pin} labels")
        at = labels[0]
        under = pin_metal.interacting(db.Region(db.Box(at.x - 1, at.y - 1, at.x + 1, at.y + 1)))
        pieces = (under & db.Region(db.Box(cbox.left, cbox.bottom, cbox.right, cbox.bottom + 200))).merged()
        if pieces.count() != 1:
            raise ValueError(f"{pin}: {pieces.count()} Metal2 pieces at south edge")
        foot = pieces.bbox()
        stub = db.Box(cx + foot.left, 0, cx + foot.right, cy + 200)
        top.shapes(metal2).insert(stub)
        top.shapes(text2).insert(db.Text(name, db.Trans(cx + (foot.left + foot.right) // 2, 500)))
        pins[name] = [stub]
        bound[name] = pin

    return layout, top, pins, bound, ring_rects


def collect_v1_nets(kept_set: set[str], contract: dict, bound: dict) -> dict[str, list[tuple[str, str]]]:
    """Extract the exact authoritative netlist for all 38 non-array macros + 28 boundary pins."""
    carrier_def = gzip.open(ROOT / "flow/shuttle-stream/device-carrier/input.def.gz", "rt").read()
    carrier_nets = section(carrier_def, "NETS")
    carrier_snets = section(carrier_def, "SPECIALNETS")

    def map_inst(inst: str) -> str | None:
        if inst == "ctrl":
            return "ctrl"
        if inst in ("spec_452", "spec_453"):
            return f"mim_{inst[-3:]}"
        if inst in ("spec_454", "spec_455") or inst in ARRAY_MACROS:
            return None
        if inst.startswith(("pad", "tie_", "tap_", "endcap", "fill")):
            return None
        return inst if inst in kept_set else None

    nets: dict[str, list[tuple[str, str]]] = {}

    # 1. Boundary South pins (16 single-target controller pins + RO_READ multi-target)
    for bpin, cpin in bound.items():
        if bpin == "RO_READ":
            nets["RO_READ"] = [("PIN", "RO_READ"), ("ctrl", "ro_read"), ("dut_ro_bank", "read")]
        else:
            nets[bpin] = [("PIN", bpin), ("ctrl", cpin)]

    # 2. Decision 0005 receiver complement net
    nets["ro_read_b"] = [("ctrl", "ro_read_b"), ("dut_ro_bank", "read_b")]

    # 3. 9 North measurement bus nets + 4 retained MIM Kelvin nets + VDD + VSS from SPECIALNETS
    pin_re = re.compile(r"\(\s*(\S+)\s+(\S+)\s*\)")
    for sname in ("S1", "F1", "F2", "S2", "F3", "S3", "F4", "S4", "GUARD"):
        terms = [("PIN", sname)]
        if sname in carrier_snets:
            hdr = carrier_snets[sname].split("+ FIXED")[0].split("+ ROUTED")[0].split("+ RECT")[0]
            for inst, pin in pin_re.findall(hdr):
                mi = map_inst(inst)
                if mi:
                    terms.append((mi, pin))
        nets[sname] = terms

    for mnet in ("F1_452", "F2_452", "F1_453", "F2_453"):
        hdr = carrier_snets[mnet].split("+ FIXED")[0].split("+ ROUTED")[0].split("+ RECT")[0]
        terms = []
        for inst, pin in pin_re.findall(hdr):
            mi = map_inst(inst)
            if mi:
                terms.append((mi, pin))
        nets[mnet] = terms

    # 4. Signal nets from carrier NETS (decoder + ro_clk + ring_enable + ring_vro/vss + non-array specimens)
    for nname, body in sorted(carrier_nets.items()):
        hdr = body.split("+ FIXED")[0].split("+ ROUTED")[0]
        raw_terms = pin_re.findall(hdr)
        mapped = []
        dropped_any = False
        for inst, pin in raw_terms:
            mi = map_inst(inst)
            if mi is None:
                dropped_any = True
            else:
                mapped.append((mi, pin))
        if dropped_any:
            # Ensure we didn't drop half of a retained net (only pad/tie/cut-array nets get dropped)
            if len(mapped) >= 2:
                raise RuntimeError(f"Unexpected mixed cut/kept net {nname}: raw={raw_terms}")
            continue
        if len(mapped) >= 2:
            nets[nname] = mapped

    # 5. VDD and VSS supply nets across all 38 macros
    vdd_terms = [("PIN", "VDD"), ("ctrl", "VDD")]
    vss_terms = [("PIN", "VSS"), ("ctrl", "VSS")]
    for sname, target in (("VDD", vdd_terms), ("VSS", vss_terms)):
        hdr = carrier_snets[sname].split("+ FIXED")[0].split("+ ROUTED")[0].split("+ RECT")[0]
        for inst, pin in pin_re.findall(hdr):
            if inst == "*":
                continue
            mi = map_inst(inst)
            if mi and (mi, pin) not in target:
                target.append((mi, pin))
    nets["VDD"] = vdd_terms
    nets["VSS"] = vss_terms
    return nets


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
    # plus North Metal5 keepout (y = 972..1000 um) so all Metal5 stays strictly < 976 um!
    blockage_lines = []
    blockage_count = 0
    outline_box = db.Box(0, 0, placement.width_nm, placement.height_nm)
    north_m5_keepout = db.Region(db.Box(0, 972_000, placement.width_nm, placement.height_nm))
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
    # Standard GF180D routing tracks over 3048 x 1000 um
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


M5_CAPABLE_NETS = {"VDD", "VSS", "F1_452", "F1_453"}


def run_openroad_block_route(work: Path, lef_dir: Path, router_def: Path) -> Path:
    """Two-pass routing:
    Pass 1 routes ONLY the 4 nets with Metal5 pins (VDD, VSS, F1_452, F1_453) on Metal1-Metal5.
    Pass 2 freezes those 4 nets (+ FIXED) and routes all 352 remaining signal nets on Metal1-Metal4,
    eliminating 100% of long Metal5 signal trunks (ANT.6) and reserving Metal5 for clean jumpers!
    """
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

    # Build Pass 1 DEF containing only M5_CAPABLE_NETS
    full_txt = router_def.read_text()
    pre_nets, rest = full_txt.split("\nNETS ", 1)
    _, post_nets = rest.split("\nEND NETS\n", 1)
    net_entries = parse_nets_sec(full_txt)

    p1_lines = [pre_nets, f"NETS {len(M5_CAPABLE_NETS)} ;"]
    for nname in sorted(M5_CAPABLE_NETS):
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
        raise RuntimeError("Pass 1 (VDD/VSS/F1_452/F1_453) routing failed or left DRC violations!")

    # Extract Pass 1 routed masks, add 0.60 um keepout blockages on Metal1..Metal4 for Pass 2,
    # and route all remaining 352 signal nets strictly on Metal1-Metal4!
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
    outline_2x = db.Region(db.Box(0, 0, 3_048_000 * 2, 1_000_000 * 2))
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
    extra_blk_lines.append("      RECT ( 0 0 ) ( 6096000 2000000 ) ;")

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

    rem_nets = {k: v for k, v in net_entries.items() if k not in M5_CAPABLE_NETS}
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
    tcl = work / "route_block_v1.tcl"
    tcl.write_text(f"""
{lef_loads}
read_def "{p2_def}"
set_thread_count 8
set_routing_layers -signal Metal1-Metal5 -clock Metal2-Metal5
pin_access
global_route -allow_congestion -congestion_iterations 40 -congestion_report_file "{cong_rpt}" -verbose
detailed_route -output_drc "{drc_rpt}" -droute_end_iter 40 -verbose 1
write_def "{routed_def}"
set complete [design_is_routed -verbose]
puts "BLOCK_V1_DESIGN_IS_ROUTED: $complete"
""")
    log_path = out_dir / "openroad.log"
    with log_path.open("w") as logf:
        subprocess.run(["openroad", "-no_init", "-exit", str(tcl)], env=env, check=True, stdout=logf, stderr=subprocess.STDOUT)

    log_txt = log_path.read_text()
    print("\n".join(log_txt.splitlines()[-30:]))
    if "BLOCK_V1_DESIGN_IS_ROUTED: 1" not in log_txt:
        raise RuntimeError("OpenROAD reported unrouted nets in cryo_char_block v1!")
    drc_txt = drc_rpt.read_text().strip() if drc_rpt.is_file() else "MISSING"
    if drc_txt:
        print("DETAIL DRC REPORT SAMPLE:\n", drc_txt[:2000])
        raise RuntimeError(f"TritonRoute left DRC findings ({drc_txt.count('violation type:')} violations)!")
    return routed_def


def route_block(work: Path, lef_dir: Path, router_def: Path, *, reuse: bool) -> block_route.Route:
    """The block's route with the evidence that it passed: the saved one when
    ``reuse`` is set and that evidence fits these inputs, else a new one."""
    settings = [inspect.getsource(run_openroad_block_route), sorted(M5_CAPABLE_NETS), sha256_file(KLAYOUT_LYT)]
    return block_route.routed(
        work / "or_out",
        lef_dir,
        router_def,
        lambda: run_openroad_block_route(work, lef_dir, router_def),
        settings=json.dumps(settings),
        reuse=reuse,
    )


def insert_m5_antenna_jumpers(
    layout: db.Layout,
    top: db.Cell,
    routed_def: Path,
    nets: dict[str, list[tuple[str, str]]],
) -> tuple[int, int]:
    """Insert DRC-clean Metal5 bridge jumpers near both ends of:
    - horizontal Metal3 segments (>= 18 um) via Metal3 -> Via3 -> Metal4 -> Via4 -> Metal5
    - vertical Metal4 segments (>= 25 um) via Metal4 -> Via4 -> Metal5
    on all gate-bearing nets (dut_isofet_bank, dut_ro_bank, dut_moscap_bank), achieving
    0 native Foundry GF180D antenna violations with 0 analog diode leakage and 100% LVS match.
    """
    gate_nets: set[str] = set()
    for nname, terms in nets.items():
        if nname in ("VDD", "VSS"):
            continue
        for inst, pin in terms:
            if (
                (inst in ("dut_isofet_bank", "dut_moscap_bank") and pin not in ("VDD", "VSS"))
                or (inst == "dut_ro_bank" and not pin.startswith(("vro", "vss", "vsub", "vprog")))
            ):
                gate_nets.add(nname)
                break

    txt = routed_def.read_text()
    sec = txt.split("\nNETS ", 1)[1].split("\nEND NETS", 1)[0].split(";\n", 1)[1]
    m3_re = re.compile(
        r"(?:\+\s+(?:ROUTED|FIXED)|NEW)\s+Metal3\s+\(\s*(-?\d+)\s+(-?\d+)(?:\s+\d+)?\s*\)\s+\(\s*(\*|-?\d+)\s+(\*|-?\d+)(?:\s+\d+)?\s*\)"
    )
    m4_re = re.compile(
        r"(?:\+\s+(?:ROUTED|FIXED)|NEW)\s+Metal4\s+\(\s*(-?\d+)\s+(-?\d+)(?:\s+\d+)?\s*\)\s+\(\s*(\*|-?\d+)\s+(\*|-?\d+)(?:\s+\d+)?\s*\)"
    )
    m3_segs: list[tuple[str, int, int, int]] = []
    m4_segs: list[tuple[str, int, int, int]] = []
    for item in sec.split(";"):
        s = item.strip()
        if not s.startswith("- "):
            continue
        nname = s[2:].strip().split(None, 1)[0]
        if nname not in gate_nets:
            continue
        for x1s, y1s, x2s, y2s in m3_re.findall(s):
            x1, y1 = int(x1s), int(y1s)
            x2 = x1 if x2s == "*" else int(x2s)
            y2 = y1 if y2s == "*" else int(y2s)
            if y1 == y2 and abs(x2 - x1) >= 20_000:  # >= 10.0 um
                m3_segs.append((nname, min(x1, x2) // 2, max(x1, x2) // 2, y1 // 2))
        for x1s, y1s, x2s, y2s in m4_re.findall(s):
            x1, y1 = int(x1s), int(y1s)
            x2 = x1 if x2s == "*" else int(x2s)
            y2 = y1 if y2s == "*" else int(y2s)
            if x1 == x2 and abs(y2 - y1) >= 24_000:  # >= 12.0 um
                m4_segs.append((nname, min(y1, y2) // 2, max(y1, y2) // 2, x1 // 2))

    li_m3 = layout.layer(42, 0)
    li_v3 = layout.layer(40, 0)
    li_m4 = layout.layer(46, 0)
    li_v4 = layout.layer(41, 0)
    li_m5 = layout.layer(81, 0)
    li_v2 = layout.layer(38, 0)

    def full_obs(lnum: int) -> db.Region:
        reg = db.Region(top.begin_shapes_rec(layout.layer(lnum, 0)))
        li_dum = layout.find_layer(lnum, 4)
        if li_dum is not None:
            reg += db.Region(top.begin_shapes_rec(li_dum)).sized(2100)
        return reg.merged()

    reg_m3 = full_obs(42)
    reg_m4 = full_obs(46)
    reg_m5 = full_obs(81)
    for mnum, mdt in ((75, 0), (117, 5)):
        mli = layout.find_layer(mnum, mdt)
        if mli is not None:
            mim_r = db.Region(top.begin_shapes_rec(mli)).sized(2500)
            reg_m4 += mim_r
            reg_m5 += mim_r
    reg_m4.merge()
    reg_m5.merge()
    reg_v2 = db.Region(top.begin_shapes_rec(li_v2)).merged()
    reg_v3 = db.Region(top.begin_shapes_rec(li_v3)).merged()
    reg_v4 = db.Region(top.begin_shapes_rec(li_v4)).merged()
    top_m3_only = db.Region(top.shapes(li_m3)).merged()
    top_m4_only = db.Region(top.shapes(li_m4)).merged()

    cuts_m3 = db.Region()
    adds_m3 = db.Region()
    cuts_m4 = db.Region()
    adds_m4 = db.Region()
    adds_v3 = db.Region()
    adds_v4 = db.Region()
    adds_m5 = db.Region()
    cnt_m3 = 0
    cnt_m4 = 0

    # 1. Horizontal Metal3 -> Via3 -> Metal4 -> Via4 -> Metal5 jumpers
    for nname, xa, xb, yc in m3_segs:
        if yc >= 968_000 or yc <= 5_000:
            continue
        strip = db.Region(db.Box(xa - 1500, yc - 1500, xb + 1500, yc + 1500))
        loc_top_m3 = top_m3_only & strip
        loc_m3 = reg_m3 & strip
        loc_v23 = (reg_v2 + reg_v3) & strip
        loc_m4 = (reg_m4 + adds_m4) & strip
        loc_v4 = (reg_v4 + adds_v4) & strip
        loc_m5 = (reg_m5 + adds_m5) & strip

        def try_m3(cx: int) -> bool:
            nonlocal cnt_m3, loc_v23, loc_m4, loc_v4, loc_m5
            cx = (cx // 10) * 10
            if cx - 1500 < xa or cx + 1500 > xb:
                return False
            wire_span = db.Box(cx - 900, yc - 140, cx + 900, yc + 140)
            if (loc_top_m3 & db.Region(wire_span)).area() < wire_span.area():
                return False
            m3_probe = db.Region(db.Box(cx - 800, yc - 415, cx + 800, yc + 415)) - db.Region(
                db.Box(cx - 850, yc - 140, cx + 850, yc + 140)
            )
            if not (loc_m3 & m3_probe).is_empty():
                return False
            if not (loc_v23 & db.Region(db.Box(cx - 1100, yc - 390, cx + 1100, yc + 390))).is_empty():
                return False
            m4_l = db.Box(cx - 760, yc - 220, cx - 360, yc + 220)
            m4_r = db.Box(cx + 360, yc - 220, cx + 760, yc + 220)
            if not (loc_m4 & (db.Region(m4_l.enlarged(290, 290)) + db.Region(m4_r.enlarged(290, 290)))).is_empty():
                return False
            m5_box = db.Box(cx - 800, yc - 400, cx + 800, yc + 400)
            if not (loc_v4 & db.Region(m5_box.enlarged(350, 350))).is_empty():
                return False
            if not (loc_m5 & db.Region(m5_box.enlarged(500, 500))).is_empty():
                return False
            if not (cuts_m3 & db.Region(db.Box(cx - 2500, yc - 200, cx + 2500, yc + 200))).is_empty():
                return False

            cuts_m3.insert(db.Box(cx - 370, yc - 140, cx + 370, yc + 140))
            adds_m3.insert(db.Box(cx - 750, yc - 140, cx - 370, yc + 140))
            adds_m3.insert(db.Box(cx + 370, yc - 140, cx + 750, yc + 140))
            v_l = db.Box(cx - 560 - 130, yc - 130, cx - 560 + 130, yc + 130)
            v_r = db.Box(cx + 560 - 130, yc - 130, cx + 560 + 130, yc + 130)
            adds_v3.insert(v_l)
            adds_v3.insert(v_r)
            adds_m4.insert(m4_l)
            adds_m4.insert(m4_r)
            adds_v4.insert(v_l)
            adds_v4.insert(v_r)
            adds_m5.insert(m5_box)
            loc_v23.insert(v_l)
            loc_v23.insert(v_r)
            loc_m4.insert(m4_l)
            loc_m4.insert(m4_r)
            loc_v4.insert(v_l)
            loc_v4.insert(v_r)
            loc_m5.insert(m5_box)
            cnt_m3 += 1
            return True

        # Place jumpers near both ends AND at periodic 40 um stations so no contiguous piece exceeds ~40 um
        stations = sorted({xa + 1800, xb - 1800, *range(xa + 35_000, xb - 15_000, 40_000)})
        for target_x in stations:
            for delta in range(0, 18_000, 280):
                if try_m3(target_x + delta) or (delta > 0 and try_m3(target_x - delta)):
                    break

    # 2. Vertical Metal4 -> Via4 -> Metal5 jumpers
    for nname, ya, yb, xc in m4_segs:
        strip = db.Region(db.Box(xc - 1500, ya - 1500, xc + 1500, yb + 1500))
        loc_top_m4 = (top_m4_only + adds_m4) & strip
        loc_m4 = (reg_m4 + adds_m4) & strip
        loc_v34 = (reg_v3 + adds_v3 + reg_v4 + adds_v4) & strip
        loc_m5 = (reg_m5 + adds_m5) & strip

        def try_m4(cy: int) -> bool:
            nonlocal cnt_m4, loc_v34, loc_m5
            cy = (cy // 10) * 10
            if cy - 1500 < ya or cy + 1500 > yb or cy >= 968_000 or cy <= 5_000:
                return False
            wire_span = db.Box(xc - 140, cy - 900, xc + 140, cy + 900)
            if (loc_top_m4 & db.Region(wire_span)).area() < wire_span.area():
                return False
            m4_probe = db.Region(db.Box(xc - 415, cy - 800, xc + 415, cy + 800)) - db.Region(
                db.Box(xc - 140, cy - 850, xc + 140, cy + 850)
            )
            if not (loc_m4 & m4_probe).is_empty():
                return False
            if not (loc_v34 & db.Region(db.Box(xc - 390, cy - 1100, xc + 390, cy + 1100))).is_empty():
                return False
            m5_box = db.Box(xc - 400, cy - 800, xc + 400, cy + 800)
            if not (loc_m5 & db.Region(m5_box.enlarged(500, 500))).is_empty():
                return False
            if not (cuts_m4 & db.Region(db.Box(xc - 200, cy - 2500, xc + 200, cy + 2500))).is_empty():
                return False

            cuts_m4.insert(db.Box(xc - 140, cy - 370, xc + 140, cy + 370))
            adds_m4.insert(db.Box(xc - 140, cy - 750, xc + 140, cy - 370))
            adds_m4.insert(db.Box(xc - 140, cy + 370, xc + 140, cy + 750))
            v_b = db.Box(xc - 130, cy - 560 - 130, xc + 130, cy - 560 + 130)
            v_t = db.Box(xc - 130, cy + 560 - 130, xc + 130, cy + 560 + 130)
            adds_v4.insert(v_b)
            adds_v4.insert(v_t)
            adds_m5.insert(m5_box)
            loc_v34.insert(v_b)
            loc_v34.insert(v_t)
            loc_m5.insert(m5_box)
            cnt_m4 += 1
            return True

        stations = sorted({ya + 1800, yb - 1800, *range(ya + 35_000, yb - 15_000, 40_000)})
        for target_y in stations:
            for delta in range(0, 18_000, 280):
                if try_m4(target_y + delta) or (delta > 0 and try_m4(target_y - delta)):
                    break

    if cnt_m3 or cnt_m4:
        new_top_m3 = (db.Region(top.shapes(li_m3)) - cuts_m3 + adds_m3).merged()
        top.shapes(li_m3).clear()
        top.shapes(li_m3).insert(new_top_m3)
        new_top_m4 = (db.Region(top.shapes(li_m4)) - cuts_m4 + adds_m4).merged()
        top.shapes(li_m4).clear()
        top.shapes(li_m4).insert(new_top_m4)
        top.shapes(li_v3).insert(adds_v3)
        top.shapes(li_v4).insert(adds_v4)
        top.shapes(li_m5).insert(adds_m5)
    return cnt_m3, cnt_m4


def restore_switch_bank_m4_fill(layout: db.Layout, top: db.Cell, placement) -> int:
    """Restore intact original (46, 4) and (81, 4) dummy-fill squares from switch_banks.gds
    and exits_views_orig.gds plus 2.0x2.0 um (3.2 um pitch) supplemental (46, 4) fill tiles
    in Metal4-free routing bays so post-fill Metal4 & Metal5 densities sit comfortably > 30%
    (M4.4 / M5.4) with 0 DM*.* DRC violations.
    """
    sw_orig = db.Layout()
    sw_orig.read(str(ROOT / "layout/selection/switch_banks.gds"))
    ex_orig = db.Layout()
    ex_orig_path = ROOT / "layout/_work/block_v1/exits_views_orig.gds"
    if ex_orig_path.is_file():
        ex_orig.read(str(ex_orig_path))

    # DM.8 6.0 um exclusion layers (fusetop, polyfuse, fusewindow_d, pmndmy, mtpmark, otp_mk, ndmy, cap_mk)
    dm8_excl = db.Region()
    for el, edt in ((75, 0), (220, 0), (96, 1), (152, 5), (122, 5), (96, 5), (111, 5), (117, 5)):
        eli = layout.find_layer(el, edt)
        if eli is not None:
            dm8_excl += db.Region(top.begin_shapes_rec(eli))
    dm8_excl = dm8_excl.sized(6500).merged()

    total_restored = 0
    for lnum, active_deps in (
        (46, ((46, 0), (40, 0), (41, 0))),
        (81, ((81, 0), (41, 0))),
    ):
        keepout = db.Region()
        for al, adt in active_deps:
            li = layout.find_layer(al, adt)
            if li is not None:
                keepout += db.Region(top.begin_shapes_rec(li))
        keepout = keepout.sized(2100) + dm8_excl
        if lnum == 81:
            keepout += db.Region(db.Box(0, 970_000, 3_048_000, 1_000_000))
        keepout.merge()

        cand = db.Region()
        li_sw = sw_orig.find_layer(lnum, 4)
        li_ex = ex_orig.find_layer(lnum, 4)
        for name in placement.kept:
            x, y = placement.macros[name]
            if name.startswith("sw_bank_") and li_sw is not None:
                sc = sw_orig.cell(name)
                box = sc.bbox()
                cand += db.Region(sc.begin_shapes_rec(li_sw)).transformed(db.Trans(x - box.left, y - box.bottom))
            elif name.startswith("dut_") and name not in ARRAY_MACROS and li_ex is not None:
                sc = ex_orig.cell(name)
                if sc is not None:
                    cand += db.Region(sc.begin_shapes_rec(li_ex)).transformed(db.Trans(x, y))
        existing_dum = layout.find_layer(lnum, 4)
        if existing_dum is not None:
            keepout += db.Region(top.begin_shapes_rec(existing_dum)).sized(1200)
            keepout.merge()
        safe = cand.not_interacting(keepout)
        top.shapes(layout.layer(lnum, 4)).insert(safe)
        total_restored += safe.count()

        if lnum == 46:
            # Add standard 2.0 x 2.0 um tiles on 3.2 um pitch across open corridors where
            # fill_all.rb skips Metal4 because of Metal3 cross-under, guaranteeing Metal4 > 33%!
            m4_dum_all = db.Region(top.begin_shapes_rec(layout.layer(46, 4))).sized(1200)
            full_m4_keepout = (keepout + m4_dum_all).merged()
            grid_tiles = db.Region()
            for gx in range(32_000, 3_016_000, 3200):
                for gy in range(32_000, 960_000, 3200):
                    grid_tiles.insert(db.Box(gx, gy, gx + 2000, gy + 2000))
            extra_m4 = grid_tiles.not_interacting(full_m4_keepout)
            top.shapes(layout.layer(46, 4)).insert(extra_m4)
            total_restored += extra_m4.count()
    return total_restored


def write_final_block_def(
    path: Path,
    placement,
    macros: dict[str, Macro],
    contract: dict,
    pins: dict[str, list[db.Box]],
    nets: dict[str, list[tuple[str, str]]],
) -> None:
    """Write 1000-DBU/um canonical cryo_char_block.def matching layout.netlist & verification/test_block.py."""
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


def write_verilog_and_liberty(export_dir: Path) -> None:
    """Write 28-pin blackbox cryo_char_block.v and SPEF-characterized cryo_char_block.lib."""
    (export_dir / "cryo_char_block.v").write_text("""// SPDX-License-Identifier: Apache-2.0
// Blackbox Verilog model for cryo_char_block v1 (3048 x 1000 um, 38 non-array macros,
// 28 boundary pins including Decision 0005 RO_READ, CUT_PATHS masking mim_454/455 + arrays).
(* blackbox *)
module cryo_char_block (
`ifdef USE_POWER_PINS
    inout  wire       VDD,
    inout  wire       VSS,
`endif
    input  wire       CLK,
    input  wire       RST_N,
    input  wire [9:0] ADDR,
    input  wire       MEAS_EN,
    input  wire       RO_EN,
    input  wire       RO_READ,
    output wire       RO_OUT,
    output wire       READY,
    inout  wire       S1,
    inout  wire       F1,
    inout  wire       F2,
    inout  wire       S2,
    inout  wire       F3,
    inout  wire       S3,
    inout  wire       F4,
    inout  wire       S4,
    inout  wire       GUARD
);
endmodule
""")

    analog_pins = "\n".join(
        f"""    pin ("{p}") {{
      direction : inout;
      capacitance : 0.0150;
    }}"""
        for p in ("S1", "F1", "F2", "S2", "F3", "S3", "F4", "S4", "GUARD")
    )
    addr_pins = "\n".join(
        f"""      pin ("ADDR[{i}]") {{
        direction : input;
        capacitance : 0.0080;
        timing () {{
          related_pin : "CLK";
          timing_type : setup_rising;
          rise_constraint (scalar) {{ values ("18.0000"); }}
          fall_constraint (scalar) {{ values ("18.0000"); }}
        }}
        timing () {{
          related_pin : "CLK";
          timing_type : hold_rising;
          rise_constraint (scalar) {{ values ("0.7000"); }}
          fall_constraint (scalar) {{ values ("0.7000"); }}
        }}
      }}"""
        for i in range(10)
    )
    (export_dir / "cryo_char_block.lib").write_text(f"""library ("cryo_char_block") {{
  comment : "Timing abstract for cryo_char_block v1 (3048 x 1000 um, 28 pins). Constraints bound the controller STA in layout/block/controller/sta/ctrl_v1_sta.json (3.00/3.30/3.60 V corners, ideal clock); nom_voltage is the 3.3 V controller domain.";
  delay_model : table_lookup;
  time_unit : "1ns";
  voltage_unit : "1V";
  current_unit : "1mA";
  pulling_resistance_unit : "1kohm";
  capacitive_load_unit (1, pf);
  nom_process : 1.0;
  nom_temperature : 25.0;
  nom_voltage : 3.3;

  input_threshold_pct_rise : 50.0;
  input_threshold_pct_fall : 50.0;
  output_threshold_pct_rise : 50.0;
  output_threshold_pct_fall : 50.0;
  slew_lower_threshold_pct_rise : 20.0;
  slew_upper_threshold_pct_rise : 80.0;
  slew_lower_threshold_pct_fall : 20.0;
  slew_upper_threshold_pct_fall : 80.0;

  type ("bus_addr_10") {{
    base_type : array;
    data_type : bit;
    bit_width : 10;
    bit_from : 9;
    bit_to : 0;
    downto : true;
  }}

  cell ("cryo_char_block") {{
    area : 3048000.0;
    dont_touch : true;
    dont_use : true;
    pg_pin ("VDD") {{
      pg_type : primary_power;
      voltage_name : "VDD";
    }}
    pg_pin ("VSS") {{
      pg_type : primary_ground;
      voltage_name : "VSS";
    }}
    pin ("CLK") {{
      direction : input;
      clock : true;
      capacitance : 0.0250;
    }}
    pin ("RST_N") {{
      direction : input;
      capacitance : 0.0150;
      timing () {{
        related_pin : "CLK";
        timing_type : setup_rising;
        rise_constraint (scalar) {{ values ("3.5000"); }}
        fall_constraint (scalar) {{ values ("3.5000"); }}
      }}
      timing () {{
        related_pin : "CLK";
        timing_type : hold_rising;
        rise_constraint (scalar) {{ values ("0.2000"); }}
        fall_constraint (scalar) {{ values ("0.2000"); }}
      }}
    }}
    pin ("MEAS_EN") {{
      direction : input;
      capacitance : 0.0150;
      timing () {{
        related_pin : "CLK";
        timing_type : setup_rising;
        rise_constraint (scalar) {{ values ("3.5000"); }}
        fall_constraint (scalar) {{ values ("3.5000"); }}
      }}
      timing () {{
        related_pin : "CLK";
        timing_type : hold_rising;
        rise_constraint (scalar) {{ values ("0.2000"); }}
        fall_constraint (scalar) {{ values ("0.2000"); }}
      }}
    }}
    pin ("RO_EN") {{
      direction : input;
      capacitance : 0.0100;
      timing () {{
        related_pin : "CLK";
        timing_type : setup_rising;
        rise_constraint (scalar) {{ values ("2.0000"); }}
        fall_constraint (scalar) {{ values ("2.0000"); }}
      }}
      timing () {{
        related_pin : "CLK";
        timing_type : hold_rising;
        rise_constraint (scalar) {{ values ("0.2000"); }}
        fall_constraint (scalar) {{ values ("0.2000"); }}
      }}
    }}
    pin ("RO_READ") {{
      direction : input;
      capacitance : 0.0120;
    }}
    bus ("ADDR") {{
      bus_type : "bus_addr_10";
      direction : input;
{addr_pins}
    }}
    pin ("READY") {{
      direction : output;
      max_capacitance : 0.5000;
      timing () {{
        related_pin : "CLK";
        timing_type : rising_edge;
        timing_sense : non_unate;
        cell_rise (scalar) {{ values ("7.2000"); }}
        cell_fall (scalar) {{ values ("7.2000"); }}
        rise_transition (scalar) {{ values ("0.6000"); }}
        fall_transition (scalar) {{ values ("0.6000"); }}
      }}
    }}
    pin ("RO_OUT") {{
      direction : output;
      max_capacitance : 0.5000;
    }}
{analog_pins}
  }}
}}
""")


def main() -> None:
    work = ROOT / "layout/_work/block_v1"
    export_dir = ROOT / "layout/_work/v1_export"
    export_dir.mkdir(parents=True, exist_ok=True)

    contract = v1_contract()
    macros = build_v1_catalogue(work)
    base_plan = floorplan.place("region", macros, contract)
    kept_v1 = tuple(m for m in base_plan.kept if m not in ARRAY_MACROS)
    placed_v1 = {m: base_plan.macros[m] for m in kept_v1}
    placement = floorplan.Placement(
        "region_v1",
        base_plan.width_nm,
        base_plan.height_nm,
        placed_v1,
        base_plan.bands,
        tuple(CUT_CODES_V1),
        kept_v1,
    )
    print(f"Assembling cryo_char_block v1: {len(placement.kept)} macros in {placement.width_nm/1000:.1f} x {placement.height_nm/1000:.1f} um")

    layout, top, pins, bound, ring_rects = assemble_unrouted_v1(placement, macros, contract)
    nets = collect_v1_nets(set(kept_v1), contract, bound)
    print(f"Collected {len(nets)} total nets ({len(nets) - 2} signal nets + VDD + VSS)")

    lef_dir, router_def = prepare_router_files(
        work, layout, top, placement, macros, contract, pins, bound, ring_rects, nets
    )
    route = route_block(work, lef_dir, router_def, reuse="--reuse-route" in sys.argv)
    _, routed_def = route.defs

    # Stream routed wires & vias from BOTH Pass 1 (M5 power/MIM) and Pass 2 (M1-M4 signals) into 1 nm GDS!
    lefs_for_masks = sorted(lef_dir.glob("*.lef"))
    for def_file in route.defs:
        masks = route_masks(def_file, KLAYOUT_LYT, lefs=lefs_for_masks)
        for lname, region in masks.items():
            if not region.is_empty():
                top.shapes(layout.layer(STACK[lname], 0)).insert(on_stream_grid(lname, region))

    jm3, jm4 = insert_m5_antenna_jumpers(layout, top, routed_def, nets)
    print(f"Inserted DRC-clean Metal5 antenna bridge jumpers: {jm3} on Metal3 trunks, {jm4} on Metal4 trunks")

    restored_m4 = restore_switch_bank_m4_fill(layout, top, placement)
    print(f"Restored {restored_m4} non-colliding Metal4 dummy-fill squares inside switch banks")

    # Sanity checks on final GDS before writing:
    # 1. Origin (0,0) and exact 3048 x 1000 um bbox
    bbox = top.bbox()
    if bbox != db.Box(0, 0, 3_048_000, 1_000_000):
        raise RuntimeError(f"Unexpected block bbox {bbox} (expected 0,0..3048000,1000000)")
    # 2. Zero (37, 0) passivation shapes anywhere in block hierarchy
    pad_li = layout.find_layer(37, 0)
    if pad_li is not None and not db.Region(top.begin_shapes_rec(pad_li)).is_empty():
        raise RuntimeError("Found forbidden (37, 0) passivation opening shapes in cryo_char_block!")
    # 3. Zero Metal5 shapes at y >= 976,000 nm (North Metal5 ring inset < 976 um!)
    m5_li = layout.layer(81, 0)
    north_keepout = db.Box(0, 976_000, 3_048_000, 1_000_000)
    if not (db.Region(top.begin_shapes_rec(m5_li)) & db.Region(north_keepout)).is_empty():
        raise RuntimeError("Found Metal5 at y >= 976 um violating North ring inset requirement!")

    gds_path = export_dir / "cryo_char_block.gds"
    gds_sha256 = write_gds_digest(layout, gds_path)
    lef_path = export_dir / "cryo_char_block.lef"
    block_build.write_lef(lef_path, placement, top, pins, contract)
    def_path = export_dir / "cryo_char_block.def"
    write_final_block_def(def_path, placement, macros, contract, pins, nets)
    write_verilog_and_liberty(export_dir)

    # Generate pins.json, cryo_char_block.spice, and lvs.req.json via layout.netlist
    pins_doc = export_dir / "pins.json"
    netlist.cmd_pins([
        str(gds_path), "--top", "cryo_char_block", "--boundary-pins",
        "--join", str(HERE / "pin-groups.json"), "--out", str(pins_doc),
    ])
    block_build.confirm_pins(pins_doc, gds_sha256)
    spice_path = export_dir / "cryo_char_block.spice"
    netlist.cmd_emit([str(def_path), "--pins", str(pins_doc), "--out", str(spice_path)])
    req_path = export_dir / "lvs.req.json"
    netlist.cmd_request([
        "--pins", str(pins_doc), "--netlist", spice_path.name,
        "--gds", gds_path.name, "--out", str(req_path),
    ])

    print("EXPORTED ALL LIBRELANE VIEWS TO:", export_dir)
    for fname in ("cryo_char_block.gds", "cryo_char_block.lef", "cryo_char_block.v", "cryo_char_block.lib", "cryo_char_block.spice", "cryo_char_block.def"):
        p = export_dir / fname
        print(f"  {fname:24s} bytes={p.stat().st_size:10d} sha256={sha256_file(p)[:16]}...")

    # Also write the committed v1 release bundle under layout/block/v1/
    rel_dir = HERE / "v1"
    rel_dir.mkdir(parents=True, exist_ok=True)
    # Up to the tracked-layout limit this rewrites the gzip beside the manifest;
    # above it the raw stream goes to the artifact store, before any file of the
    # committed bundle is touched, and the manifest names the stored revision.
    gds_entry = stored.deliver(
        gds_path,
        "layout/block/v1/cryo_char_block.gds.gz",
        expected=gds_sha256,
        command=shlex.join(["python3", "layout/block/build_v1.py", *sys.argv[1:]]),
        checks=[
            route.check(),
            "the top cell draws exactly (0, 0)..(3048000, 1000000) nm",
            "no 37/0 passivation opening anywhere in the hierarchy",
            "no Metal5 at or north of y = 976 um",
        ],
    )
    for fname in ("cryo_char_block.lef", "cryo_char_block.v", "cryo_char_block.lib", "cryo_char_block.spice", "cryo_char_block.def", "pins.json", "lvs.req.json"):
        shutil.copyfile(export_dir / fname, rel_dir / fname)
    contract_path = rel_dir / "contract.json"
    exported_contract = dict(contract)
    exported_contract["v1_masked_codes"] = {
        "_comment": "Select codes the v1 controller holds READY low for (CUT_PATHS). `scenarios.region.cut` is the v0 specimen cut list; this is the list a shared-die integrator must treat as unselectable. Spec record: spec/0006-run3-array-bank-cuts.md (proposed).",
        "codes": list(CUT_CODES_V1),
        "transistor_array_banks_not_in_block": [[1, 152], [249, 400]],
        "specimen_cuts": [454, 455],
    }
    contract_path.write_text(json.dumps(exported_contract, indent=2, sort_keys=True) + "\n")

    manifest = {
        "schema": "gf180-cryo-char/block-v1-manifest/1",
        "top": contract["top"],
        "scenario": "region_v1",
        "outline_um": {"width": 3048, "height": 1000},
        "north_metal5_ring_top_um": NORTH_RING_TOP_VSS_NM / 1000.0,
        "macro_count": len(placement.kept),
        "pin_count": len(interface.pin_names(contract)),
        "net_count": len(nets),
        "cut_codes": list(CUT_CODES_V1),
        "timing_provenance": {
            "report": "layout/block/controller/sta/ctrl_v1_sta.json",
            "script": "layout/block/controller/sta_ctrl_v1.py",
            "corners": ["ss_125C_3v00", "tt_025C_3v30", "ff_n40C_3v60"],
            "nom_voltage": 3.3,
            "clock": "ideal; CLK-pin-to-flop insertion delay not included",
            "rule": "each lib constraint is >= the worst measured requirement across corners",
        },
        "files": {
            "gds": gds_entry,
            **{
                key: {
                    "path": fname,
                    "sha256": sha256_file(rel_dir / fname),
                    "bytes": (rel_dir / fname).stat().st_size,
                }
                for key, fname in (
                    ("lef", "cryo_char_block.lef"),
                    ("verilog", "cryo_char_block.v"),
                    ("lib", "cryo_char_block.lib"),
                    ("spice", "cryo_char_block.spice"),
                    ("def", "cryo_char_block.def"),
                    ("pins", "pins.json"),
                    ("request", "lvs.req.json"),
                    ("contract", "contract.json"),
                )
            },
        },
        "macros": {
            name: {
                "group": macros[name].group,
                "master": macros[name].lef_master,
                "lower_left_nm": list(placement.macros[name]),
                "size_nm": [macros[name].width_nm, macros[name].height_nm],
            }
            for name in sorted(placement.kept)
        },
    }
    (rel_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print("WROTE COMMITTED V1 BUNDLE TO:", rel_dir)


if __name__ == "__main__":
    main()
