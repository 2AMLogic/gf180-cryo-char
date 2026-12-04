# /// script
# requires-python = ">=3.11,<3.12"
# dependencies = ["klayout==0.30.14", "gdsfactory==7.27.2"]
# ///
"""Build the GF180D MOS-capacitor and overlap-capacitor cells and their bank from the structure map.

Every structure is drawn by the pinned gf180mcuD FET PCell at the width, length and
finger count of the map's target column. Module-3 overlap codes spread their ten
fingers over the map's 30 um comb by setting the PCell's inter-finger diffusion
length; the other overlap codes and the MOS-capacitor plates keep the PCell default.
Terminals leave each cell as a Metal3 pad named by selection code; the bank's
socket descriptor names the same landings by their selection bus.
"""

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
import tempfile
from contextlib import chdir
from pathlib import Path
from urllib.request import urlopen

from gdsfactory.config import CONF
from klayout import db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from spec.structure_map import MAP, read_map  # noqa: E402

PDK_COMMIT = "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
CODES = range(417, 445)
BANK = "moscap_bank"
FILL_SOURCE = "https://raw.githubusercontent.com/2AMLogic/gf180-efuse-otp/5ff12fe481ca9c52c653896f298aea3241184c51/layout/fill_partitions.py"
FILL_SHA256 = "945cf0d3ebac6e2342eb029c3e293320e28dea642fa928d18b65f8c1916c8c17"
PCELLS = {
    "nfet_03v3": ("nfet", "3.3V"),
    "pfet_03v3": ("pfet", "3.3V"),
    "nfet_06v0": ("nfet", "6V"),
    "pfet_06v0": ("pfet", "6V"),
    "nfet_06v0_nvt": ("nfet_06v0_nvt", None),
}
# Lengths in micrometres.
COMB = 30.0
PLATE_PITCH = 45.0
DEFAULT_LD = 0.52
BUS = 0.4
VIA = 0.26
STUB = 0.5
PAD = 0.5
EXIT = 2.0
BODY_DROP = 0.8
COMB_CLEAR = 0.4
RING_CLEAR = 0.6
WIDE_GATE = 10.0
CELL_GAP = 4.0
COLUMN_GAP = 10.0
MARGIN = 10.0
TARGET = re.compile(
    r"^(?P<device>nfet_\w+|pfet_\w+), (?:(?P<five>five) parallel )?(?P<w>[\d.]+) × (?P<l>[\d.]+) "
    r"(?P<unit>plates|per finger)(?:, (?P<count>\d+) parallel)?(?:; nf=(?P<nf>\d+) per plate)?; (?P<notes>.+)$"
)
COMP, POLY, PPLUS, NPLUS, METAL1, VIA1, METAL2, VIA2, METAL3, BORDER = (
    (22, 0),
    (30, 0),
    (31, 0),
    (32, 0),
    (34, 0),
    (35, 0),
    (36, 0),
    (38, 0),
    (42, 0),
    (63, 0),
)


def rows():
    """Read codes 417-444 of the structure map and classify each one."""
    text = MAP.read_text()
    gated = "An independent source review must confirm this before generation" in text
    found = {}
    for code, cells in read_map(MAP, codes=CODES).items():
        for name, cell in (("workbook cell", cells.cell), ("module", cells.module),
                           ("source device", cells.device)):
            if not cell or len(cell.split()) != 1:
                raise ValueError(f"Map row {code}: the {name} must be one nonempty token: {cell!r}")
        row = dict(code=code, sheet=cells.cell, module=cells.module, source=cells.device,
                   geometry=cells.geometry, terminals=cells.terminals, target=cells.target)
        target = TARGET.match(row["target"])
        if target:
            row.update(target.groupdict())
            row["w"], row["l"] = float(row["w"]), float(row["l"])
            # Five plates are five nf=1 devices; "10 parallel" fingers are one nf=10 device.
            row["count"] = int(row["count"]) if row["count"] else 5
            row["devices"], row["nf"] = (
                (row["count"], 1) if row["unit"] == "plates" else (1, row["count"])
            )
            row["terminals"] = (
                ["g", "sdb"] if "S/D/B strapped" in row["notes"] else ["g", "sd", "b"]
            )
            if gated and "npfet_01v8" in row["source"]:
                row["status"] = "cut"
                row["reason"] = (
                    "npfet_01v8 reading unconfirmed; the map forbids generating it before the source review"
                )
            else:
                row["status"], row["reason"] = "built", ""
        else:
            row.update(
                device=None,
                w=None,
                l=None,
                unit="",
                count=0,
                devices=0,
                nf=0,
                notes="",
                terminals=[],
            )
            row["status"] = "dropped"
            row["reason"] = row["target"].split(" — ", 1)[1].rstrip(".")
        found[row["code"]] = row
    return [found[c] for c in CODES]


