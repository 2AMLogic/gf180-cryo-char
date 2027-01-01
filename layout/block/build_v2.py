#!/usr/bin/env python3
"""Build and route `cryo_char_block` v2 (all 45/45 macros, 28 pins, 386 active codes, 100% wired).

Implements Release A.3 full-catalog `cryo_char_block` v2 (`3,048 x 1,700 um` <= `1,720 um`):
- Restores ALL 5 deferred transistor-array banks (`dut_array_nthin`, `dut_array_pthin`,
  `dut_array_nthick`, `dut_array_pthick`, `dut_array_nnative`: 304 DUT codes) AND BOTH
  perimeter MIM capacitors (`mim_454` `PeriMIMC1` and `mim_455` `PeriMIMC2`: 2 codes) ->
  45/45 populated macros, `CUT_PATHS = 0` (`386` active codes, `0` cut codes).
- Keeps the identical 28-pin North/South/West/East socket convention (`cryo_char_ctrl` at
  `(917.13, 40.00) um` so all 17 South `Metal2` pins have identical X/Y coordinates to v1,
  all 9 North `Metal4` pins at `interface.north_pin_x`, 16 West/East `VDD`/`VSS` ports).
- Insets the North `Metal5` `VSS`/`VDD` rings south of `y = 1,676 um` (`y_max - 24 um`):
  `VSS` top = `1,670.0 um`, `VDD` top = `1,654.0 um`.
- Routes all 1,412 block nets (1,410 signal nets + `VDD` + `VSS`) end-to-end in OpenROAD
  (`0` DRC violations, `100%` routed), inserts pure-metal `Metal5` antenna bridge jumpers,
  restores dummy fill for >30% post-fill `Metal4`/`Metal5` density, and exports complete
  LibreLane views under `layout/block/v2/`.
"""
from __future__ import annotations

import gzip
import inspect
import json
import math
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

WIDTH_NM = 3_048_000
HEIGHT_NM = 1_700_000
# North Metal5 ring top = 1670.0 um (< 1700 - 24 = 1676.0 um!), matching supply_segments top (1700 - 30 = 1670 um)
NORTH_RING_TOP_VSS_NM = HEIGHT_NM - 30_000
NORTH_M5_KEEPOUT_Y_NM = HEIGHT_NM - 28_000
NORTH_M5_LIMIT_Y_NM = HEIGHT_NM - 24_000
DUMMY_CLEARANCE_NM = 2_000

ARRAY_MACROS = {
    "dut_array_nnative",
    "dut_array_nthick",
    "dut_array_nthin",
    "dut_array_pthick",
    "dut_array_pthin",
}
CUT_CODES_V2: list[int] = []
M5_CAPABLE_NETS = {"VDD", "VSS", "F1_452", "F1_453", "F1_454", "F1_455"}


def v2_contract() -> dict:
    contract = json.loads(interface.CONTRACT.read_text())
    contract["outline_um"] = {"width": WIDTH_NM // 1000, "height": HEIGHT_NM // 1000}
    contract["region"] = {
        **contract["region"],
        "width_um": WIDTH_NM // 1000,
        "height_um": HEIGHT_NM // 1000,
    }
    contract["pin_order"]["south"] = [
        p for p in contract["pin_order"]["south"] if p != "RO_READ"
    ] + ["RO_READ"]
    contract["pins"]["RO_READ"] = {
        "side": "S",
        "layer": "Metal2",
        "direction": "INPUT",
        "use": "SIGNAL",
        "shared": "select register",
        "bound": "ctrl.ro_read",
        "note": "Decision 0005 (status: proposed) oscillator receiver mode (0 = isolated current, 1 = divided frequency)",
    }
    contract["oscillator_mode"].update({
        "status": "bound",
        "divided_frequency_readout": "RO_READ",
        "complement": "ctrl.ro_read_b drives dut_ro_bank.read_b",
        "open": ["Decision 0005 ratification", "verification of divided-frequency readout at RO_OUT"],
        "_comment": (
            "RO_READ connects to ctrl.ro_read and dut_ro_bank.read. "
            "The controller drives dut_ro_bank.read_b from ctrl.ro_read_b. "
            "ring_vro and ring_vss connect the ring bank to sw_bank_30 and sw_bank_62. "
            "All eight ring clocks connect to the controller, and ctrl.ro_out connects to RO_OUT. "
            "Decision 0005 is proposed. Divided-frequency readout at RO_OUT is unverified."
        ),
    })
    contract["scenarios"]["region_v2_full_45"] = {
        "cut": [],
        "outline_um": {"width": WIDTH_NM // 1000, "height": HEIGHT_NM // 1000},
        "note": "Release A.3 full 45-macro block restoring all 5 transistor-array banks and both perimeter MIMs (454, 455).",
    }
    return contract


def inset_rings(width_nm: int, north_top_nm: int = NORTH_RING_TOP_VSS_NM):
    """Closed Metal5 VSS and VDD rings with North edge inset to y_max - 30 um (< y_max - 24 um)."""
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
            db.Box(outer.left, outer.bottom, outer.right, inner.bottom),
            db.Box(outer.left, inner.top, outer.right, outer.top),
            db.Box(outer.left, inner.bottom, inner.left, inner.top),
            db.Box(inner.right, inner.bottom, outer.right, inner.top),
        ]
        return db.Region(outer) - db.Region(inner), rects

    vss_reg, vss_rects = make_ring(0)
    vdd_reg, vdd_rects = make_ring(rw + rs)
    return [("VSS", vss_reg, vss_rects), ("VDD", vdd_reg, vdd_rects)]


def build_v2_catalogue(work: Path) -> dict[str, Macro]:
    """Load all 45 masters with v2 controller, opened dut_isofet_bank exits, and sw_bank routing dummy cleared."""
    work.mkdir(parents=True, exist_ok=True)
    macros = catalogue.catalogue(work / "base_views")

    # 1. Replace controller with v2 controller (CUT_PATHS=0 + ro_read + ro_read_b)
    ctrl_dir = HERE / "controller_v2"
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

    # 2. Rebuild all 11 specimen routing views with `--exits` on dut_isofet_bank (Metal2 + Metal3 open)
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
    ex_sha = sha256_file(exits_gds)
    for name, mac in list(macros.items()):
        if mac.group == "specimen":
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
                ex_sha,
                True,
            )

    # 3. Clear Metal2/Metal3/Metal4/Metal5 pre-fill inside sw_bank_*__density_fill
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


