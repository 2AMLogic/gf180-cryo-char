# /// script
# requires-python = ">=3.11,<3.12"
# dependencies = ["klayout==0.30.14", "gdsfactory==7.27.2"]
# ///
"""Build the five GF180D array-transistor banks from the structure map's target column.

Every array row (selection codes 1-400) becomes one foundry FET PCell with a bulk tie,
or stays a reserved code when the map drops it. Each family is assembled into one
placeable macro: its devices sit in columns and every S, G, D and body terminal lands
on a labelled Metal2 pad. N-channel bodies share the substrate, so they tie to one VSS
rail; each P-channel device keeps its own well and body pad. Each macro also ships a
`klt.socket/1` descriptor naming those pads against the selection-bus contract.
"""

import argparse
from contextlib import chdir
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import tempfile

import klayout.db as db

HERE = Path(__file__).resolve().parent
MAP = HERE.parents[1] / "spec" / "structure-map.md"
CONTRACT = HERE.parents[1] / "layout" / "selection" / "bus-interface.json"
ARRAY = range(1, 401)
FAMILIES = {
    "nthin": ("nfet", "3.3V", "nfet_03v3"),
    "pthin": ("pfet", "3.3V", "pfet_03v3"),
    "nthick": ("nfet", "6V", "nfet_06v0"),
    "pthick": ("pfet", "6V", "pfet_06v0"),
    "nnative": ("nfet_06v0_nvt", None, "nfet_06v0_nvt"),
}
TARGET = re.compile(r"^(nfet_\w+|pfet_\w+), ([\d.]+) × ([\d.]+), nf=(\d+);")
COMP, POLY, METAL1, VIA1, METAL2, PIN = (22, 0), (30, 0), (34, 0), (35, 0), (36, 0), (36, 10)
DEVICE = dict(ld=0.52, nf=1, grw=0.38, bulk="Bulk Tie", con_bet_fin=False, sd_con_col=1,
              gate_con_pos="top", deepnwell=False, pcmpgr=False)
ORDER = {"n": ("D", "G", "S"), "p": ("B", "D", "G", "S")}
PAIR = {"D": 1, "G": 2, "S": 3, "B": 4}
VIA, M1, WIRE = 130, 200, 200
LEVEL, GAP, RAIL = 700, 1000, 150
PAD, PITCH, MARGIN, STRIP = 600, 2500, 2200, 1500


def read_map():
    rows = {}
    for line in MAP.read_text().splitlines():
        if not re.match(r"^\| \d+ \|", line):
            continue
        code, cell, ident, device, geometry, terminals, target = (
            s.strip() for s in line.strip("|").split("|")
        )
        code = int(code)
        if code not in ARRAY:
            continue
        if cell.split("!")[0] != "FETModules":
            raise ValueError(f"code {code} is not an array row")
        rows[code] = dict(code=code, ident=ident, module=ident.split("/")[0], device=device,
                          geometry=geometry, terminals=terminals, target=target)
    if set(rows) != set(ARRAY):
        raise ValueError("The map does not carry selection codes 1-400")
    return rows


def classify(row):
    """Return the row's status and either its buildable geometry or the map's reason."""
    match = TARGET.match(row["target"])
    if match:
        model, width, length, fingers = match.groups()
        family = row["module"]
        if family not in FAMILIES or FAMILIES[family][2] != model or fingers != "1":
            raise ValueError(f"code {row['code']}: target and module disagree: {row['target']}")
        pins = dict(re.findall(r"(\d+)=([BGSD])", row["terminals"]))
        if sorted(pins.values()) != sorted("BGSD"):
            raise ValueError(f"code {row['code']}: unexpected terminal list {row['terminals']}")
        return "built", dict(family=family, model=model, w=float(width), l=float(length),
                             source_pins=pins)
    if row["target"].startswith("Dropped"):
        return "dropped", row["target"].split(" — ", 1)[1].rstrip(".")
    raise ValueError(f"code {row['code']}: unrecognized target {row['target']}")


def options():
    opts = db.SaveLayoutOptions()
    opts.gds2_write_timestamps = False
    return opts