def pin(code, terminal):
    return f"s{code}_{terminal}"


def um(box, dbu):
    return [round(v * dbu, 3) for v in (box.left, box.bottom, box.right, box.top)]


def region(layout, cell, layer):
    return db.Region(cell.begin_shapes_rec(layout.layer(*layer))).merged()


def fet(library, layout, row, ld):
    """Instantiate the foundry PCell and classify its Metal1 by terminal."""
    name, volt = PCELLS[row["device"]]
    pcell = layout.register_pcell(name, getattr(library, name)())
    declaration = layout.pcell_declaration(pcell)
    parameters = declaration.get_parameters()
    bulk = "Bulk Tie"
    if row["device"].startswith("nfet") and row["w"] < 0.42:
        # The bulk tie beside contacted fingers clamps W to 0.42 um; the
        # guard ring keeps the map's width and still ties the body.
        bulk = "Guard Ring"
    requested = {
        "w_gate": row["w"],
        "l_gate": row["l"],
        "nf": row["nf"],
        "bulk": bulk,
        "gate_con_pos": "top",
        "con_bet_fin": 1,
        "ld": ld,
    }
    if volt:
        requested["volt"] = volt
    values = [requested.get(p.name, p.default) for p in parameters]
    names = [p.name for p in parameters]
    coerced = declaration.coerce_parameters(layout, values)
    changed = {
        k: coerced[names.index(k)]
        for k, v in requested.items()
        if coerced[names.index(k)] != v
    }
    if changed:
        raise ValueError(
            f"Code {row['code']}: the PCell changes the mapped geometry: {changed}"
        )
    cell = layout.cell(layout.add_pcell_variant(pcell, coerced))
    comp, pplus, nplus = (region(layout, cell, x) for x in (COMP, PPLUS, NPLUS))
    tie = nplus if row["device"].startswith("pfet") else pplus
    found = {"gate": [], "sd": [], "body": [], "ring": None, "ring_inner": None}
    for shape in region(layout, cell, METAL1).each():
        box, over = shape.bbox(), db.Region(shape)
        if (over & comp).is_empty():
            found["gate"].append(box)
        elif (over & tie).is_empty():
            found["sd"].append(box)
        elif shape.holes():
            inner = db.Box()
            for hole in (db.Region(db.Box(box)) - over).each():
                inner += hole.bbox()
            found["ring"], found["ring_inner"] = box, inner
        else:
            found["body"].append(box)
    if row["w"] < 0.42 and row["device"].startswith("nfet") and found["ring"] is None:
        raise ValueError(
            f"Code {row['code']}: the narrow finger device has no guard ring"
        )
    return cell, found