def build_v2_placement(macros: dict[str, Macro]) -> floorplan.Placement:
    """Place all 45 macros inside 3048 x 1700 um with wide unobstructed routing corridors."""
    coords: dict[str, tuple[int, int]] = {
        # East Wing: stacked perimeter MIMs (away from all North/South pins and array trunks)
        "mim_454": (2_060_000, 40_000),
        "mim_455": (2_060_000, 847_000),
        # Band A South: passives, oscillators, controller (exact v1 coordinates), small MIMs & isofets
        "dut_moscap_bank": (30_000, 40_000),
        "dut_area_diode_bank": (346_240, 40_000),
        "dut_ro_bank": (596_720, 40_000),
        "cryo_char_ctrl": (917_130, 40_000),
        "dut_pres_bank": (917_130, 330_000),
        "dut_meander_via_bank": (1_210_000, 40_000),
        "mim_452": (1_210_000, 120_000),
        "mim_453": (1_530_000, 120_000),
        "dut_isofet_bank": (1_860_000, 120_000),
        "sw_bank_29": (1_210_000, 290_000),
        "sw_bank_30": (1_445_000, 290_000),
        "sw_bank_28": (1_750_000, 290_000),
        "sw_bank_60": (1_210_000, 380_000),
        "sw_bank_31": (1_445_000, 380_000),
        "sw_bank_62": (1_580_000, 380_000),
        # Band B Middle: 5 transistor-array banks spread across x = 120..1830 um (>255 um inter-macro gaps!)
        "dut_array_nthin": (120_000, 550_000),
        "dut_array_pthin": (500_000, 550_000),
        "dut_array_nthick": (900_000, 550_000),
        "dut_array_pthick": (1_300_000, 550_000),
        "dut_array_nnative": (1_720_000, 550_000),
        # Band C North Row C0 (y = 910 um, 6 switch banks, 27 um inter-bank gaps)
        "sw_bank_05": (38_000, 910_000),
        "sw_bank_06": (372_000, 910_000),
        "sw_bank_07": (706_000, 910_000),
        "sw_bank_19": (1_040_000, 910_000),
        "sw_bank_20": (1_374_000, 910_000),
        "sw_bank_21": (1_708_000, 910_000),
        # Band C North Row C1 (y = 1085 um, 74 um channel above Row C0)
        "sw_bank_26": (38_000, 1_085_000),
        "sw_bank_08": (343_000, 1_085_000),
        "sw_bank_09": (708_000, 1_085_000),
        "sw_bank_16": (968_000, 1_085_000),
        "sw_bank_22": (1_333_000, 1_085_000),
        "sw_bank_25": (1_698_000, 1_085_000),
        # Band C North Row C2 (y = 1260 um, 74 um channel above Row C1)
        "sw_bank_01": (38_000, 1_260_000),
        "sw_bank_02": (372_000, 1_260_000),
        "sw_bank_03": (706_000, 1_260_000),
        "sw_bank_17": (1_040_000, 1_260_000),
        "sw_bank_18": (1_374_000, 1_260_000),
        "sw_bank_23": (1_708_000, 1_260_000),
        # Band C North Row C3 (y = 1420 um, 73 um channel above Row C2, 135 um North analog bus channel!)
        "sw_bank_00": (38_000, 1_420_000),
        "sw_bank_04": (480_000, 1_420_000),
        "sw_bank_27": (937_000, 1_420_000),
        "sw_bank_15": (1_319_000, 1_420_000),
        "sw_bank_24": (1_641_000, 1_420_000),
    }
    if set(coords) != set(macros):
        raise ValueError(f"Placement macro mismatch: missing={set(macros)-set(coords)}, extra={set(coords)-set(macros)}")

    # Strict geometric validation: ring clearance + >= 10.0 um pairwise macro clearance
    boxes: dict[str, tuple[int, int, int, int]] = {}
    for name, (x, y) in coords.items():
        m = macros[name]
        x2, y2 = x + m.width_nm, y + m.height_nm
        if x < 30_000 or y < 40_000 or x2 > WIDTH_NM - 30_000 or y2 > NORTH_RING_TOP_VSS_NM - 30_000:
            raise ValueError(f"Macro {name} at {(x, y, x2, y2)} encroaches on perimeter supply rings!")
        boxes[name] = (x, y, x2, y2)

    names = sorted(boxes)
    for i, a in enumerate(names):
        ax1, ay1, ax2, ay2 = boxes[a]
        for b in names[i + 1:]:
            bx1, by1, bx2, by2 = boxes[b]
            dx = max(0, bx1 - ax2, ax1 - bx2)
            dy = max(0, by1 - ay2, ay1 - by2)
            if max(dx, dy) < 10_000:
                raise ValueError(f"Macros {a} {boxes[a]} and {b} {boxes[b]} closer than 10 um (dx={dx}, dy={dy})!")

    kept = tuple(sorted(coords))
    return floorplan.Placement(
        "region_v2_full_45",
        WIDTH_NM,
        HEIGHT_NM,
        coords,
        (),
        tuple(CUT_CODES_V2),
        kept,
    )