def build_cells(rows, pdk, scratch):
    """Instantiate the pinned foundry PCell for every buildable code into its own cell."""
    sys.path.insert(0, str(pdk / "libs.tech/klayout/tech/pymacros"))
    from cells.fet import nfet, nfet_06v0_nvt, pfet
    from gdsfactory.config import CONF

    CONF.on_layer_missmatch = "warn"
    classes = {"nfet": nfet, "pfet": pfet, "nfet_06v0_nvt": nfet_06v0_nvt}
    cells = {}
    with chdir(scratch):
        for code, row in rows.items():
            status, info = classify(row)
            if status != "built":
                continue
            pcell_name, volt, _ = FAMILIES[info["family"]]
            layout = db.Layout()
            layout.dbu = 0.001
            device = classes[pcell_name]()
            pcell = layout.register_pcell(pcell_name, device)
            wanted = dict(DEVICE, w_gate=info["w"], l_gate=info["l"],
                          **({"volt": volt} if volt else {}))
            declaration = device.get_parameters()
            names = [p.name for p in declaration]
            values = [wanted.get(p.name, p.default) for p in declaration]
            coerced = device.coerce_parameters(layout, values)
            changed = {k: v for k, v in wanted.items() if k in names}
            if any(coerced[names.index(k)] != v for k, v in changed.items()):
                raise ValueError(f"code {code}: the foundry PCell changes the mapped geometry")
            source = layout.cell(layout.add_pcell_variant(pcell, coerced))
            clean = db.Layout()
            clean.dbu = 0.001
            name = f"{info['family']}_c{code:03d}"
            cell = clean.create_cell(name)
            for index in layout.layer_indexes():
                target = clean.layer(layout.get_info(index))
                for shape in source.shapes(index).each():
                    cell.shapes(target).insert(shape)
            info.update(code=code, cell=name)
            measure(cell, clean, info)
            cells[name] = (clean, cell, info)
    return cells


def measure(cell, layout, info):
    """Record the drawn gate and the four Metal1 terminals of one device cell."""
    comp = db.Region(cell.begin_shapes_rec(layout.layer(*COMP))).merged()
    poly = db.Region(cell.begin_shapes_rec(layout.layer(*POLY))).merged()
    gate = (comp & poly).merged()
    box = gate.bbox()
    if gate.count() != 1 or (box.width(), box.height()) != (
        round(info["l"] / layout.dbu), round(info["w"] / layout.dbu)
    ):
        raise ValueError(f"{cell.name}: drawn gate {box} differs from the map target")
    boxes = []
    for shape in cell.shapes(layout.layer(*METAL1)).each():
        if not shape.is_box():
            raise ValueError(f"{cell.name}: expected rectangular terminals")
        boxes.append(shape.box)
    diffusion = sorted((b for b in boxes if db.Region(b).interacting(comp)), key=lambda b: b.left)
    gate_pads = [b for b in boxes if not db.Region(b).interacting(comp)]
    if len(diffusion) != 3 or len(gate_pads) != 1:
        raise ValueError(f"{cell.name}: unexpected terminal layout")
    info["terms"] = dict(zip(("S", "D", "B"), diffusion), G=gate_pads[0])
    info["bbox"] = cell.bbox()


def shifted(box, dx, dy):
    return db.Box(box.left + dx, box.bottom + dy, box.right + dx, box.top + dy)