class Artwork:
    """The Metal1 stubs, via1s, Metal2 buses and Metal3 exits wired over the PCells."""

    def __init__(self, layout, top):
        self.layout, self.top = layout, top
        self.sd, self.gate, self.body = [], [], []
        self.ring = self.ring_inner = None
        self.exits = {}

    def um(self, value):
        return round(value / self.layout.dbu)

    def shapes(self, layer):
        return self.top.shapes(self.layout.layer(*layer))

    def box(self, layer, left, bottom, right, top):
        self.shapes(layer).insert(db.Box(left, bottom, right, top))

    def via(self, point):
        h = self.um(VIA) // 2
        self.box(VIA1, point.x - h, point.y - h, point.x + h, point.y + h)

    def place(self, cell, found, dx):
        self.top.insert(db.CellInstArray(cell.cell_index(), db.Trans(dx, 0)))
        shift = db.Vector(dx, 0)
        for kind in ("gate", "sd", "body"):
            getattr(self, kind).extend(b.moved(shift) for b in found[kind])
        if found["ring"]:
            self.ring, self.ring_inner = (
                found["ring"].moved(shift),
                found["ring_inner"].moved(shift),
            )

    def route(self, strapped):
        um, box = self.um, self.box
        poly = region(self.layout, self.top, POLY).bbox()
        floor = min(b.bottom for b in self.sd)
        self.sd_y = (
            self.ring.bottom - um(RING_CLEAR)
            if self.ring
            else min(floor, poly.bottom) - um(COMB_CLEAR)
        )
        # Inside a guard ring no stub fits, so the via1s sit in the PCell's
        # 0.38 um contact squares instead of stubs.
        self.g_y = (
            self.gate[0].center().y
            if self.ring
            else max(b.top for b in self.gate) + um(STUB)
        )
        self.b_y = self.sd_y - um(BODY_DROP)
        self.sd_x, self.g_x, self.b_x = [], [], []
        for b in self.sd:
            x = b.center().x
            if self.ring:
                y = b.center().y
                self.via(db.Point(x, y))
                h = um(BUS) // 2
                box(METAL2, x - h, self.sd_y, x + h, y + um(VIA) // 2 + um(0.02))
            else:
                box(
                    METAL1,
                    b.left,
                    self.sd_y - um(STUB) // 2,
                    b.right,
                    b.bottom + um(0.01),
                )
                self.via(db.Point(x, self.sd_y))
            self.sd_x.append(x)
        for b in self.gate:
            xs = (
                [b.left + um(STUB), b.center().x, b.right - um(STUB)]
                if b.width() > um(WIDE_GATE)
                else [b.center().x]
            )
            if not self.ring:
                if b.width() > um(WIDE_GATE):
                    box(
                        METAL1,
                        b.left,
                        b.top - um(0.01),
                        b.right,
                        self.g_y + um(STUB) // 2,
                    )
                else:
                    h = max(b.width(), um(BUS)) // 2
                    box(
                        METAL1,
                        b.center().x - h,
                        b.top - um(0.01),
                        b.center().x + h,
                        self.g_y + um(STUB) // 2,
                    )
            for x in xs:
                self.via(db.Point(x, b.center().y if self.ring else self.g_y))
                self.g_x.append(x)
        if self.ring:
            corner = db.Box(
                self.ring_inner.right,
                self.ring.bottom,
                self.ring.right,
                self.ring_inner.bottom,
            )
            self.corner = corner.center()
            self.via(self.corner)
            self.b_x = [self.corner.x]
        else:
            for b in self.body:
                y = self.sd_y if strapped else self.b_y
                box(METAL1, b.left, y - um(STUB) // 2, b.right, b.bottom + um(0.01))
                self.via(db.Point(b.center().x, y))
                (self.sd_x if strapped else self.b_x).append(b.center().x)
        self.strap = strapped

    def buses(self, side):
        um, box, h = self.um, self.box, self.um(BUS) // 2
        spans = [
            (min(self.sd_x) - h, max(self.sd_x) + h, self.sd_y),
            (min(self.g_x) - h, max(self.g_x) + h, self.g_y),
        ]
        if self.b_x and not self.strap:
            spans.append(
                (
                    min(self.b_x) - h,
                    max(self.b_x) + h,
                    self.b_y if not self.ring else self.corner.y,
                )
            )
        if side == "left":
            self.exit_x = min(s[0] for s in spans) - um(EXIT)
            for left, right, y in spans:
                box(METAL2, self.exit_x - h, y - h, right, y + h)
        else:
            self.exit_x = max(s[1] for s in spans) + um(EXIT)
            for left, right, y in spans:
                box(METAL2, left, y - h, self.exit_x + h, y + h)

    def exit(self, name, y):
        x, p, v = self.exit_x, self.um(PAD) // 2, self.um(VIA) // 2
        self.box(VIA2, x - v, y - v, x + v, y + v)
        self.box(METAL3, x - p, y - p, x + p, y + p)
        self.shapes((METAL3[0], 10)).insert(db.Text(name, db.Trans(x, y)))
        self.exits[name] = db.Point(x, y)


def build_cell(library, layout, row):
    top = layout.create_cell(f"s{row['code']}")
    art = Artwork(layout, top)
    ld = DEFAULT_LD
    if "comb" in row["notes"]:
        spacing = 0.19 if row["device"].endswith("03v3") else 0.31
        ld = (COMB - row["count"] * row["l"] - 2 * spacing) / (row["count"] - 1)
    cell, found = fet(library, layout, row, ld)
    # Keep 1 um between neighbouring plates including the 6 V dual gate (DV.2 asks 0.44).
    pitch = max(PLATE_PITCH, math.ceil(cell.bbox().width() * layout.dbu + 1.0) + 0.5)
    for plate in range(row["devices"]):
        art.place(cell, found, art.um(plate * pitch))
    art.route(strapped="sdb" in row["terminals"])
    art.buses("left" if row["unit"] == "plates" else "right")
    ys = {
        "g": art.g_y,
        "sdb": art.sd_y,
        "sd": art.sd_y,
        "b": art.corner.y if art.ring else art.b_y,
    }
    for terminal in row["terminals"]:
        art.exit(pin(row["code"], terminal), ys[terminal])
    row["ld_um"], row["bulk"], row["pitch_um"] = (
        ld,
        "Guard Ring" if art.ring else "Bulk Tie",
        pitch,
    )
    return top, art, cell


def devices(row, body=None, drain=None, scoped=False):
    """The M cards of one code. Terminals are the cell's own pins unless a bank-level
    net name is given for the body or the common source/drain. A bank flattens every
    code into one subcircuit, so `scoped` names each instance by its code."""
    g = pin(row["code"], "g")
    t = drain or pin(row["code"], row["terminals"][1])
    b = body or pin(row["code"], row["terminals"][-1])
    prefix = f"{row['code']}_" if scoped else ""
    return [
        f"M{prefix}{i + 1} {t} {g} {t} {b} {row['device']} W={row['w']:g}U L={row['l']:g}U"
        for i in range(row["devices"] * row["nf"])
    ], (g, t, b)


def substrate(row):
    """The NMOS body is the p-substrate. A PFET body is its own isolated N-well, so a
    strapped PFET keeps its `sdb` terminal apart from the substrate."""
    return row["device"].startswith("nfet")


def references(built, out):
    cells, bank, ports = [], [], ["sub"]
    for row in built:
        cards, (g, t, b) = devices(row)
        cells += [
            f".subckt s{row['code']} {' '.join(dict.fromkeys((g, t, b)))}",
            *cards,
            ".ends",
            "",
        ]
        cards, (g, t, b) = devices(
            row,
            body="sub" if substrate(row) else None,
            drain="sub" if substrate(row) and "sdb" in row["terminals"] else None,
            scoped=True,
        )
        bank += cards
        ports += [p for p in (g, t, b) if p != "sub"]
    ports = list(dict.fromkeys(ports))
    bank = [f".subckt {BANK} {' '.join(ports)}", *bank, ".ends", ""]
    (out / "moscap_cells.spice").write_text("\n".join(cells))
    (out / "moscap_bank.spice").write_text("\n".join(bank))
    return ports


def socket(outline_um, pins, interface):
    """The placeable macro's `klt.socket/1` contract: every bank landing under its
    selection-bus name from layout/selection/bus-interface.json. The stream keeps its
    `s<code>_<role>` labels and names the p-substrate once as `sub`; only the socket
    translates, so the DRC and LVS records stand on the unchanged stream."""
    pins_out = []
    for label, (x, y) in pins.items():
        if label == "sub":
            name = "VSS"
        else:
            code, role = label[1:].split("_")
            terminals = interface["classes"][interface["codes"][code]["class"]]["terminals"]
            bus = next(t["bus"] for t in terminals if t["role"].lower() == role)
            name = interface["naming"]["dut_pin"].format(bus=bus, address=int(code))
        pins_out.append({"name": name, "layer": [METAL3[0], 10], "x": x / 1000, "y": y / 1000})
    return {
        "schema": "klt.socket/1",
        "name": BANK,
        "outline": dict(zip(("x0", "y0", "x1", "y1"), outline_um, strict=True)),
        "pins": pins_out,
    }


def build_bank(layout, cells, built):
    top = layout.create_cell(BANK)
    left = [r for r in built if r["unit"] == "plates"]
    right = [r for r in built if r["unit"] == "per finger"]

    def stack(group, x_of):
        y, placed = 0, {}
        for row in group:
            cell = cells[row["code"]][0]
            bb = cell.bbox()
            placed[row["code"]] = db.Trans(x_of(bb), y - bb.bottom)
            y += bb.height() + round(CELL_GAP / layout.dbu)
        return placed

    left_cells = stack(left, lambda bb: -bb.left)
    width = max(cells[r["code"]][0].bbox().width() for r in left)
    right_cells = stack(
        right, lambda bb: width + round(COLUMN_GAP / layout.dbu) - bb.left
    )
    placed = {**left_cells, **right_cells}
    extent = db.Box()
    for code, trans in placed.items():
        extent += cells[code][0].bbox().transformed(trans)
    margin = round(MARGIN / layout.dbu)
    outline = extent.enlarged(margin, margin)
    top.shapes(layout.layer(*BORDER)).insert(outline)
    h, p = round(BUS / layout.dbu) // 2, round(PAD / layout.dbu) // 2
    landings, placements = {}, {}
    for code, trans in placed.items():
        top.insert(db.CellInstArray(cells[code][0].cell_index(), trans))
        for name, point in cells[code][1].exits.items():
            at = trans * point
            end = outline.left + p if code in left_cells else outline.right - p
            shapes = top.shapes(layout.layer(*METAL3))
            shapes.insert(db.Box(min(end, at.x), at.y - h, max(end, at.x), at.y + h))
            shapes.insert(db.Box(end - p, at.y - p, end + p, at.y + p))
            landings[name] = [end, at.y]
        placements[code] = [trans.disp.x, trans.disp.y]
    pins = {}
    for name, (x, y) in landings.items():
        code = int(name.split("_")[0][1:])
        row = next(r for r in built if r["code"] == code)
        on_substrate = name == pin(code, row["terminals"][-1]) and substrate(row)
        label = "sub" if on_substrate else name
        if label not in pins:
            top.shapes(layout.layer(METAL3[0], 10)).insert(
                db.Text(label, db.Trans(x, y))
            )
            pins[label] = [x, y]
    return top, outline, landings, placements, pins


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pdk", type=Path, required=True, help="pinned gf180mcuD directory"
    )
    parser.add_argument("--out", type=Path, default=HERE)
    parser.add_argument(
        "--fill-script",
        type=Path,
        help="offline copy of the pinned GF180 density-fill script",
    )
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    table = rows()
    built = [r for r in table if r["status"] == "built"]
    sys.path.insert(0, str(args.pdk.resolve() / "libs.tech/klayout/tech/pymacros"))
    from cells import fet as library
    from layout.selection import bus_interface

    CONF.on_layer_missmatch = "warn"
    with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
        if args.fill_script:
            code = args.fill_script.read_bytes()
        else:
            with urlopen(FILL_SOURCE, timeout=30) as response:
                code = response.read()
        if hashlib.sha256(code).hexdigest() != FILL_SHA256:
            raise ValueError(
                "The GF180 density-fill script differs from the pinned revision"
            )
        fill = Path(tmp) / "fill_partitions.py"
        fill.write_bytes(code)
        layout = db.Layout()
        layout.dbu = 0.001
        cells, summary = {}, {}
        for row in built:
            top, art, variant = build_cell(library, layout, row)
            cells[row["code"]] = (top, art)
            comp = region(layout, top, COMP)
            summary[row["code"]] = {
                "status": "built",
                "device": row["device"],
                "pcell": variant.name,
                "w_um": row["w"],
                "l_um": row["l"],
                "fingers": row["nf"],
                "parallel": row["devices"],
                "ld_um": round(row["ld_um"], 4),
                "pitch_um": row["pitch_um"],
                "bulk": row["bulk"],
                "diffusion_um": um(comp.bbox(), layout.dbu),
                "finger_span_um": round(
                    (max(b.right for b in art.gate[: row["nf"]]) - art.gate[0].left)
                    * layout.dbu,
                    3,
                ),
                "pins": {
                    k: [round(p.x * layout.dbu, 3), round(p.y * layout.dbu, 3)]
                    for k, p in art.exits.items()
                },
                "bbox_um": um(top.bbox(), layout.dbu),
            }
        for row in table:
            summary.setdefault(
                row["code"], {"status": row["status"], "reason": row["reason"]}
            )
        references(built, args.out)
        options = db.SaveLayoutOptions()
        options.gds2_write_timestamps = False
        layout.write(str(args.out / "moscap_cells.gds"), options)
        # The cells keep their code-named pins for standalone LVS. Inside the bank the
        # p-substrate merges every NMOS body tap, so the bank names that node once.
        for top, art in cells.values():
            top.shapes(layout.layer(METAL3[0], 10)).clear()
        _, outline, landings, placements, pins = build_bank(layout, cells, built)
        (args.out / f"{BANK}.socket.json").write_text(
            json.dumps(socket(um(outline, layout.dbu), pins, bus_interface.load()), indent=2)
            + "\n"
        )
        unfilled = Path(tmp) / "bank.gds"
        layout.write(str(unfilled), options)
        filled = Path(tmp) / "filled.gds"
        subprocess.run(
            [
                sys.executable,
                str(fill),
                "--input",
                str(unfilled),
                "--output",
                str(filled),
                "--top",
                BANK,
                "--report",
                str(args.out / "moscap_bank.fill.json"),
            ],
            check=True,
        )
        final = db.Layout()
        final.read(str(filled))
        final.cell("density_fill").name = f"{BANK}__density_fill"
        final.write(str(args.out / "moscap_bank.gds"), options)
        geometry = {
            "pdk_open_pdks_commit": PDK_COMMIT,
            "npfet_review_recorded": "An independent source review must confirm this before generation"
            not in MAP.read_text(),
            "cells": summary,
            "bank": {
                "outline_um": um(outline, layout.dbu),
                "area_um2": round(
                    outline.width() * outline.height() * layout.dbu**2, 1
                ),
                "placements_nm": placements,
                "landings_nm": landings,
                "pins_nm": pins,
                "substrate_landings": sorted(n for n in landings if n not in pins),
            },
        }
        (args.out / "geometry.json").write_text(json.dumps(geometry, indent=2) + "\n")
    print(
        f"Built {len(built)} cells and the bank for codes {CODES.start}-{CODES.stop - 1}."
    )


if __name__ == "__main__":
    main()