def assemble_unrouted_v2(placement, macros: dict[str, Macro], contract: dict):
    """Place all 45 macros, inset North Metal5 rings (< y_max - 24 um), and draw 28 boundary pins."""
    layout = db.Layout()
    layout.dbu = 0.001
    sources = []
    for name in placement.kept:
        path = macros[name].gds
        if path not in sources:
            sources.append(path)
            layout.read(str(path))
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
    # Top-cell PR_bndry (0/0) required by LibreLane 56-magic-streamout at macro top level
    top.shapes(layout.layer(0, 0)).insert(db.Box(0, 0, width, height))
    pins: dict[str, list[db.Box]] = {}

    # 9 North Metal4 pins (y = height - 20 um .. height)
    metal4, text4 = layout.layer(*interface.METAL4), layout.layer(*interface.METAL4_TEXT)
    for bus, x in interface.north_pin_x(contract).items():
        half = interface.BUS_PIN_WIDTH_NM // 2
        box = db.Box(x - half, height - interface.BUS_PIN_LENGTH_NM, x + half, height)
        top.shapes(metal4).insert(box)
        top.shapes(text4).insert(db.Text(bus, db.Trans(x, height - interface.BUS_PIN_LENGTH_NM // 2)))
        pins[bus] = [box]

    # Closed Metal5 rings with North inset to height - 30 um (< height - 24 um)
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


def collect_v2_nets(kept_set: set[str], contract: dict, bound: dict) -> dict[str, list[tuple[str, str]]]:
    """Extract the authoritative netlist for all 45 populated macros + 28 boundary pins."""
    carrier_def = gzip.open(ROOT / "flow/shuttle-stream/device-carrier/input.def.gz", "rt").read()
    carrier_nets = section(carrier_def, "NETS")
    carrier_snets = section(carrier_def, "SPECIALNETS")

    def map_inst(inst: str) -> str | None:
        if inst == "ctrl":
            return "ctrl"
        if inst in ("spec_452", "spec_453", "spec_454", "spec_455"):
            mi = f"mim_{inst[-3:]}"
            return mi if mi in kept_set else None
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

    # 3. 9 North measurement bus nets + all 8 MIM Kelvin nets (452..455)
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

    for mnet in ("F1_452", "F2_452", "F1_453", "F2_453", "F1_454", "F2_454", "F1_455", "F2_455"):
        hdr = carrier_snets[mnet].split("+ FIXED")[0].split("+ ROUTED")[0].split("+ RECT")[0]
        terms = []
        for inst, pin in pin_re.findall(hdr):
            mi = map_inst(inst)
            if mi:
                terms.append((mi, pin))
        if len(terms) >= 2:
            nets[mnet] = terms

    # 4. Signal nets from carrier NETS (decoder + ro_clk + ring_enable + ring_vro/vss + all 11 specimen banks)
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
            if len(mapped) >= 2:
                raise RuntimeError(f"Unexpected mixed cut/kept net {nname}: raw={raw_terms}")
            continue
        if len(mapped) >= 2:
            nets[nname] = mapped

    # 4b. Restore post-carrier MOScap codes 418, 427..429 (PR #380) on sw_bank_26 + dut_moscap_bank
    #     so zero CMOS transmission-gate enables float and all 4 pfet_03v3 MOScaps are wired.
    for m in (2, 11, 12, 13):
        for net_key, sw_pin in (
            (f"member_enable[{m}]", f"men{m:02d}"),
            (f"member_enable_b[{m}]", f"men_b{m:02d}"),
        ):
            if ("sw_bank_26", sw_pin) not in nets[net_key]:
                nets[net_key].append(("sw_bank_26", sw_pin))

    for mpin in (
        "F1_418",
        "F2_418",
        "F1_427",
        "F2_427",
        "F3_427",
        "F1_428",
        "F2_428",
        "F3_428",
        "F1_429",
        "F2_429",
        "F3_429",
    ):
        nets[mpin] = [("sw_bank_26", mpin), ("dut_moscap_bank", mpin)]

    # 4c. Calibration short (ADDR = 511 on sw_bank_31): 4-wire Kelvin star bridge
    #     joining (F1_511, S1_511) <-> (F2_511, S2_511).
    nets["cal_short_511"] = [
        ("sw_bank_31", "F1_511"),
        ("sw_bank_31", "S1_511"),
        ("sw_bank_31", "F2_511"),
        ("sw_bank_31", "S2_511"),
    ]

    # 5. VDD and VSS supply nets across all 45 macros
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

    # 6. Authoritative completeness check across all 386 active codes in bus-interface.json
    bi = json.loads((ROOT / "layout/selection/bus-interface.json").read_text())
    connected_terms = {term for terms in nets.values() for term in terms}
    for entry in bi["codes"].values():
        for addr_s, pin_list in entry.get("pins", {}).items():
            addr = int(addr_s)
            bank, member = addr >> 4, addr & 15
            sw = f"sw_bank_{bank:02d}"
            for cpin in ("ben", "ben_b", f"men{member:02d}", f"men_b{member:02d}"):
                if (sw, cpin) not in connected_terms:
                    raise RuntimeError(f"Unconnected switch control pin {sw}.{cpin} (ADDR={addr})!")
            if addr == 510:  # CAL-OPEN intentionally leaves F1_510..S2_510 open
                continue
            shared = bi["classes"][entry["class"]]["sense_contact"] == "shared"
            for p in pin_list:
                if shared and p.startswith("S"):
                    continue
                if (sw, p) not in connected_terms:
                    raise RuntimeError(f"Unconnected switch DUT pin {sw}.{p} (ADDR={addr})!")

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
    """Write scratch LEFs and router_input.def (2000 DBU/um)."""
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
            txt = re.sub(r"\bUSE\s+(?:POWER|GROUND|ANALOG)\s*;", "USE SIGNAL ;", txt)
            (lef_dir / f"10_{src_lef.stem}_{len(seen_lefs)}.lef").write_text(txt)

    blockage_lines = []
    blockage_count = 0
    outline_box = db.Box(0, 0, placement.width_nm, placement.height_nm)
    north_m5_keepout = db.Region(db.Box(0, NORTH_M5_KEEPOUT_Y_NM, placement.width_nm, placement.height_nm))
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
            hw2 = stub.width()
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


def run_openroad_block_route(work: Path, lef_dir: Path, router_def: Path, placement) -> Path:
    """Two-pass routing:
    Pass 1 routes ONLY the Metal5-capable nets (VDD, VSS, F1_452..F1_455) on Metal1-Metal5.
    Pass 2 adds 0.60 um Metal1..Metal4 keepouts around Pass 1 + full-die Metal5 blockage and routes
    all remaining signal nets strictly on Metal1-Metal4.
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

    full_txt = router_def.read_text()
    pre_nets, rest = full_txt.split("\nNETS ", 1)
    _, post_nets = rest.split("\nEND NETS\n", 1)
    net_entries = parse_nets_sec(full_txt)
    m5_nets = sorted(n for n in M5_CAPABLE_NETS if n in net_entries)

    p1_lines = [pre_nets, f"NETS {len(m5_nets)} ;"]
    for nname in m5_nets:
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
        raise RuntimeError("Pass 1 (VDD/VSS/F1_452..455) routing failed or left DRC violations!")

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

    rem_nets = {k: v for k, v in net_entries.items() if k not in set(m5_nets)}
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
    tcl = work / "route_block_v2.tcl"
    tcl.write_text(f"""
{lef_loads}
read_def "{p2_def}"
set_thread_count 8
set_routing_layers -signal Metal1-Metal5 -clock Metal2-Metal5
pin_access
global_route -allow_congestion -congestion_iterations 50 -congestion_report_file "{cong_rpt}" -verbose
detailed_route -output_drc "{drc_rpt}" -droute_end_iter 64 -verbose 1
write_def "{routed_def}"
set complete [design_is_routed -verbose]
puts "BLOCK_V2_DESIGN_IS_ROUTED: $complete"
""")
    log_path = out_dir / "openroad.log"
    with log_path.open("w") as logf:
        subprocess.run(["openroad", "-no_init", "-exit", str(tcl)], env=env, check=True, stdout=logf, stderr=subprocess.STDOUT)

    log_txt = log_path.read_text()
    print("\n".join(log_txt.splitlines()[-35:]))
    if "BLOCK_V2_DESIGN_IS_ROUTED: 1" not in log_txt:
        raise RuntimeError("OpenROAD reported unrouted nets in cryo_char_block v2!")
    drc_txt = drc_rpt.read_text().strip() if drc_rpt.is_file() else "MISSING"
    if drc_txt:
        print("DETAIL DRC REPORT SAMPLE:\n", drc_txt[:2000])
        raise RuntimeError(f"TritonRoute left DRC findings ({drc_txt.count('violation type:')} violations)!")
    return routed_def


def route_block(work: Path, lef_dir: Path, router_def: Path, placement, *, reuse: bool) -> block_route.Route:
    """The block's route with the evidence that it passed: the saved one when
    ``reuse`` is set and that evidence fits these inputs, else a new one."""
    settings = [inspect.getsource(run_openroad_block_route), sorted(M5_CAPABLE_NETS), sha256_file(KLAYOUT_LYT)]
    return block_route.routed(
        work / "or_out",
        lef_dir,
        router_def,
        lambda: run_openroad_block_route(work, lef_dir, router_def, placement),
        settings=json.dumps(settings),
        reuse=reuse,
    )


def insert_m5_antenna_jumpers(
    layout: db.Layout,
    top: db.Cell,
    routed_def: Path,
    nets: dict[str, list[tuple[str, str]]],
) -> tuple[int, int, int]:
    """Insert DRC-clean pure-metal bridge jumpers on gate-bearing nets (dut_array_* F2_* gates,
    dut_isofet_bank, dut_moscap_bank, dut_ro_bank):
    - Vertical Metal2 (>= 16 um) -> Via2 -> Metal3 -> Via3 -> Metal4 -> Via4 -> Metal5
    - Horizontal Metal3 (>= 10 um) -> Via3 -> Metal4 -> Via4 -> Metal5
    - Vertical Metal4 (>= 12 um) -> Via4 -> Metal5
    with 28 um periodic station pitch (7.84 um^2 / 0.0616 um^2 = 127 << 200 even on min-size 0.22x0.28 um gates!).
    """
    gate_nets: set[str] = set()
    for nname, terms in nets.items():
        if nname in ("VDD", "VSS"):
            continue
        for inst, pin in terms:
            if (
                (inst in ("dut_isofet_bank", "dut_moscap_bank") and pin not in ("VDD", "VSS"))
                or (inst == "dut_ro_bank" and not pin.startswith(("vro", "vss", "vsub", "vprog")))
                or (inst in ARRAY_MACROS and pin.startswith("F2_"))
            ):
                gate_nets.add(nname)
                break

    txt = routed_def.read_text()
    sec = txt.split("\nNETS ", 1)[1].split("\nEND NETS", 1)[0].split(";\n", 1)[1]
    seg_re = {
        "Metal2": re.compile(
            r"(?:\+\s+(?:ROUTED|FIXED)|NEW)\s+Metal2\s+\(\s*(-?\d+)\s+(-?\d+)(?:\s+\d+)?\s*\)\s+\(\s*(\*|-?\d+)\s+(\*|-?\d+)(?:\s+\d+)?\s*\)"
        ),
        "Metal3": re.compile(
            r"(?:\+\s+(?:ROUTED|FIXED)|NEW)\s+Metal3\s+\(\s*(-?\d+)\s+(-?\d+)(?:\s+\d+)?\s*\)\s+\(\s*(\*|-?\d+)\s+(\*|-?\d+)(?:\s+\d+)?\s*\)"
        ),
        "Metal4": re.compile(
            r"(?:\+\s+(?:ROUTED|FIXED)|NEW)\s+Metal4\s+\(\s*(-?\d+)\s+(-?\d+)(?:\s+\d+)?\s*\)\s+\(\s*(\*|-?\d+)\s+(\*|-?\d+)(?:\s+\d+)?\s*\)"
        ),
    }
    m2_segs: list[tuple[str, int, int, int]] = []
    m3_segs: list[tuple[str, int, int, int]] = []
    m4_segs: list[tuple[str, int, int, int]] = []
    for item in sec.split(";"):
        s = item.strip()
        if not s.startswith("- "):
            continue
        nname = s[2:].strip().split(None, 1)[0]
        if nname not in gate_nets:
            continue
        for x1s, y1s, x2s, y2s in seg_re["Metal2"].findall(s):
            x1, y1 = int(x1s), int(y1s)
            x2 = x1 if x2s == "*" else int(x2s)
            y2 = y1 if y2s == "*" else int(y2s)
            if x1 == x2 and abs(y2 - y1) >= 32_000:  # >= 16.0 um
                m2_segs.append((nname, min(y1, y2) // 2, max(y1, y2) // 2, x1 // 2))
        for x1s, y1s, x2s, y2s in seg_re["Metal3"].findall(s):
            x1, y1 = int(x1s), int(y1s)
            x2 = x1 if x2s == "*" else int(x2s)
            y2 = y1 if y2s == "*" else int(y2s)
            if y1 == y2 and abs(x2 - x1) >= 20_000:  # >= 10.0 um
                m3_segs.append((nname, min(x1, x2) // 2, max(x1, x2) // 2, y1 // 2))
        for x1s, y1s, x2s, y2s in seg_re["Metal4"].findall(s):
            x1, y1 = int(x1s), int(y1s)
            x2 = x1 if x2s == "*" else int(x2s)
            y2 = y1 if y2s == "*" else int(y2s)
            if x1 == x2 and abs(y2 - y1) >= 20_000:  # >= 10.0 um
                m4_segs.append((nname, min(y1, y2) // 2, max(y1, y2) // 2, x1 // 2))

    li_m2 = layout.layer(36, 0)
    li_v2 = layout.layer(38, 0)
    li_m3 = layout.layer(42, 0)
    li_v3 = layout.layer(40, 0)
    li_m4 = layout.layer(46, 0)
    li_v4 = layout.layer(41, 0)
    li_m5 = layout.layer(81, 0)
    li_v1 = layout.layer(35, 0)

    def full_obs(lnum: int) -> db.Region:
        reg = db.Region(top.begin_shapes_rec(layout.layer(lnum, 0)))
        li_dum = layout.find_layer(lnum, 4)
        if li_dum is not None:
            reg += db.Region(top.begin_shapes_rec(li_dum)).sized(2100)
        return reg.merged()

    reg_m2 = full_obs(36)
    reg_m3 = full_obs(42)
    reg_m4 = full_obs(46)
    reg_m5 = full_obs(81)
    for mnum, mdt in ((75, 0), (117, 5)):
        mli = layout.find_layer(mnum, mdt)
        if mli is not None:
            mim_r = db.Region(top.begin_shapes_rec(mli)).sized(2500)
            reg_m3 += mim_r
            reg_m4 += mim_r
            reg_m5 += mim_r
    reg_m3.merge()
    reg_m4.merge()
    reg_m5.merge()
    reg_v1 = db.Region(top.begin_shapes_rec(li_v1)).merged()
    reg_v2 = db.Region(top.begin_shapes_rec(li_v2)).merged()
    reg_v3 = db.Region(top.begin_shapes_rec(li_v3)).merged()
    reg_v4 = db.Region(top.begin_shapes_rec(li_v4)).merged()
    top_m2_only = db.Region(top.shapes(li_m2)).merged()
    top_m3_only = db.Region(top.shapes(li_m3)).merged()
    top_m4_only = db.Region(top.shapes(li_m4)).merged()

    y_jmax = NORTH_RING_TOP_VSS_NM - 2_000
    cuts_m2 = db.Region()
    adds_m2 = db.Region()
    adds_v2 = db.Region()
    cuts_m3 = db.Region()
    adds_m3 = db.Region()
    cuts_m4 = db.Region()
    adds_m4 = db.Region()
    adds_v3 = db.Region()
    adds_v4 = db.Region()
    adds_m5 = db.Region()
    cnt_m2 = 0
    cnt_m3 = 0
    cnt_m4 = 0

    # 0. Vertical Metal2 -> Via2 -> Metal3 -> Via3 -> Metal4 -> Via4 -> Metal5 jumpers
    for nname, ya, yb, xc in m2_segs:
        strip = db.Region(db.Box(xc - 1500, ya - 1500, xc + 1500, yb + 1500))
        loc_top_m2 = top_m2_only & strip
        loc_m2 = reg_m2 & strip
        loc_v12 = (reg_v1 + reg_v2 + adds_v2) & strip
        loc_m3 = (reg_m3 + adds_m3) & strip
        loc_v3 = (reg_v3 + adds_v3) & strip
        loc_m4 = (reg_m4 + adds_m4) & strip
        loc_v4 = (reg_v4 + adds_v4) & strip
        loc_m5 = (reg_m5 + adds_m5) & strip

        def try_m2(cy: int) -> bool:
            nonlocal cnt_m2, loc_v12, loc_m3, loc_v3, loc_m4, loc_v4, loc_m5
            cy = (cy // 10) * 10
            if cy - 1500 < ya or cy + 1500 > yb or cy >= y_jmax or cy <= 5_000:
                return False
            wire_span = db.Box(xc - 140, cy - 900, xc + 140, cy + 900)
            if (loc_top_m2 & db.Region(wire_span)).area() < wire_span.area():
                return False
            m2_probe = db.Region(db.Box(xc - 415, cy - 800, xc + 415, cy + 800)) - db.Region(
                db.Box(xc - 140, cy - 850, xc + 140, cy + 850)
            )
            if not (loc_m2 & m2_probe).is_empty():
                return False
            if not (loc_v12 & db.Region(db.Box(xc - 390, cy - 1100, xc + 390, cy + 1100))).is_empty():
                return False
            pad_b = db.Box(xc - 220, cy - 760, xc + 220, cy - 360)
            pad_t = db.Box(xc - 220, cy + 360, xc + 220, cy + 760)
            pads_290 = db.Region(pad_b.enlarged(290, 290)) + db.Region(pad_t.enlarged(290, 290))
            if not (loc_m3 & pads_290).is_empty() or not (loc_m4 & pads_290).is_empty():
                return False
            m5_box = db.Box(xc - 400, cy - 800, xc + 400, cy + 800)
            if not (loc_v3 & db.Region(m5_box.enlarged(350, 350))).is_empty():
                return False
            if not (loc_v4 & db.Region(m5_box.enlarged(350, 350))).is_empty():
                return False
            if not (loc_m5 & db.Region(m5_box.enlarged(500, 500))).is_empty():
                return False
            if not (cuts_m2 & db.Region(db.Box(xc - 200, cy - 2500, xc + 200, cy + 2500))).is_empty():
                return False

            cuts_m2.insert(db.Box(xc - 140, cy - 370, xc + 140, cy + 370))
            adds_m2.insert(db.Box(xc - 140, cy - 750, xc + 140, cy - 370))
            adds_m2.insert(db.Box(xc - 140, cy + 370, xc + 140, cy + 750))
            v_b = db.Box(xc - 130, cy - 560 - 130, xc + 130, cy - 560 + 130)
            v_t = db.Box(xc - 130, cy + 560 - 130, xc + 130, cy + 560 + 130)
            for target in (adds_v2, adds_v3, adds_v4):
                target.insert(v_b)
                target.insert(v_t)
            for target in (adds_m3, adds_m4):
                target.insert(pad_b)
                target.insert(pad_t)
            adds_m5.insert(m5_box)
            loc_v12.insert(v_b); loc_v12.insert(v_t)
            loc_m3.insert(pad_b); loc_m3.insert(pad_t)
            loc_v3.insert(v_b); loc_v3.insert(v_t)
            loc_m4.insert(pad_b); loc_m4.insert(pad_t)
            loc_v4.insert(v_b); loc_v4.insert(v_t)
            loc_m5.insert(m5_box)
            cnt_m2 += 1
            return True

        stations = sorted({ya + 1800, yb - 1800, *range(ya + 25_000, yb - 12_000, 28_000)})
        for target_y in stations:
            for delta in range(0, 14_000, 280):
                if try_m2(target_y + delta) or (delta > 0 and try_m2(target_y - delta)):
                    break

    # 1. Horizontal Metal3 -> Via3 -> Metal4 -> Via4 -> Metal5 jumpers
    for nname, xa, xb, yc in m3_segs:
        if yc >= y_jmax or yc <= 5_000:
            continue
        strip = db.Region(db.Box(xa - 1500, yc - 1500, xb + 1500, yc + 1500))
        loc_top_m3 = top_m3_only & strip
        loc_m3 = (reg_m3 + adds_m3) & strip
        loc_v23 = (reg_v2 + adds_v2 + reg_v3 + adds_v3) & strip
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
            adds_v3.insert(v_l); adds_v3.insert(v_r)
            adds_m4.insert(m4_l); adds_m4.insert(m4_r)
            adds_v4.insert(v_l); adds_v4.insert(v_r)
            adds_m5.insert(m5_box)
            loc_v23.insert(v_l); loc_v23.insert(v_r)
            loc_m4.insert(m4_l); loc_m4.insert(m4_r)
            loc_v4.insert(v_l); loc_v4.insert(v_r)
            loc_m5.insert(m5_box)
            cnt_m3 += 1
            return True

        stations = sorted({xa + 1800, xb - 1800, *range(xa + 25_000, xb - 12_000, 28_000)})
        for target_x in stations:
            for delta in range(0, 14_000, 280):
                if try_m3(target_x + delta) or (delta > 0 and try_m3(target_x - delta)):
                    break

    # 2. Vertical Metal4 -> Via4 -> Metal5 jumpers
    for nname, ya, yb, xc in m4_segs:
        strip = db.Region(db.Box(xc - 1500, ya - 1500, xc + 1500, yb + 1500))
        loc_top_m4 = top_m4_only & strip
        loc_m4 = (reg_m4 + adds_m4) & strip
        loc_v34 = (reg_v3 + adds_v3 + reg_v4 + adds_v4) & strip
        loc_m5 = (reg_m5 + adds_m5) & strip

        def try_m4(cy: int) -> bool:
            nonlocal cnt_m4, loc_v34, loc_m5
            cy = (cy // 10) * 10
            if cy - 1500 < ya or cy + 1500 > yb or cy >= y_jmax or cy <= 5_000:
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
            adds_v4.insert(v_b); adds_v4.insert(v_t)
            adds_m5.insert(m5_box)
            loc_v34.insert(v_b); loc_v34.insert(v_t)
            loc_m5.insert(m5_box)
            cnt_m4 += 1
            return True

        stations = sorted({ya + 1800, yb - 1800, *range(ya + 25_000, yb - 12_000, 28_000)})
        for target_y in stations:
            for delta in range(0, 14_000, 280):
                if try_m4(target_y + delta) or (delta > 0 and try_m4(target_y - delta)):
                    break

    if cnt_m2:
        new_top_m2 = (db.Region(top.shapes(li_m2)) - cuts_m2 + adds_m2).merged()
        top.shapes(li_m2).clear()
        top.shapes(li_m2).insert(new_top_m2)
        top.shapes(li_v2).insert(adds_v2)
    if cnt_m2 or cnt_m3 or cnt_m4:
        new_top_m3 = (db.Region(top.shapes(li_m3)) - cuts_m3 + adds_m3).merged()
        top.shapes(li_m3).clear()
        top.shapes(li_m3).insert(new_top_m3)
        new_top_m4 = (db.Region(top.shapes(li_m4)) - cuts_m4 + adds_m4).merged()
        top.shapes(li_m4).clear()
        top.shapes(li_m4).insert(new_top_m4)
        top.shapes(li_v3).insert(adds_v3)
        top.shapes(li_v4).insert(adds_v4)
        top.shapes(li_m5).insert(adds_m5)
    return cnt_m2, cnt_m3, cnt_m4


def restore_switch_bank_m4_fill(layout: db.Layout, top: db.Cell, placement, work: Path) -> int:
    """Restore non-colliding original dummy-fill squares plus 3.6x3.6 um (4.8 um pitch,
    1.20 um spacing > 0.98 um DM*.2b, 56.25% local density) supplemental dummy-metal tiles
    across open corridors on Metal1..Metal5 so every layer sits > 31% even before fill_all.rb
    (compensating for the 1.471 mm^2 DM.8 exclusion footprint of restored mim_454 + mim_455)
    with 0 DM*.* / MT.* DRC violations, while leaving the outer 36 um border open so
    fill_all.rb always contributes kept > 0 tiles per layer.
    """
    sw_orig = db.Layout()
    sw_orig.read(str(ROOT / "layout/selection/switch_banks.gds"))
    ex_orig = db.Layout()
    ex_orig_path = work / "exits_views_orig.gds"
    if ex_orig_path.is_file():
        ex_orig.read(str(ex_orig_path))

    dm8_excl = db.Region()
    for el, edt in ((75, 0), (220, 0), (96, 1), (152, 5), (122, 5), (96, 5), (111, 5), (117, 5), (167, 5)):
        eli = layout.find_layer(el, edt)
        if eli is not None:
            dm8_excl += db.Region(top.begin_shapes_rec(eli))
    dm8_excl = dm8_excl.sized(6500)
    res_li = layout.find_layer(110, 5)
    if res_li is not None:
        dm8_excl += db.Region(top.begin_shapes_rec(res_li)).sized(2500)
    dm8_excl.merge()

    m1_extra_excl = db.Region()
    for el, edt in ((22, 0), (22, 4), (30, 0), (30, 4)):
        eli = layout.find_layer(el, edt)
        if eli is not None:
            m1_extra_excl += db.Region(top.begin_shapes_rec(eli))
    m1_extra_excl = m1_extra_excl.sized(2100).merged()

    # 9.0 x 9.0 um tile grid on 10.1 um pitch (1.10 um streets > 0.98 um DM*.2b, < 10 um wide-metal rule,
    # 79.4% base coverage), trimmed directly against full_keepout and decomposed into clean axis-aligned
    # rectangles (>= 0.50 um width/height > 0.44 um MT.1, >= 0.60 um^2 area > 0.5625 um^2 MT.4) verified
    # clean under Euclidean 1.02 um space_check (> 0.98 um DM*.2b)!
    base_tiles = db.Region()
    for gx in range(36_000, placement.width_nm - 46_000, 10_100):
        for gy in range(36_000, NORTH_RING_TOP_VSS_NM - 20_000, 10_100):
            base_tiles.insert(db.Box(gx, gy, gx + 9_000, gy + 9_000))

    total_restored = 0
    chip_area = float(placement.width_nm * placement.height_nm)
    for lname, lnum, active_deps in (
        ("Metal1", 34, ((34, 0), (33, 0), (35, 0))),
        ("Metal2", 36, ((36, 0), (35, 0), (38, 0))),
        ("Metal3", 42, ((42, 0), (38, 0), (40, 0))),
        ("Metal4", 46, ((46, 0), (40, 0), (41, 0))),
        ("Metal5", 81, ((81, 0), (41, 0))),
    ):
        keepout = db.Region()
        for al, adt in active_deps:
            li = layout.find_layer(al, adt)
            if li is not None:
                keepout += db.Region(top.begin_shapes_rec(li))
        keepout = keepout.sized(2100) + dm8_excl
        if lnum == 34:
            keepout += m1_extra_excl
        if lnum == 81:
            keepout += db.Region(db.Box(0, NORTH_RING_TOP_VSS_NM - 4_000, placement.width_nm, placement.height_nm))
        keepout.merge()

        if lnum in (36, 42, 46, 81):
            cand = db.Region()
            li_sw = sw_orig.find_layer(lnum, 4)
            li_ex = ex_orig.find_layer(lnum, 4)
            for name in placement.kept:
                x, y = placement.macros[name]
                if name.startswith("sw_bank_") and li_sw is not None:
                    sc = sw_orig.cell(name)
                    box = sc.bbox()
                    cand += db.Region(sc.begin_shapes_rec(li_sw)).transformed(db.Trans(x - box.left, y - box.bottom))
                elif name.startswith("dut_") and lnum in (46, 81) and li_ex is not None:
                    sc = ex_orig.cell(name)
                    if sc is not None:
                        cand += db.Region(sc.begin_shapes_rec(li_ex)).transformed(db.Trans(x, y))
            existing_dum = layout.find_layer(lnum, 4)
            k_orig = keepout.dup()
            if existing_dum is not None:
                k_orig = (k_orig + db.Region(top.begin_shapes_rec(existing_dum)).sized(1200)).merged()
            safe = cand.not_interacting(k_orig)
            top.shapes(layout.layer(lnum, 4)).insert(safe)
            total_restored += safe.count()

        existing_dum_reg = db.Region(top.begin_shapes_rec(layout.layer(lnum, 4)))
        full_keepout = (keepout + existing_dum_reg.sized(1200)).merged()
        trimmed = base_tiles - full_keepout
        rect_cand = db.Region()
        for poly in trimmed.each():
            for part in poly.decompose_trapezoids():
                b = part.bbox()
                if part.area() == b.area():
                    # Snap inward to 10 nm grid so zero off-grid edges ever exist
                    x1 = ((b.left + 9) // 10) * 10
                    y1 = ((b.bottom + 9) // 10) * 10
                    x2 = (b.right // 10) * 10
                    y2 = (b.top // 10) * 10
                    w, h = x2 - x1, y2 - y1
                    if w >= 500 and h >= 500 and w * h >= 600_000:
                        rect_cand.insert(db.Box(x1, y1, x2, y2))
        # Drop any decomposed rectangle within 1.02 um Euclidean of another (> 0.98 um DM*.2b)
        # or creating a < 0.50 um merged width pinch (> 0.44 um MT.1)
        all_dum_test = existing_dum_reg + rect_cand
        viol = all_dum_test.space_check(1020, False, db.Metrics.Euclidian)
        if not viol.is_empty():
            extra = rect_cand.not_interacting(viol.polygons(20))
        else:
            extra = rect_cand
        extra_m = extra.merged()
        w_viol = extra_m.width_check(500, False, db.Metrics.Euclidian)
        if not w_viol.is_empty():
            extra_m = extra_m.not_interacting(w_viol.polygons(20))
        extra_clean = db.Region()
        for poly in extra_m.each():
            if poly.area() >= 600_000:
                extra_clean.insert(poly)
        top.shapes(layout.layer(lnum, 4)).insert(extra_clean)
        total_restored += extra_clean.count()

        # Verify 0 Euclidean DM*.2b (< 980 nm) and 0 MT.1 (< 440 nm) violations on final dummy layer
        final_dum = db.Region(top.begin_shapes_rec(layout.layer(lnum, 4))).merged()
        dm2b = final_dum.space_check(980, False, db.Metrics.Euclidian)
        if not dm2b.is_empty():
            raise RuntimeError(f"{lname} dummy has {dm2b.count()} DM.2b spacing pairs < 0.98 um!")
        if lnum == 81:
            mt1 = final_dum.width_check(440, False, db.Metrics.Euclidian)
            if not mt1.is_empty():
                raise RuntimeError(f"Metal5 dummy has {mt1.count()} MT.1 width pairs < 0.44 um!")

        combined = (
            db.Region(top.begin_shapes_rec(layout.layer(lnum, 0)))
            + final_dum
        ).merged()
        pct = 100.0 * combined.area() / chip_area
        print(f"  Pre-fill {lname} coverage: {pct:.2f}% (added {extra_clean.count()} merged shapes, 0 DM.2b/MT.1 violations)")
        if pct < 32.0:
            raise RuntimeError(f"Pre-fill {lname} coverage {pct:.2f}% is below 32.0% target (>30.0% rule)!")
    return total_restored


def write_final_block_def(
    path: Path,
    placement,
    macros: dict[str, Macro],
    contract: dict,
    pins: dict[str, list[db.Box]],
    nets: dict[str, list[tuple[str, str]]],
) -> None:
    """Write 1000-DBU/um canonical cryo_char_block.def."""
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


def _guardband(val: float, step: float = 0.5, floor_val: float = 0.2) -> str:
    return f"{max(floor_val, math.ceil((val + 0.05) / step) * step):.4f}"


def write_verilog_and_liberty(export_dir: Path, sta_json_path: Path) -> None:
    """Write 28-pin blackbox cryo_char_block.v and STA-derived cryo_char_block.lib (nom_voltage : 3.3)."""
    w_um = WIDTH_NM // 1000
    h_um = HEIGHT_NM // 1000
    area_um2 = float(w_um * h_um)
    sta_worst = json.loads(sta_json_path.read_text())["worst"]

    addr_setup = _guardband(sta_worst["ADDR"]["setup_requirement_ns"], step=0.5, floor_val=1.0)
    addr_hold = _guardband(sta_worst["ADDR"]["hold_requirement_ns"], step=0.1, floor_val=0.5)
    rst_setup = _guardband(sta_worst["RST_N"]["setup_requirement_ns"], step=0.5, floor_val=1.0)
    rst_hold = _guardband(sta_worst["RST_N"]["hold_requirement_ns"], step=0.1, floor_val=0.2)
    meas_setup = _guardband(sta_worst["MEAS_EN"]["setup_requirement_ns"], step=0.5, floor_val=1.0)
    meas_hold = _guardband(sta_worst["MEAS_EN"]["hold_requirement_ns"], step=0.1, floor_val=0.2)
    ro_en_setup = _guardband(sta_worst.get("RO_EN", {}).get("setup_requirement_ns", 1.5), step=0.5, floor_val=2.0)
    ro_en_hold = _guardband(sta_worst.get("RO_EN", {}).get("hold_requirement_ns", 0.1), step=0.1, floor_val=0.2)
    ready_c2q = _guardband(sta_worst["READY"]["clk_to_out_ns"] + 1.0, step=0.2, floor_val=2.0)

    (export_dir / "cryo_char_block.v").write_text(f"""// SPDX-License-Identifier: Apache-2.0
// Blackbox Verilog model for cryo_char_block v2 ({w_um} x {h_um} um, all 45/45 macros,
// 28 boundary pins including Decision 0005 RO_READ, CUT_PATHS = 0: all 386 codes active).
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
          rise_constraint (scalar) {{ values ("{addr_setup}"); }}
          fall_constraint (scalar) {{ values ("{addr_setup}"); }}
        }}
        timing () {{
          related_pin : "CLK";
          timing_type : hold_rising;
          rise_constraint (scalar) {{ values ("{addr_hold}"); }}
          fall_constraint (scalar) {{ values ("{addr_hold}"); }}
        }}
      }}"""
        for i in range(10)
    )
    (export_dir / "cryo_char_block.lib").write_text(f"""library ("cryo_char_block") {{
  comment : "Timing abstract for cryo_char_block v2 ({w_um} x {h_um} um, 45/45 macros, 28 pins). Constraints computed directly from layout/block/controller_v2/sta/ctrl_v2_sta.json (3.00/3.30/3.60 V corners, ideal clock); nom_voltage is the 3.3 V controller domain.";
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
    area : {area_um2:.1f};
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
        rise_constraint (scalar) {{ values ("{rst_setup}"); }}
        fall_constraint (scalar) {{ values ("{rst_setup}"); }}
      }}
      timing () {{
        related_pin : "CLK";
        timing_type : hold_rising;
        rise_constraint (scalar) {{ values ("{rst_hold}"); }}
        fall_constraint (scalar) {{ values ("{rst_hold}"); }}
      }}
    }}
    pin ("MEAS_EN") {{
      direction : input;
      capacitance : 0.0150;
      timing () {{
        related_pin : "CLK";
        timing_type : setup_rising;
        rise_constraint (scalar) {{ values ("{meas_setup}"); }}
        fall_constraint (scalar) {{ values ("{meas_setup}"); }}
      }}
      timing () {{
        related_pin : "CLK";
        timing_type : hold_rising;
        rise_constraint (scalar) {{ values ("{meas_hold}"); }}
        fall_constraint (scalar) {{ values ("{meas_hold}"); }}
      }}
    }}
    pin ("RO_EN") {{
      direction : input;
      capacitance : 0.0100;
      timing () {{
        related_pin : "CLK";
        timing_type : setup_rising;
        rise_constraint (scalar) {{ values ("{ro_en_setup}"); }}
        fall_constraint (scalar) {{ values ("{ro_en_setup}"); }}
      }}
      timing () {{
        related_pin : "CLK";
        timing_type : hold_rising;
        rise_constraint (scalar) {{ values ("{ro_en_hold}"); }}
        fall_constraint (scalar) {{ values ("{ro_en_hold}"); }}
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
        cell_rise (scalar) {{ values ("{ready_c2q}"); }}
        cell_fall (scalar) {{ values ("{ready_c2q}"); }}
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
    work = ROOT / "layout/_work/block_v2"
    export_dir = ROOT / "layout/_work/v2_export"
    export_dir.mkdir(parents=True, exist_ok=True)
    sta_json_path = HERE / "controller_v2/sta/ctrl_v2_sta.json"
    if not sta_json_path.is_file():
        raise RuntimeError(f"Missing {sta_json_path}: run build_ctrl_v2.py and sta_ctrl_v2.py first!")

    contract = v2_contract()
    macros = build_v2_catalogue(work)
    placement = build_v2_placement(macros)
    print(f"Assembling cryo_char_block v2: {len(placement.kept)} macros in {placement.width_nm/1000:.1f} x {placement.height_nm/1000:.1f} um")

    layout, top, pins, bound, ring_rects = assemble_unrouted_v2(placement, macros, contract)
    nets = collect_v2_nets(set(placement.kept), contract, bound)
    print(f"Collected {len(nets)} total nets ({len(nets) - 2} signal nets + VDD + VSS)")

    lef_dir, router_def = prepare_router_files(
        work, layout, top, placement, macros, contract, pins, bound, ring_rects, nets
    )
    route = route_block(work, lef_dir, router_def, placement, reuse="--reuse-route" in sys.argv)
    _, routed_def = route.defs

    lefs_for_masks = sorted(lef_dir.glob("*.lef"))
    for def_file in route.defs:
        masks = route_masks(def_file, KLAYOUT_LYT, lefs=lefs_for_masks)
        for lname, region in masks.items():
            if not region.is_empty():
                top.shapes(layout.layer(STACK[lname], 0)).insert(on_stream_grid(lname, region))

    jm2, jm3, jm4 = insert_m5_antenna_jumpers(layout, top, routed_def, nets)
    print(f"Inserted DRC-clean Metal5 antenna bridge jumpers: {jm2} on Metal2, {jm3} on Metal3, {jm4} on Metal4")

    restored_m4 = restore_switch_bank_m4_fill(layout, top, placement, work)
    print(f"Restored {restored_m4} non-colliding Metal4/Metal5 dummy-fill squares")

    bbox = top.bbox()
    if bbox != db.Box(0, 0, WIDTH_NM, HEIGHT_NM):
        raise RuntimeError(f"Unexpected block bbox {bbox} (expected 0,0..{WIDTH_NM},{HEIGHT_NM})")
    pr_li = layout.find_layer(0, 0)
    if pr_li is None or db.Region(top.shapes(pr_li)).bbox() != db.Box(0, 0, WIDTH_NM, HEIGHT_NM):
        raise RuntimeError("Missing top-cell PR_bndry (0/0) covering (0,0)..(3048000,1700000)!")
    pad_li = layout.find_layer(37, 0)
    if pad_li is not None and not db.Region(top.begin_shapes_rec(pad_li)).is_empty():
        raise RuntimeError("Found forbidden (37, 0) passivation opening shapes in cryo_char_block v2!")
    m5_li = layout.layer(81, 0)
    north_keepout = db.Box(0, NORTH_M5_LIMIT_Y_NM, WIDTH_NM, HEIGHT_NM)
    if not (db.Region(top.begin_shapes_rec(m5_li)) & db.Region(north_keepout)).is_empty():
        raise RuntimeError(f"Found Metal5 at y >= {NORTH_M5_LIMIT_Y_NM/1000:.1f} um violating North ring inset!")

    gds_path = export_dir / "cryo_char_block.gds"
    gds_sha256 = write_gds_digest(layout, gds_path)
    lef_path = export_dir / "cryo_char_block.lef"
    block_build.write_lef(lef_path, placement, top, pins, contract)
    def_path = export_dir / "cryo_char_block.def"
    write_final_block_def(def_path, placement, macros, contract, pins, nets)
    write_verilog_and_liberty(export_dir, sta_json_path)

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

    print("EXPORTED ALL V2 LIBRELANE VIEWS TO:", export_dir)
    for fname in ("cryo_char_block.gds", "cryo_char_block.lef", "cryo_char_block.v", "cryo_char_block.lib", "cryo_char_block.spice", "cryo_char_block.def"):
        p = export_dir / fname
        print(f"  {fname:24s} bytes={p.stat().st_size:10d} sha256={sha256_file(p)[:16]}...")

    rel_dir = HERE / "v2"
    rel_dir.mkdir(parents=True, exist_ok=True)
    # Up to the tracked-layout limit this rewrites the gzip beside the manifest;
    # above it the raw stream goes to the artifact store, before any file of the
    # committed bundle is touched, and the manifest names the stored revision.
    gds_entry = stored.deliver(
        gds_path,
        "layout/block/v2/cryo_char_block.gds.gz",
        expected=gds_sha256,
        command=shlex.join(["python3", "layout/block/build_v2.py", *sys.argv[1:]]),
        checks=[
            route.check(),
            "the top cell draws exactly (0, 0)..(3048000, 1700000) nm",
            "the top cell's 0/0 PR boundary covers the outline",
            "no 37/0 passivation opening anywhere in the hierarchy",
            "no Metal5 at or north of y = 1676 um",
        ],
    )
    for fname in ("cryo_char_block.lef", "cryo_char_block.v", "cryo_char_block.lib", "cryo_char_block.spice", "cryo_char_block.def", "pins.json", "lvs.req.json"):
        shutil.copyfile(export_dir / fname, rel_dir / fname)
    contract_path = rel_dir / "contract.json"
    contract_path.write_text(json.dumps(contract, indent=2, sort_keys=True) + "\n")

    sources_block = {
        **interface.sources(contract),
        "pin_groups": {
            "name": "layout/block/pin-groups.json",
            "sha256": sha256_file(HERE / "pin-groups.json"),
        },
        "controller_sta": {
            "name": "layout/block/controller_v2/sta/ctrl_v2_sta.json",
            "sha256": sha256_file(sta_json_path),
        },
    }

    manifest = {
        "schema": "gf180-cryo-char/block-v2-manifest/1",
        "top": contract["top"],
        "scenario": "region_v2_full_45",
        "outline_um": {"width": WIDTH_NM // 1000, "height": HEIGHT_NM // 1000},
        "north_metal5_ring_top_um": NORTH_RING_TOP_VSS_NM / 1000.0,
        "macro_count": len(placement.kept),
        "pin_count": len(interface.pin_names(contract)),
        "net_count": len(nets),
        "active_code_count": 386,
        "cut_codes": list(CUT_CODES_V2),
        "sources": sources_block,
        "timing_provenance": {
            "report": "layout/block/controller_v2/sta/ctrl_v2_sta.json",
            "script": "layout/block/controller_v2/sta_ctrl_v2.py",
            "corners": ["ss_125C_3v00", "tt_025C_3v30", "ff_n40C_3v60"],
            "nom_voltage": 3.3,
            "clock": "ideal; CLK-pin-to-flop insertion delay not included",
            "rule": "each lib constraint is computed directly from ctrl_v2_sta.json worst + guardband",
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
    print("WROTE COMMITTED V2 BUNDLE TO:", rel_dir)


if __name__ == "__main__":
    main()