class Bank:
    def __init__(self, family, members):
        self.family = family
        self.name = "array_" + family
        self.shared = family.startswith("n")
        self.order = ORDER["p" if family.startswith("p") else "n"]
        self.layout = db.Layout()
        self.layout.dbu = 0.001
        self.top = self.layout.create_cell(self.name)
        self.pins = {}
        self.members = {}
        for name, (source, cell, info) in members.items():
            copy = self.layout.create_cell(name)
            for index in source.layer_indexes():
                target = self.layout.layer(source.get_info(index))
                for shape in cell.shapes(index).each():
                    copy.shapes(target).insert(shape)
            self.members[name] = (copy, info)

    def rect(self, layer, box):
        self.top.shapes(self.layout.layer(*layer)).insert(box)

    def access(self, name, t):
        """The via1 centre on a terminal, chosen so the four Metal2 rises clear each other."""
        if name == "S":
            return t["S"].left - 130, t["S"].center().y
        if name == "D":
            return t["B"].left - 440, t["D"].center().y
        if name == "B":
            return t["B"].right - 130, t["B"].center().y
        gate = t["G"]
        x = gate.left + 100 if gate.width() <= 420 else gate.center().x
        return x, gate.top - 160

    def route(self, points):
        for a, b in zip(points, points[1:]):
            if a.x == b.x:
                self.rect(METAL2, db.Box(a.x - WIRE, min(a.y, b.y), a.x + WIRE, max(a.y, b.y)))
            elif a.y == b.y:
                self.rect(METAL2, db.Box(min(a.x, b.x), a.y - WIRE, max(a.x, b.x), a.y + WIRE))
            else:
                raise ValueError("Metal2 route must be Manhattan")

    def pad(self, label, x, y):
        box = db.Box(x - PAD, y - PAD, x + PAD, y + PAD)
        self.rect(METAL2, box)
        self.top.shapes(self.layout.layer(*PIN)).insert(db.Text(label, db.Trans(x, y)))
        if label in self.pins:
            raise ValueError(f"duplicate pin {label}")
        self.pins[label] = box

    def assemble(self):
        members = list(self.members.values())
        levels = len(self.order)
        row_height = lambda info: info["terms"]["G"].top - info["bbox"].bottom + 500 + LEVEL * (levels - 1) + 300 + GAP
        widest = max(i["bbox"].width() for _, i in members)
        x0 = widest + MARGIN
        block = x0 + PITCH * (levels - 1) + PAD + 1200
        total = sum(row_height(i) for _, i in members)
        count = max(1, min(len(members), round(math.sqrt(total / block))))
        per = -(-len(members) // count)
        cursors, rails = [0] * count, []
        for index, (cell, info) in enumerate(members):
            b, row = divmod(index, per)
            ox, oy = b * block, cursors[b]
            dx, dy = ox - info["bbox"].left, oy - info["bbox"].bottom
            cursors[b] = oy + row_height(info)
            self.top.insert(db.CellInstArray(cell.cell_index(), db.Trans(dx, dy)))
            t = {k: shifted(v, dx, dy) for k, v in info["terms"].items()}
            self.connect(info, t, ox + x0)
            if self.shared and row == 0:
                rails.append(ox + x0 - STRIP)
        if self.shared:
            self.tie(rails, max(cursors))
        box = self.top.bbox()
        self.top.transform(db.Trans(-box.left, -box.bottom))
        self.pins = {k: shifted(v, -box.left, -box.bottom) for k, v in self.pins.items()}
        self.outline = db.Box(0, 0, self.top.bbox().width(), self.top.bbox().height())

    def connect(self, info, t, xp):
        levels = {n: t["G"].top + 500 + LEVEL * k for k, n in enumerate(self.order)}
        pad_y = t["S"].center().y
        if self.shared:
            b = t["B"]
            cy = b.center().y
            self.rect(METAL1, db.Box(b.right - 50, cy - 200, xp - STRIP + RAIL, cy + 200))
        for k, name in enumerate(self.order):
            x, y = self.access(name, t)
            self.rect(METAL1, db.Box(x - M1, y - M1, x + M1, y + M1))
            self.rect(VIA1, db.Box(x - VIA, y - VIA, x + VIA, y + VIA))
            pad_x = xp + PITCH * k
            self.route([db.Point(x, y - WIRE), db.Point(x, levels[name]),
                        db.Point(pad_x, levels[name]), db.Point(pad_x, pad_y)])
            self.pad(f"c{info['code']:03d}_{name}", pad_x, pad_y)

    def tie(self, rails, top):
        y = top + 1000
        for x in rails:
            self.rect(METAL1, db.Box(x - RAIL, 0, x + RAIL, y + RAIL))
        self.rect(METAL1, db.Box(min(rails) - RAIL, y - RAIL, max(rails) + RAIL, y + RAIL))
        x = rails[0]
        self.rect(METAL1, db.Box(x - M1, y - M1, x + M1, y + M1))
        self.rect(VIA1, db.Box(x - VIA, y - VIA, x + VIA, y + VIA))
        self.pad("VSS", x, y)

    def reference(self, dest):
        lines = [f"* {self.name}: {len(self.members)} array transistors from spec/structure-map.md"]
        nets = lambda code: [f"c{code:03d}_{n}" for n in ("D", "G", "S", "B") if n != "B" or not self.shared]
        body = ["VSS"] if self.shared else []
        pins = [n for _, info in self.members.values() for n in nets(info["code"])]
        lines.append(f".SUBCKT {self.name} {' '.join(pins + body)}")
        for _, info in self.members.values():
            lines.append(f"Xc{info['code']:03d} {' '.join(nets(info['code']) + body)} "
                         f"{info['model']} L={info['l']:g}U W={info['w']:g}U")
        lines.append(f".ENDS {self.name}")
        (dest / f"{self.name}.spice").write_text("\n".join(lines) + "\n")


def build_bank(family, cells, dest):
    members = {n: v for n, v in cells.items() if v[2]["family"] == family}
    bank = Bank(family, members)
    bank.assemble()
    bank.layout.write(str(dest / f"{bank.name}.gds"), options())
    bank.reference(dest)
    socket(bank.name, (bank.outline.width(), bank.outline.height()),
           {k: (b.left, b.bottom, b.right, b.top) for k, b in bank.pins.items()}, dest)
    return bank


def socket(name, outline, pins, dest):
    """The macro's `klt.socket/1` descriptor: the pads of `interface.json`, in the same order and
    at the same box centres, named after #90's contract. Only the names move: the stream keeps its
    `c<code>_<role>` labels, so `klt socket-check`, which matches a pin against a label verbatim,
    does not pass this descriptor against the shipped GDS."""
    contract = json.loads(CONTRACT.read_text())
    buses = {t["role"]: t["bus"] for t in contract["classes"]["fet"]["terminals"]}
    declared = []
    for label, (left, bottom, right, top) in sorted(pins.items()):
        pin = label
        if label != "VSS":
            match = re.fullmatch(r"c(\d{3})_([DGSB])", label)
            if not match:
                raise ValueError(f"unexpected pad label {label}")
            address = int(match[1])
            pin = contract["naming"]["dut_pin"].format(bus=buses[match[2]], address=address)
            if pin not in contract["codes"].get(str(address), {}).get("pins", {}).get(str(address), []):
                raise ValueError(f"{label}: the bus contract lists no pin {pin}")
        declared.append({"name": pin, "layer": list(PIN), "x": (left + right) / 2000, "y": (bottom + top) / 2000})
    (dest / f"{name}.socket.json").write_text(json.dumps({
        "schema": "klt.socket/1", "name": name,
        "outline": dict(zip(("x0", "y0", "x1", "y1"), (v / 1000 for v in (0, 0, *outline)), strict=True)),
        "pins": declared,
    }, indent=2) + "\n")


def interface(banks, dest):
    """Describe each macro's outline, pin boxes and cell geometry for the die integrator."""
    out = {"pin_layer": list(METAL2), "label_layer": list(PIN), "pad_nm": 2 * PAD,
           "pad_pitch_nm": PITCH, "pair": PAIR, "banks": {}}
    for bank in banks:
        gds = dest / f"{bank.name}.gds"
        out["banks"][bank.family] = {
            "gds": gds.name, "gds_sha256": hashlib.sha256(gds.read_bytes()).hexdigest(),
            "reference": f"{bank.name}.spice", "top": bank.name,
            "outline_nm": [bank.outline.width(), bank.outline.height()],
            "area_um2": bank.outline.width() * bank.outline.height() / 1e6,
            "body": "VSS" if bank.shared else "per-code well tie",
            "pins": {k: [b.left, b.bottom, b.right, b.top] for k, b in sorted(bank.pins.items())},
            "cells": {i["cell"]: {"code": i["code"], "model": i["model"], "w_um": i["w"],
                                  "l_um": i["l"]} for _, i in bank.members.values()},
        }
    (dest / "interface.json").write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True, help="pinned gf180mcuD directory")
    parser.add_argument("--out", type=Path, default=HERE)
    parser.add_argument("--family", choices=FAMILIES, help="build one family only")
    parser.add_argument("--check", action="store_true",
                        help="rebuild into a scratch directory and compare byte for byte")
    args = parser.parse_args()
    pdk = args.pdk.resolve()
    families = [args.family] if args.family else list(FAMILIES)
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        out = scratch / "out" if args.check else args.out
        out.mkdir(parents=True, exist_ok=True)
        cells = build_cells(read_map(), pdk, scratch)
        banks = [build_bank(f, cells, out) for f in families]
        if not args.family:
            interface(banks, out)
        if args.check:
            for path in sorted(out.iterdir()):
                if path.read_bytes() != (HERE / path.name).read_bytes():
                    raise SystemExit(f"{path.name} differs from a fresh rebuild")
            print(f"Rebuilt {len(banks)} banks byte for byte: " + ", ".join(b.name for b in banks))
        else:
            for b in banks:
                print(f"{b.name}: {len(b.members)} devices, {len(b.pins)} pins, "
                      f"outline {b.outline.width() / 1000:.2f} x {b.outline.height() / 1000:.2f} um")


if __name__ == "__main__":
    main()
