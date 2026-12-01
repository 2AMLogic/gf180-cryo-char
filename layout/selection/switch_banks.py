# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14", "klayout-tools==0.9.2"]
# ///
"""Generate and verify the analog selection switch banks (issue #90, PR 2).

One transmission-gate leaf, `sw_tg`, is the two-transistor reference of
`spec/switch-reference.spice` drawn from the pinned gf180mcuD PCells. Every
populated selection bank of `layout/selection/bus-interface.json` becomes a
placeable macro `sw_bank_NN`: the member switches that join each DUT pin to
its bank-local force and sense buses, and one isolation switch per bus the
bank uses. The reference netlist, LVS, both DRC decks, the extracted probe
models, the abstracts and the committed record all come from this script,
as does the density fill, which gets the shared pin landing window cut out
of it (`layout.selection.landing`, issue #113).

    uv run --script layout/selection/switch_banks.py --pdk "$PDK_ROOT/gf180mcuD" --record
    uv run --script layout/selection/switch_banks.py --pdk "$PDK_ROOT/gf180mcuD"          # replay

Prose and the floorplan: README.md beside it.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen

import klayout.db as db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from layout.selection import bus_interface, landing, probe  # noqa: E402

KLT = Path(sys.executable).with_name("klt")
GDS = HERE / "switch_banks.gds"
REFERENCE = HERE / "switch_banks.spice"
MODEL = HERE / "switch-banks.model.json"
RECORD = HERE / "switch-banks.json"
BANKS = HERE / "banks"
LEAF = "sw_tg"
FILL_SOURCE = "https://raw.githubusercontent.com/2AMLogic/gf180-efuse-otp/5ff12fe481ca9c52c653896f298aea3241184c51/layout/fill_partitions.py"
FILL_SHA256 = "945cf0d3ebac6e2342eb029c3e293320e28dea642fa928d18b65f8c1916c8c17"
LIBRARY = "gf180mcu_fd_sc_mcu7t5v0"
NATIVE = ["--engine", "klayout", "--pdk", "gf180mcuD", "--deck-var", "variant=D",
          "--deck-var", "decks=all", "--deck-var", "threads=1"]
GLOBAL_BUSES = ("F1", "S1", "F2", "S2", "F3", "S3", "F4", "S4")
OPEN_PDKS = "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"

METAL1, VIA1, METAL2, VIA2, METAL3 = (34, 0), (35, 0), (36, 0), (38, 0), (42, 0)
LABEL = 10
WIRE = 420

# Leaf `sw_tg`, nm. The NFET sits at the origin; the PFET is mirrored about the
# y axis at X0 so that the two drains face each other between the two rings.
X0 = 8000
LEAF_Y0, LEAF_Y1 = -1500, 4000
A_X = (-300, X0 + 300)                    # both source branches leave at the bottom edge
A_VIA = ((150, 800), (X0 - 150, 800))     # clear of each source pad's own contact
A_Y = -300                                # below the diffusion, above the ring band
B_X = 4000                                # the drain spine, between the two rings
B_VIA = ((1790, 800), (X0 - 1790, 800))
G_X = (1000, X0 - 1000)                   # NFET gate, PFET gate
G_VIA1_Y, G_END, G_PORT_Y = 2330, 2920, 2770
B_EXIT_Y = 3450                           # the DUT pin leaves the spine above the gate stubs
VSS_X, VDD_X = 1000, X0 - 1000

# Bank floorplan, nm. One column per populated member (the isolation switches
# take the column after the last one) and one slot per force/sense pair: the
# force switch below, the sense switch mirrored above it, the two DUT-side
# nodes joined at the interface for a shared-contact class. Every channel
# between slots carries the force track above its centre line and the sense
# track below it, so each bank-local bus is one straight Metal2 run across the
# bank. A fill band separates the core from the pin rows on the outline's edges.
LEAF_W = 11000
EXIT_CHANNEL = 4000
PITCH = LEAF_W + EXIT_CHANNEL
ISO_CHANNEL = 8000
BAND = 22000                          # fill band around a three- or four-slot bank
BAND_SPARSE = 15000                   # around a one- or two-slot bank, whose fill is plentiful
STRAP = 1000                          # control strap width
MARGIN_W = 4000
SLOT = 14000
GAP = 1000                             # the two DUT spines of a slot end 580 nm apart in it
LOWER_Y, UPPER_Y = 2500, 11500
TRACK_DY = 500
PAD_W, PAD_H, EXIT_PITCH, EXIT0 = 500, 800, 800, 1000
RAIL = 300
VSS_W, VDD_W = 500, 2500                  # supply buses inside the west margin


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def klt_version():
    return subprocess.check_output([KLT, "--version"], text=True).split()[1]


def run(args, *, request=None, codes=(0,)):
    proc = subprocess.run([KLT, *args, "--format", "json"], cwd=HERE, capture_output=True, text=True,
                          input=json.dumps(request) if request else None)
    if proc.returncode not in codes:
        raise RuntimeError(f"{args[:3]}: rc={proc.returncode}\n{proc.stdout[-2500:]}\n{proc.stderr[-2500:]}")
    return json.loads(proc.stdout)


def options():
    save = db.SaveLayoutOptions()
    save.gds2_write_timestamps = False
    return save


def pinned_fill(path):
    code = path.read_bytes() if path else urlopen(FILL_SOURCE, timeout=30).read()
    if hashlib.sha256(code).hexdigest() != FILL_SHA256:
        raise ValueError("The GF180 density-fill script differs from the pinned revision")
    return code


def switch_reference():
    """The two transistor cards of spec/switch-reference.spice, in SI units."""
    cards = {}
    scale = {"u": 1e-6, "p": 1e-12}
    for line in (ROOT / "spec/switch-reference.spice").read_text().splitlines():
        m = re.match(r"^X([np]) (\S+) (\S+) (\S+) (\S+) (nfet_03v3|pfet_03v3) (.*)$", line)
        if not m:
            continue
        kind, drain, gate, source, body, model, params = m.groups()
        values = {k: float(v[:-1]) * scale[v[-1]] if v[-1] in scale else float(v)
                  for k, v in (p.split("=") for p in params.split())}
        cards[kind] = dict(model=model, w_um=values["w"] * 1e6, l_um=values["l"] * 1e6, nf=int(values["nf"]),
                           ad_um2=values["ad"] * 1e12, as_um2=values["as"] * 1e12,
                           pd_um=values["pd"] * 1e6, ps_um=values["ps"] * 1e6,
                           off_state=dict(drain=drain, gate=gate, source=source, body=body))
    if set(cards) != {"n", "p"}:
        raise ValueError("spec/switch-reference.spice does not carry the two transistor cards")
    return cards


# ---------------------------------------------------------------- plan


def plan(interface):
    """The switches of every populated bank, read from the interface."""
    rows = bus_interface.map_rows()
    banks = {}
    for entry in interface["codes"].values():
        for address, pins in entry.get("pins", {}).items():
            address = int(address)
            bank, member = address >> 4, address & 15
            source = rows.get(address & 511)
            info = banks.setdefault(bank, {"members": {}, "buses": set(), "slots": 0})
            pairs = sorted({int(pin[1]) for pin in pins})
            info["members"][member] = dict(
                address=address, class_name=entry["class"],
                sense_contact=interface["classes"][entry["class"]]["sense_contact"],
                pairs=pairs, pins=pins, wiring=entry.get("wiring"),
                nist=f"{source[1]} / {source[2]}" if source else "calibration reference (no NIST DUT)",
                map_status=source[-1] if source else f"calibration, {entry['wiring']}")
            info["buses"].update(f"{s}{k}" for k in pairs for s in "FS")
            info["slots"] = max(info["slots"], len(pairs))
    return banks


def switches_of(info):
    """(column, slot, half, local bus, DUT-side net, controls, name) for every switch of a bank."""
    out = []
    for member, m in sorted(info["members"].items()):
        for pair in m["pairs"]:
            force = f"F{pair}_{m['address']:03d}"
            sense = [p for p in m["pins"] if p == f"S{pair}_{m['address']:03d}"]
            if force not in m["pins"] or (m["sense_contact"] == "separate") != bool(sense):
                raise ValueError(f"address {m['address']} does not carry the F{pair}/S{pair} pair of its class")
            controls = (f"men{member:02d}", f"men_b{member:02d}")
            out.append((member, pair - 1, 0, f"F{pair}", force, controls, f"m{member:02d}_f{pair}"))
            out.append((member, pair - 1, 1, f"S{pair}", sense[0] if sense else force, controls,
                        f"m{member:02d}_s{pair}"))
    for bus in sorted(info["buses"]):
        pair, side = int(bus[1]), bus[0]
        out.append((16, pair - 1, 0 if side == "F" else 1, bus, bus, ("ben", "ben_b"), f"iso_{bus}"))
    return out


def joined(m):
    """Force and sense meet on one DUT node: every shared-contact class, and the
    short calibration 511, whose DUT-side contacts the spec joins with a strap."""
    return m["sense_contact"] == "shared" or m.get("wiring") == "short"


def bank_pins(info):
    pins = []
    for _, m in sorted(info["members"].items()):
        pins += [p for p in m["pins"] if p not in pins and not (joined(m) and p[0] == "S")]
    pins += sorted(info["buses"])
    for member in sorted(info["members"]):
        pins += [f"men{member:02d}", f"men_b{member:02d}"]
    return pins + ["ben", "ben_b", "vdd", "vss"]


def bank_of(interface, number):
    """The interface narrowed to one bank, for a bank-scoped probe run: each
    code keeps only the addresses that live in that bank."""
    codes = {}
    for code, entry in interface["codes"].items():
        pins = {a: p for a, p in entry.get("pins", {}).items() if int(a) >> 4 == number}
        if pins:
            codes[code] = dict(entry, pins=pins)
    return dict(interface, codes=codes)


# ---------------------------------------------------------------- geometry


class Pen:
    def __init__(self, layout, cell):
        self.layout, self.cell = layout, cell

    def box(self, layer, x0, y0, x1, y1):
        self.cell.shapes(self.layout.layer(*layer)).insert(
            db.Box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))

    def square(self, layer, x, y, size):
        self.box(layer, x - size // 2, y - size // 2, x + size // 2, y + size // 2)

    def hline(self, layer, x0, x1, y, width=WIRE):
        self.box(layer, min(x0, x1) - width // 2, y - width // 2, max(x0, x1) + width // 2, y + width // 2)

    def vline(self, layer, y0, y1, x, width=WIRE):
        self.box(layer, x - width // 2, min(y0, y1) - width // 2, x + width // 2, max(y0, y1) + width // 2)

    def label(self, name, x, y):
        self.cell.shapes(self.layout.layer(METAL2[0], LABEL)).insert(db.Text(name, db.Trans(x, y)))


def devices(pdk_root, scratch):
    """The two PDK PCells at the reference geometry, on the 1 nm grid."""
    files = {}
    for flavor in ("nfet", "pfet"):
        leaf = scratch / f"{flavor}.gds"
        run(["gen", "mos_array", "--pdk", "gf180mcuD", "--pdk-root", str(pdk_root), "--cell-name", f"sw_{flavor}",
             "--params", json.dumps(dict(w_um=1.0, l_um=1.0, fingers=1, rows=1, cols=1, dummy=0, topology="array",
                                         flavor=flavor, voltage_flavor="", gate_contact=True, add_guard_ring=True)),
             "-o", str(leaf)])
        src = db.Layout()
        src.read(str(leaf))
        one = scratch / f"{flavor}-1nm.gds"
        save = options()
        save.dbu = 0.001
        src.write(str(one), save)
        files[flavor] = one
    return files


def leaf(layout, files):
    """`sw_tg`: the reference pair with A, B, gn, gp, vss and vdd brought to its edges."""
    for flavor, path in files.items():
        src = db.Layout()
        src.read(str(path))
        top = src.top_cell()
        top.flatten(-1, True)
        cell = layout.create_cell(f"{LEAF}__{flavor}")
        for index in src.layer_indexes():
            cell.shapes(layout.layer(src.get_info(index))).insert(top.shapes(index))
    tg = layout.create_cell(LEAF)
    tg.insert(db.CellInstArray(layout.cell(f"{LEAF}__nfet").cell_index(), db.Trans(0, 0)))
    tg.insert(db.CellInstArray(layout.cell(f"{LEAF}__pfet").cell_index(), db.Trans(db.Trans.M90, X0, 0)))
    p = Pen(layout, tg)
    for (sx, sy), jx in zip(A_VIA, A_X, strict=True):
        p.square(VIA1, sx, sy, 260)
        p.vline(METAL2, A_Y, sy + 120, sx)
        p.hline(METAL2, sx, jx, A_Y)
        p.vline(METAL2, LEAF_Y0, A_Y, jx)
    p.hline(METAL2, A_X[0], A_X[1], A_Y)
    for dx, dy in B_VIA:
        p.square(VIA1, dx, dy, 260)
    p.hline(METAL2, B_VIA[0][0], B_VIA[1][0], B_VIA[0][1])
    p.vline(METAL2, B_VIA[0][1], LEAF_Y1, B_X)
    for gx in G_X:
        p.box(METAL1, gx - 210, 2170, gx + 210, 2600)
        p.square(VIA1, gx, G_VIA1_Y, 260)
        p.box(METAL2, gx - WIRE // 2, 2170, gx + WIRE // 2, G_END)
    p.box(METAL1, VSS_X - RAIL // 2, LEAF_Y0, VSS_X + RAIL // 2, -800)
    p.box(METAL1, VDD_X - RAIL // 2, 3200, VDD_X + RAIL // 2, LEAF_Y1)
    return tg


def column_x(column, band):
    return band + MARGIN_W + 1500 + column * PITCH


def bank_frame(nslots, columns):
    """Only populated members get a column; the isolation switches take the next."""
    band = BAND if nslots >= 3 else BAND_SPARSE
    y = [band + j * SLOT for j in range(nslots + 1)]
    core_x1 = column_x(columns, band) + 9500 + ISO_CHANNEL
    return dict(band=band, width=core_x1 + band, height=y[nslots] + 1000 + band, core_x1=core_x1, y=y)


def leaf_transform(column, slot, half, frame):
    """Instance transform of one switch and the map from leaf to bank coordinates."""
    cx, base = column_x(column, frame["band"]), frame["y"][slot]
    if half == 0:
        return db.Trans(cx, base + LOWER_Y), (lambda x, y: (cx + x, base + LOWER_Y + y))
    return db.Trans(db.Trans.M0, cx, base + UPPER_Y), lambda x, y: (cx + x, base + UPPER_Y - y)


def interface_y(frame, slot):
    return frame["y"][slot] + LOWER_Y + 4000 + GAP // 2


def build_bank(layout, info, number, frame):
    """One `sw_bank_NN` cell from the plan; returns its pins with their pads and its switches."""
    cell = layout.create_cell(f"sw_bank_{number:02d}")
    p = Pen(layout, cell)
    band = frame["band"]
    place = {member: i for i, member in enumerate(sorted(info["members"]))}
    place[16] = len(place)
    info["columns"] = place
    positions = switches_of(info)
    pins, pads = [], []

    def pin_pad(net, box, x, y):
        """A Metal2 pin pad labelled at (x, y); the pin and its pad are recorded together."""
        p.box(METAL2, box.left, box.bottom, box.right, box.top)
        p.label(net, x, y)
        pins.append([net, x, y])
        pads.append(box)

    # Switches, their bus branches, body tabs and gate landings. The first
    # field of a switch is its member (16: the isolation column); `place` is
    # that member's column.
    for member, slot, half, _, _, _, _ in positions:
        trans, port = leaf_transform(place[member], slot, half, frame)
        cell.insert(db.CellInstArray(layout.cell(LEAF).cell_index(), trans))
        y_track = frame["y"][slot] + TRACK_DY if half == 0 else frame["y"][slot + 1] - TRACK_DY
        for ax in A_X:
            x, y_edge = port(ax, LEAF_Y0)
            p.vline(METAL2, y_edge, y_track, x)
        x, y_tab = port(VSS_X, LEAF_Y0)
        rail_y = frame["y"][slot] if half == 0 else frame["y"][slot + 1]
        p.box(METAL1, x - RAIL // 2, min(y_tab, rail_y), x + RAIL // 2, max(y_tab, rail_y))
        x, y_tab = port(VDD_X, LEAF_Y1)
        p.box(METAL1, x - RAIL // 2, min(y_tab, interface_y(frame, slot)), x + RAIL // 2,
              max(y_tab, interface_y(frame, slot)))
        for gx in G_X:
            x, y_port = port(gx, G_PORT_Y)
            p.square(VIA2, x, y_port, 260)
    # Bank-local buses: one straight Metal2 run each.
    for slot in range(info["slots"]):
        for half, side in ((0, "F"), (1, "S")):
            if f"{side}{slot + 1}" not in info["buses"]:
                continue
            xs = [column_x(place[c], band) for c, s, h, *_ in positions if s == slot and h == half]
            y_track = frame["y"][slot] + TRACK_DY if half == 0 else frame["y"][slot + 1] - TRACK_DY
            p.hline(METAL2, min(xs) + A_X[0], max(xs) + A_X[1], y_track)
            p.label(f"{side}{slot + 1}_B{number:02d}", min(xs) + A_X[0], y_track)
    # Supply rails: VSS in every channel, from the west bus to the east bus;
    # VDD at every interface, stopping short of the east VSS bus.
    east_bus = frame["core_x1"] + 600
    for y in frame["y"]:
        p.hline(METAL1, band + VSS_W, east_bus, y, RAIL)
    for slot in range(info["slots"]):
        p.hline(METAL1, band + VDD_W, frame["core_x1"] - 200, interface_y(frame, slot), RAIL)
    # Shared-contact classes: force and sense meet on one DUT node at the interface.
    for member, m in sorted(info["members"].items()):
        for pair in m["pairs"] if joined(m) else ():
            _, lower = leaf_transform(place[member], pair - 1, 0, frame)
            _, upper = leaf_transform(place[member], pair - 1, 1, frame)
            p.vline(METAL2, lower(B_X, LEAF_Y1)[1] - 100, upper(B_X, LEAF_Y1)[1] + 100,
                    column_x(place[member], band) + B_X)
    # DUT pins and the bank's global buses: a branch from the spine into the
    # column's exit channel, then Metal3 up through the band to the top edge.
    top_pin = frame["height"] - PAD_H // 2
    for member in sorted({c for c, *_ in positions}):
        items = sorted((leaf_transform(place[member], s, h, frame)[1](B_X, B_EXIT_Y)[1], dut)
                       for c, s, h, _, dut, _, _ in positions
                       if c == member and (h == 0 or member == 16 or not joined(info["members"][member])
                                           or info["members"][member].get("wiring") == "short"))
        for i, (y_branch, net) in enumerate(items):
            x_exit = column_x(place[member], band) + 9500 + EXIT0 + i * EXIT_PITCH
            p.hline(METAL2, column_x(place[member], band) + B_X, x_exit + WIRE // 2, y_branch)
            p.square(VIA2, x_exit, y_branch, 260)
            p.vline(METAL3, y_branch, top_pin, x_exit)
            p.square(VIA2, x_exit, top_pin, 260)
            pin_pad(net, db.Box(x_exit - PAD_W // 2, top_pin - PAD_H // 2, x_exit + PAD_W // 2,
                                top_pin + PAD_H // 2), x_exit, top_pin)
    # Controls: one Metal3 strap per gate net, down through the band to the bottom edge.
    for member in sorted({c for c, *_ in positions}):
        for gx, net in ((G_X[0], f"men{member:02d}" if member < 16 else "ben"),
                        (G_X[1], f"men_b{member:02d}" if member < 16 else "ben_b")):
            x = column_x(place[member], band) + gx
            p.box(METAL3, x - STRAP // 2, 0, x + STRAP // 2, frame["y"][-1])
            p.square(VIA2, x, PAD_H // 2, 260)
            pin_pad(net, db.Box(x - PAD_W // 2, 0, x + PAD_W // 2, PAD_H), x, PAD_H // 2)
    # Supplies. VSS: every channel rail on a Metal1 bus at each side edge;
    # VDD: every interface rail on a Metal2 bus in the west margin.
    for x in (band + VSS_W, east_bus):
        p.vline(METAL1, band - 1000, frame["y"][-1], x, RAIL)
    for x, y, pad in ((band + VSS_W, band - 1000, (0, 600)),
                      (east_bus, (band + frame["y"][-1]) // 2, (frame["width"] - 600, frame["width"]))):
        p.box(METAL1, min(x, pad[0]), y - RAIL // 2, max(x, pad[1]), y + RAIL // 2)
        p.box(METAL1, pad[0], y - 300, pad[1], y + 300)
        p.square(VIA1, pad[0] + 300, y, 260)
        pin_pad("vss", db.Box(pad[0], y - 300, pad[1], y + 300), pad[0] + 300, y)
    p.vline(METAL2, interface_y(frame, 0) - 210, interface_y(frame, info["slots"] - 1) + 210, band + VDD_W)
    for slot in range(info["slots"]):
        p.square(METAL1, band + VDD_W, interface_y(frame, slot), 600)
        p.square(VIA1, band + VDD_W, interface_y(frame, slot), 260)
    y_vdd = interface_y(frame, info["slots"] - 1)
    pin_pad("vdd", db.Box(0, y_vdd - 300, band + VDD_W + 210, y_vdd + 300), 300, y_vdd)
    box = cell.bbox()
    if (box.left, box.bottom, box.right, box.top) != (0, 0, frame["width"], frame["height"]):
        raise ValueError(f"{cell.name}: outline {(box.left, box.bottom, box.right, box.top)} differs from "
                         f"the frame {(0, 0, frame['width'], frame['height'])}")
    return cell, pins, pads, positions


def build(layout, files, banks, only=None):
    frames = {}
    leaf(layout, files)
    for number, info in sorted(banks.items()):
        if only and number not in only:
            continue
        frames[number] = bank_frame(info["slots"], len(info["members"]))
        _, info["pins"], info["pads"], _ = build_bank(layout, info, number, frames[number])
    return frames


def first_pads(pins, pads):
    """The first pad of each net: the pin the socket descriptor declares and the LEF abstract
    gives the integrator (`vss` is drawn at both side edges, the descriptor names the west one)."""
    first = {}
    for [net, _, _], box in zip(pins, pads, strict=True):
        first.setdefault(net, box)
    return first


def over_pins(layout, cell, boxes, keepout):
    """Dummy metal over `boxes` and under `keepout`, and the metal density of the bank, as the
    record states them."""
    dummy = landing.dummy_regions(layout, cell)
    hits, shares = landing.covered(boxes, dummy)
    return {"pins_with_dummy": hits,
            "pin_coverage_pct": {layer: [round(min(v), 2), round(max(v), 2)] for layer, v in shares.items()},
            "density_percent": landing.density(layout, cell),
            "dummy_um2": {layer: round(region.area() / 1e6, 3) for layer, region in dummy.items()},
            "window_under_dummy_um2": {layer: round((keepout & region).area() / 1e6, 3)
                                       for layer, region in dummy.items()}}


def fill_banks(layout, scratch, fill_script, banks, reports):
    """The pinned density fill per bank, as a `sw_bank_NN__density_fill` cell under each bank,
    with the pin landing window (`layout.selection.landing`, issue #113) cut out of it; returns
    the landing evidence of every bank."""
    landings = {}
    for number, info in sorted(banks.items()):
        cell = layout.cell(f"sw_bank_{number:02d}")
        unfilled, filled, report_path = (scratch / f"{name}{number:02d}.{ext}" for name, ext in
                                         (("unfilled", "gds"), ("filled", "gds"), ("fill", "json")))
        save = options()
        save.clear_cells()
        save.select_cell(cell.cell_index())
        layout.write(str(unfilled), save)
        proc = subprocess.run([sys.executable, str(fill_script), "--input", str(unfilled), "--output", str(filled),
                               "--top", cell.name, "--report", str(report_path)], capture_output=True, text=True)
        report = json.loads(report_path.read_text()) if report_path.exists() else {}
        reports[number] = {"all_pass": bool(report.get("all_pass")),
                           "layers": {r["name"]: round(r["total_pct"], 2) for r in report.get("layers", [])},
                           "fill_shapes": sum(r["fill_shapes"] for r in report.get("layers", []))}
        if proc.returncode != 0:
            raise ValueError(f"{cell.name}: density fill missed a bound: {proc.stdout.strip()[-600:]} "
                             f"{proc.stderr.strip()[-600:]}")
        back = db.Layout()
        back.read(str(filled))
        fill = layout.create_cell(f"{cell.name}__density_fill")
        source = back.cell("density_fill")
        for index in back.layer_indexes():
            fill.shapes(layout.layer(back.get_info(index))).insert(source.shapes(index))
        cell.insert(db.CellInstArray(fill.cell_index(), db.Trans(0, 0)))
        # The landing window: every declared pad grown by half the trunk width plus DM.n.3, cut
        # out of the dummy metal so a stub can land on it. The untrimmed fill is the control.
        boxes = list(first_pads(info["pins"], info["pads"]).values())
        bounds = {r["name"]: r["bound"] for r in report["layers"] if r["name"] in landing.METALS}
        keepout = landing.window(boxes, cell.bbox(), landing.tracks(), layout.dbu)
        before = over_pins(layout, cell, boxes, keepout)
        removed = landing.trim(layout, fill, keepout)
        after = over_pins(layout, cell, boxes, keepout)
        if after["pins_with_dummy"] or any(after["window_under_dummy_um2"].values()):
            raise ValueError(f"{cell.name}: the landing window is not clear at every pin: {after}")
        low = {metal: pct for metal, pct in after["density_percent"].items() if pct < bounds[metal]}
        if low:
            raise ValueError(f"{cell.name}: the trim took a metal under its density bound: {low}")
        landings[number] = {"clearance_nm": landing.clearance(landing.tracks()),
                            "layers": [list(layer) for layer in landing.DUMMY_METALS], "pins": len(boxes),
                            "window_um2": round(keepout.area() * 1e-6, 3), "density_bound_percent": bounds,
                            "removed_um2": {layer: round(area / 1e6, 3) for layer, area in removed.items()},
                            "untrimmed": before, "trimmed": after}
    return landings


def reference(banks, switch):
    def card(kind, gate, c):
        body = "vss" if kind == "n" else "vdd"
        return (f"X{kind} a {gate} b {body} {c['model']} w={c['w_um']:g}u l={c['l_um']:g}u nf={c['nf']} "
                f"ad={c['ad_um2']:g}p as={c['as_um2']:g}p pd={c['pd_um']:g}u ps={c['ps_um']:g}u")

    lines = ["* Analog selection switch banks (issue #90): the reference the layouts are compared with.",
             "* Every switch is the two-transistor reference of spec/switch-reference.spice. The decoder",
             "* supplies each control with its complement: ben/ben_b per bank, men<m>/men_b<m> per member.",
             "* The bodies are the reference's: the NMOS on 0 (vss), the PMOS on rail (vdd).",
             ".global vss vdd",
             f".subckt {LEAF} a b gn gp", card("n", "gn", switch["n"]), card("p", "gp", switch["p"]), f".ends {LEAF}"]
    for number, info in sorted(banks.items()):
        pins = bank_pins(info)
        lines.append(f".subckt sw_bank_{number:02d} {' '.join(pins)}")
        for _, _, _, bus, dut, controls, name in switches_of(info):
            gn, gp = controls
            dut = dut if dut in pins else f"F{bus[1]}_{dut[3:]}"
            lines.append(f"X{name} {bus}_B{number:02d} {dut} {gn} {gp} {LEAF}")
        lines.append(f".ends sw_bank_{number:02d}")
    return "\n".join(lines) + "\n"


SHARED = GLOBAL_BUSES + ("vdd", "vss")


def path_model(models, interface):
    """The complete selection path: the per-bank extractions joined on the pins
    the die shares -- the eight buses, the supplies and the member controls. A
    bank's own enable stays its own net, qualified by the bank number."""
    shared = set(SHARED) | {f"{c}{m:02d}" for m in range(16) for c in ("men", "men_b")}
    nets, switches = [], []
    for number, model in sorted(models.items()):
        rename = {"ben": f"ben{number:02d}", "ben_b": f"ben_b{number:02d}"}
        for net in model["nets"]:
            nets.append(sorted(label if label in shared else rename.get(label, label) for label in net))
        switches += [dict(s, control=rename.get(s["control"], s["control"])) for s in model["switches"]]
    return {"nets": nets, "switches": switches}


# ---------------------------------------------------------------- checks


def native_drc(gds, top, categories):
    report = run(["drc", str(gds), "--deck", "gf180mcu", "--top", top, *NATIVE,
                  "--expect-rule-categories-file", str(categories)])
    if report["status"] != "clean" or report["violation_count"] != 0:
        raise ValueError(f"{top}: native DRC {report['status']} {report['rule_counts']}")
    return {"status": "clean", "violations": 0, "checked_categories": len(report["coverage"]["rules_checked"]),
            "deck": report["provenance"]["deck"]["content_hash"]}


def curated_drc(gds, top):
    report = run(["drc", str(gds), "--deck", "gf180mcu", "--top", top], codes=(0, 3))
    if report["status"] != "clean":
        raise ValueError(f"{top}: curated DRC {report['rule_counts']}")
    return {"status": "clean", "rules": len(report["coverage"]["rules_checked"])}


def lvs(gds, top, pins, reference_path, codes=(0,)):
    request = {
        "layout": {"file": str(gds), "deck": "gf180mcu", "top": top, "deck_options": {"metal_top": "11K"},
                   "declared_pins": pins},
        "reference": {"netlist": str(reference_path), "top": top, "form": "subckt-call", "deck": "gf180mcu"},
        "options": {"flatten_layout": True, "flatten_reference": True, "combine_devices": False,
                    "anchor_top_level_pins": True, "compare_parameters": {"nfet": ["L", "W"], "pfet": ["L", "W"]}},
        "portable_paths": True,
    }
    return run(["lvs", "-"], request=request, codes=codes)


def matched(report, pins, devices):
    counts = report["counts"]
    expected = {"nets": counts["nets"]["reference"], "devices": devices, "pins": len(pins)}
    if report["status"] != "match" or any(set(counts[k].values()) != {v} for k, v in expected.items()):
        raise ValueError(f"LVS {report['status']} {counts}")
    # A layout pin carrying several labels (the 511 strap) is named by all of
    # them joined with '|'; each reference pin must be one of its labels.
    pairs = [(n["layout"].casefold().split("|"), n["reference"].casefold())
             for n in report["net_correspondence"] if n["pin"]]
    wanted = {p.casefold() for p in pins}
    if len(pairs) != len(pins) or any(r not in labels for labels, r in pairs) or {r for _, r in pairs} != wanted:
        raise ValueError(f"pin correspondence differs from the reference: {pairs[:4]}")
    return counts


def extract(gds, top, pins, out, pdk_root):
    return run(["extract", str(gds), "--deck", "gf180mcu", "--top", top, "--pdk", "gf180mcuD",
                "--pdk-root", str(pdk_root.parent), "--deck-option", "metal_top=11K", "--pins", ",".join(pins),
                "-o", str(out)])


def model_of(report, strict=True):
    """Flat probe model: one switch per NFET/PFET pair that shares both terminals.
    A faulted layout leaves unpaired transistors; each becomes a switch of its own,
    so the probe sees every connection the stream really has."""
    nets, label_of = [], {}
    for net in report["nets"]:
        labels = sorted(item["text"] for item in net["label_positions_um"])
        # A net with several labels (the 511 strap) is named by all of them joined.
        label_of[net["name"]] = labels[0] if labels else net["name"]
        if labels:
            nets.append(labels)
    name = label_of.__getitem__
    pairs = {}
    for d in report["devices"]:
        pairs.setdefault(tuple(sorted((name(d["nets"]["s"]), name(d["nets"]["d"])))), []).append(d)
    switches = []
    for (s, d), devs in sorted(pairs.items()):
        nfets = [x for x in devs if x["class"] == "nfet"]
        pfets = [x for x in devs if x["class"] == "pfet"]
        if strict and (len(nfets) != 1 or len(pfets) != 1):
            raise ValueError(f"terminals {s}/{d} carry {len(devs)} devices, expected one NFET and one PFET")
        switches += [{"a": s, "b": d, "control": name(x["nets"]["g"])} for x in nfets]
        switches += [{"a": s, "b": d, "control": name(x["nets"]["g"])} for x in pfets[len(nfets):]]
    return {"nets": sorted(nets), "switches": switches}


def geometry_of(report, switch):
    """Every extracted device must carry the reference card's dimensions."""
    for d in report["devices"]:
        c = switch["n" if d["class"] == "nfet" else "p"]
        got = (d["params"]["w_um"], d["params"]["l_um"], d["params"]["as_um2"], d["params"]["ad_um2"],
               d["params"]["ps_um"], d["params"]["pd_um"])
        if got != (c["w_um"], c["l_um"], c["as_um2"], c["ad_um2"], c["ps_um"], c["pd_um"]):
            raise ValueError(f"extracted {d['class']} {got} differs from the reference card {c}")
    bodies = {}
    for d in report["devices"]:
        bodies.setdefault((d["class"], d["nets"]["b"]), 0)
        bodies[d["class"], d["nets"]["b"]] += 1
    return {"devices": len(report["devices"]), "bodies": {f"{k}<{v}>": n for (k, v), n in sorted(bodies.items())}}


def write_socket(number, frame, pins):
    name = f"sw_bank_{number:02d}"
    unique = {}
    for net, x, y in pins:
        unique.setdefault(net, (x, y))
    socket = {"schema": "klt.socket/1", "name": name,
              "outline": {"x0": 0.0, "y0": 0.0, "x1": frame["width"] / 1000, "y1": frame["height"] / 1000},
              "pins": [{"name": net, "layer": [METAL2[0], LABEL], "x": x / 1000, "y": y / 1000}
                       for net, (x, y) in unique.items()]}
    path = BANKS / f"{name}.socket.json"
    path.write_text(json.dumps(socket, indent=2) + "\n")
    return path, len(unique)


def controls(gds, banks, frames, reference_path, pdk_root, scratch, interface, switch):
    """Two deliberate faults on the real layout of the lowest bank; probe and LVS must see both."""
    number = min(n for n, i in banks.items() if any(mm["sense_contact"] == "shared" for mm in i["members"].values()))
    name = f"sw_bank_{number:02d}"
    info, frame = banks[number], frames[number]
    member = min(m for m, mm in info["members"].items() if mm["sense_contact"] == "shared")
    cx = column_x(info["columns"][member], frame["band"])
    _, lower = leaf_transform(info["columns"][member], 0, 0, frame)
    y_f, y_s = frame["y"][0] + TRACK_DY, frame["y"][1] - TRACK_DY
    faults = {
        "force_sense_strap": [(METAL3, db.Box(cx + 5000 - 210, y_f, cx + 5000 + 210, y_s)),
                              (VIA2, db.Box(cx + 5000 - 130, y_f - 130, cx + 5000 + 130, y_f + 130)),
                              (VIA2, db.Box(cx + 5000 - 130, y_s - 130, cx + 5000 + 130, y_s + 130))],
        "bypass_wire": [(METAL2, db.Box(cx + B_VIA[1][0] - 210, lower(0, B_VIA[0][1] - 210)[1],
                                        cx + A_VIA[1][0] + 210, lower(0, B_VIA[0][1] + 210)[1]))],
    }
    narrowed = bank_of(interface, number)
    out = {}
    for fault, shapes in faults.items():
        copy = db.Layout()
        copy.read(str(gds))
        cell = copy.cell(name)
        for layer, box in shapes:
            cell.shapes(copy.layer(*layer)).insert(box)
        path = scratch / f"{fault}.gds"
        copy.write(str(path), options())
        report = extract(path, name, bank_pins(info), scratch / f"{fault}.spice", pdk_root)
        violations = probe.run(model_of(report, strict=False), narrowed)
        status = lvs(path, name, bank_pins(info), reference_path, codes=(0, 3))["status"]
        if not violations or status != "mismatch":
            raise ValueError(f"{fault} escaped: probe {violations[:2]} LVS {status}")
        out[fault] = {"probe": violations[:6], "probe_count": len(violations), "lvs": status}
    return out


# ---------------------------------------------------------------- main


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True, help="pinned gf180mcuD directory")
    parser.add_argument("--fill-script", type=Path, help="offline copy of the pinned GF180 density-fill script")
    parser.add_argument("--record", action="store_true", help="rewrite the committed record instead of comparing")
    parser.add_argument("--only", type=int, nargs="*", help="build and check these banks only (development)")
    parser.add_argument("--build-only", action="store_true", help="write the stream and the reference, check nothing")
    args = parser.parse_args()
    pdk_root = args.pdk.resolve()
    if OPEN_PDKS not in (pdk_root / "SOURCES").read_text():
        raise ValueError("the PDK is not the pinned open_pdks revision")
    interface = bus_interface.load()
    banks, switch, only = plan(interface), switch_reference(), set(args.only) if args.only else None
    banks = {n: info for n, info in banks.items() if not only or n in only}
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        fill_script = scratch / "fill_partitions.py"
        fill_script.write_bytes(pinned_fill(args.fill_script))
        # Two fresh builds must agree; the committed stream is that byte image.
        streams, reports, landings = [], {}, []
        for i in range(2):
            layout = db.Layout()
            layout.dbu = 0.001
            frames = build(layout, devices(pdk_root, scratch), banks, only)
            landings.append(fill_banks(layout, scratch, fill_script, banks, reports if i == 0 else {}))
            path = scratch / f"stream{i}.gds"
            layout.write(str(path), options())
            streams.append(path.read_bytes())
        if streams[0] != streams[1] or landings[0] != landings[1]:
            raise ValueError("two builds of the same banks differ")
        GDS.write_bytes(streams[0])
        REFERENCE.write_text(reference(banks, switch))
        if args.build_only:
            print(f"built {len(frames)} banks into {GDS.name}; checks skipped")
            return 0
        categories = scratch / "categories.txt"
        categories.write_text(subprocess.check_output([KLT, "drc", "--deck", "gf180mcu", *NATIVE, "--list-rule-categories"], text=True))
        BANKS.mkdir(exist_ok=True)
        record, models = {"banks": {}}, {}
        for number, info in sorted(banks.items()):
            name, frame = f"sw_bank_{number:02d}", frames[number]
            pins = bank_pins(info)
            devices_count = 2 * len(switches_of(info))
            report = extract(GDS, name, pins, scratch / f"{name}.spice", pdk_root)
            narrowed = bank_of(interface, number)
            models[number] = model_of(report)
            violations = probe.run(models[number], narrowed)
            if violations:
                raise ValueError(f"{name}: the extracted bank fails the probe: {violations[:4]}")
            socket_path, abstract_pins = write_socket(number, frame, info["pins"])
            socket = run(["socket-check", str(GDS), "--socket", str(socket_path), "--top", name])
            abstract = run(["lef-abstract", str(GDS), "--socket", str(socket_path), "--macro-name", name,
                            "--cell-library", LIBRARY, "--pdk", "gf180mcuD", "--pdk-root", str(pdk_root.parent),
                            "--top", name, "--symmetry", "X Y", "-o", str(BANKS / f"{name}.lef")])
            entry = {
                "outline_nm": [0, 0, frame["width"], frame["height"]],
                "slots": info["slots"], "buses": sorted(info["buses"]),
                "members": {str(m): {k: v for k, v in mm.items() if k != "pins"} | {"pins": list(mm["pins"])}
                            for m, mm in sorted(info["members"].items())},
                "columns": {str(m): c for m, c in info["columns"].items()},
                "switches": [dict(name=n, member=c, column=info["columns"][c], slot=s, half=h,
                                  local_bus=f"{bus}_B{number:02d}", dut=dut, controls=list(controls))
                             for c, s, h, bus, dut, controls, n in switches_of(info)],
                "pins_nm": info["pins"], "abstract_pins": abstract_pins,
                "fill": reports[number], "landing": landings[0][number], "geometry": geometry_of(report, switch),
                "probe": violations, "lvs": matched(lvs(GDS, name, pins, REFERENCE), pins, devices_count),
                "curated": curated_drc(GDS, name), "native": native_drc(GDS, name, categories),
                "socket_sha256": sha(socket_path), "lef_sha256": sha(BANKS / f"{name}.lef"),
            }
            if socket["status"] != "pass" or abstract["unroutable_pins"] or abstract["self_check"]["status"] != "pass":
                raise ValueError(f"{name}: socket {socket['status']}, abstract {abstract['self_check']}")
            # The landing window was cut around the generator's first pad per net: the abstract
            # must declare exactly those rectangles, or the integrator lands outside the window.
            if first_pads(info["pins"], info["pads"]) != landing.lef_pins(BANKS / f"{name}.lef"):
                raise ValueError(f"{name}: the LEF pin rectangles differ from the generator's first pad per net")
            record["banks"][f"{number:02d}"] = entry
            print(f"{name}: {len(entry['switches'])} switches, LVS match, DRC clean, probe {violations or 'clean'}")
        MODEL.write_text(json.dumps(path_model(models, interface), indent=1) + "\n")
        whole = interface
        if only:
            codes = {code: entry for number in banks for code, entry in bank_of(interface, number)["codes"].items()}
            whole = dict(interface, codes=codes)
        top_probe = probe.run(json.loads(MODEL.read_text()), whole)
        record.update(
            schema_version=1,
            sources={"interface_sha256": sha(bus_interface.JSON), "switch_reference_sha256": sha(ROOT / "spec/switch-reference.spice"),
                     "open_pdks_commit": OPEN_PDKS, "klt": klt_version(), "klayout": db.__version__,
                     "fill_sha256": FILL_SHA256},
            switch={"cell": LEAF, "nfet": switch["n"], "pfet": switch["p"], "leaf_extent_nm": [-1500, LEAF_Y0, X0 + 1500, LEAF_Y1],
                    "ports_nm": {"a": [[ax, LEAF_Y0] for ax in A_X], "b": [B_X, LEAF_Y1], "gn": [G_X[0], G_PORT_Y],
                                  "gp": [G_X[1], G_PORT_Y], "vss": [VSS_X, LEAF_Y0], "vdd": [VDD_X, LEAF_Y1]},
                    "floorplan_nm": dict(column_pitch=PITCH, exit_channel=EXIT_CHANNEL, band=BAND, band_sparse=BAND_SPARSE,
                                        slot=SLOT, interface_gap=GAP, lower_y=LOWER_Y, upper_y=UPPER_Y, margin_w=MARGIN_W,
                                        exit0=EXIT0, exit_pitch=EXIT_PITCH)},
            files={"gds_sha256": sha(GDS), "reference_sha256": sha(REFERENCE), "model_sha256": sha(MODEL)},
            path={"assembly": "per-bank extractions joined on the shared pins: F1..S4, vdd, vss and the member "
                              "controls; each bank's enable is its own net. The die-level routing is PR 3.",
                  "extracted_devices": sum(e["geometry"]["devices"] for e in record["banks"].values()),
                  "extracted_switches": len(json.loads(MODEL.read_text())["switches"]),
                  "probe": top_probe,
                  "controls": controls(GDS, banks, frames, REFERENCE, pdk_root, scratch, interface, switch)},
            totals={"banks": len(banks), "switches": sum(len(e["switches"]) for e in record["banks"].values()),
                    "area_um2": sum(e["outline_nm"][2] * e["outline_nm"][3] for e in record["banks"].values()) / 1e6},
        )
        if top_probe:
            raise ValueError(f"the complete path fails the probe: {top_probe[:4]}")
        if args.record:
            RECORD.write_text(json.dumps(record, indent=1) + "\n")
            print(f"recorded {RECORD.name}: {record['totals']}")
            return 0
        if json.loads(RECORD.read_text()) != record:
            raise ValueError("The physical evidence differs from the committed record")
        print(f"Replayed {len(banks)} switch banks: DRC clean, LVS matched, probe clean on the extracted path.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
