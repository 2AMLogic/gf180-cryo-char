# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14", "klayout-tools==0.9.2"]
# ///
"""Route the analog selection switch banks to the nine north analog pads (issue #90, PR 3).

`selection_top` is the die-level cell of the selection path: the 29 switch
banks of `switch_banks.gds` placed under the north edge, the
13-track Metal3 trunk of `bus-interface.json` in the channel between the core
and the pad ring, shared Metal4 risers from the bank pins to those trunks,
one Metal2 landing per analog pad on the `asig_5p0` core-side fingers,
and the four MIM specimens (codes 452-455) placed as their LEF abstracts and
routed to bank 28's DUT pins. The script builds the stream twice and requires
identical bytes, extracts the routed metal with `klt extract`, runs the
connectivity probe on that extraction, measures the sense-bus clearance to the
decoder and oscillator regions from the drawn shapes, runs both DRC decks, and
writes or replays `routing.json`.

Everything after the build is checked in the sibling `route_verify.py`, which
`main()` loads once the stream is written, so `--build-only` never needs it.

    uv run --script layout/selection/route.py --pdk "$PDK_ROOT/gf180mcuD" --record
    uv run --script layout/selection/route.py --pdk "$PDK_ROOT/gf180mcuD"          # replay

Prose and the floorplan: README.md beside it.
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from layout.records import sha256_file as sha  # noqa: E402
from layout.selection import bus_interface, landing, pad_access, probe, trial_grid  # noqa: E402
from layout.selection import switch_banks as banks_module  # noqa: E402

KLT = Path(sys.executable).with_name("klt")
BANK_GDS = HERE / "switch_banks.gds"
BANK_RECORD = HERE / "switch-banks.json"
MIM_ABSTRACT = HERE / "mim-abstract.json"
GDS = HERE / "routing.gds"
RECORD = HERE / "routing.json"
TOP = "selection_top"
OPEN_PDKS = banks_module.OPEN_PDKS
NATIVE = banks_module.NATIVE
BUSES = banks_module.GLOBAL_BUSES

METAL2, VIA2, METAL3, VIA3, METAL4, VIA4, METAL5 = (36, 0), (38, 0), (42, 0), (40, 0), (46, 0), (41, 0), (81, 0)   # the deck's numbers: via3 is 40/0, via4 41/0
LABEL = 10
WIRE, TRUNK_W, VIA = 500, 1000, 260
TRUNK_PITCH = 5000
STACK = 500                                    # the Via2/Via3 stack of a riser, above the bank's top edge
PIN_H = 800                                    # a bank pin pad, from its abstract (banks/sw_bank_NN.lef)

# ---------------------------------------------------------------- die facts (nm)
# spec/die-plan.md: the usable core rectangle of the built template.
CORE = (442400, 442960, 3489920, 4676560)
# Package-port identity and contact fingers measured on the prechecked carrier.
PAD_ACCESS = json.loads(pad_access.RECORD.read_text())
PAD_SITES = PAD_ACCESS["north_edge_origins_nm"]
PAD_X0 = [PAD_SITES[f"analog_PAD[{i}]"][0] for i in range(len(PAD_SITES))]
PAD_W, PAD_H, PAD_Y0 = 75000, 350000, PAD_SITES["analog_PAD[0]"][1]
FINGERS = PAD_ACCESS["metal2_finger_spans_nm"]
BAR = (15000, 60000, -5500, 500)              # the landing across the fingers, relative to (pad x0, PAD_Y0)
TRUNK_Y0 = 4679000                             # track 0 centre; the bundle sits in the pad-to-core channel
TRUNK_X0, TRUNK_X1 = 488000, 3483000
TOP_CHANNEL = 18500                            # top row to the trunk, including bank 28's breakout
ROW_CHANNEL = 16000                            # channels within the long central bank column
FILL_SPACE = 2500                               # DM.n.3 is 2.0: drawn metal in a channel stays this far from a bank's fill
X_START, X_END = 490000, 3480000               # the rows; x < X_START is the west margin channel
BANK_GAP = 4000                                # room for the supply gap straps #91 adds
HALO = 2000                                    # DM.n.3: drawn metal to the dummy metal of a neighbour's fill
MIM_CHANNEL = 12000                            # eight 0.5 µm tracks at 1 µm pitch below the two full rows
SMALL_MIM_GAP = 26000                          # keeps both top-plate contacts between Metal5 supply stripes
MIM_SIZES = {"452": (286800, 130000), "453": (286800, 130000), "454": (1277000, 1036200), "455": (1280800, 1040000)}
MIM_X = {"452": 1787000, "453": 1787000, "454": X_START, "455": 2096000}
# West (bottom plate) and east (top plate) access lanes. The small pair's
# lanes flank the entire central bank column; 455's east lane clears a VSS stripe.
MIM_LANES = {"452": (1773000, 2088000), "453": (1770000, 2091000),
             "454": (486000, 1771000), "455": (2092000, 3392800)}
DECODER = (1600000, 1900000, 1844420, 2144420)  # cryo_char_ctrl at the controller-integration trial placement
OSCILLATOR = (1600000, 2200000, 1801320, 2603860)  # ro_bank at the placement design/bank/README.md records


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


# ---------------------------------------------------------------- MIM abstract


def parse_lef(path):
    """The MIM macros of a LEF: size and pin rectangles by layer."""
    macros, current, pin, layer = {}, None, None, None
    for line in Path(path).read_text().splitlines():
        words = line.strip().split()
        if not words:
            continue
        if words[0] == "MACRO":
            current = {"size": None, "pins": {}}
            macros[words[1]] = current
        elif current is None:
            continue
        elif words[0] == "SIZE":
            current["size"] = [int(round(float(v) * 1000)) for v in (words[1], words[3])]
        elif words[0] == "PIN":
            pin, current["pins"][words[1]] = words[1], []
        elif words[0] == "END" and len(words) > 1 and pin is not None and words[1] == pin:
            pin, layer = None, None
        elif words[0] == "LAYER":
            layer = words[1]
        elif words[0] == "RECT" and pin is not None and layer is not None:
            current["pins"][pin].append({"layer": layer, "rect": [int(round(float(v) * 1000)) for v in words[1:5]]})
    return macros


def mim_abstract(mim_lef):
    macros = parse_lef(mim_lef)
    wanted = {f"mim_{code}_kelvin" for code in MIM_SIZES}
    if set(macros) != wanted:
        raise ValueError(f"{mim_lef}: expected the four MIM macros, found {sorted(macros)}")
    out = {"schema_version": 1,
           "source": {"lef": "floor/mim.lef of the five-macro stream's input archive", "sha256": sha(mim_lef)},
           "macros": {}}
    for name, m in sorted(macros.items()):
        code = re.match(r"mim_(\d+)_kelvin", name)[1]
        if set(m["pins"]) != {"F1", "S1", "F2", "S2"} or any(len(r) != 1 for r in m["pins"].values()):
            raise ValueError(f"{name}: pins {sorted(m['pins'])}")
        if [m["size"][0], m["size"][1]] != list(MIM_SIZES[code]):
            raise ValueError(f"{name}: size {m['size']} differs from the recorded {list(MIM_SIZES[code])}")
        out["macros"][name] = {"code": int(code), "size_nm": m["size"],
                               "pins": {pin: {"layer": r[0]["layer"], "rect_nm": r[0]["rect"]} for pin, r in m["pins"].items()}}
    return out


# ---------------------------------------------------------------- floorplan


def banks():
    record = json.loads(BANK_RECORD.read_text())
    return {int(n): dict(outline=b["outline_nm"], pins=b["pins_nm"]) for n, b in record["banks"].items()}


# F1 riser x coordinate and bank numbers from north to south. The 2055 µm
# column runs between the large MIMs. All risers clear the vertical supply stripes.
BANK_COLUMNS = (
    (731000, (28, 29)), (1035000, (22, 0)), (1241000, (9, 15)),
    (1552000, (25, 18)), (1743000, (26, 30)),
    (2055000, (6, 1, 19, 7, 21, 3, 4, 16, 2)),
    (2366000, (20, 17)), (2677000, (8, 23)), (2988000, (5, 24)),
    (3112000, (62, 31)), (3341000, (27, 60)),
)


def plan(info):
    """Pack columns at the bank gap, lining up F1 across rows and the pin
    edges within each row. Other bus pins follow F1 on the common pin pitch."""
    columns = [members for _, members in BANK_COLUMNS]
    numbers = [n for column in columns for n in column]
    if sorted(numbers) != sorted(info):
        raise ValueError("the bank floorplan must place every generated bank exactly once")
    rows = []
    ceiling = TRUNK_Y0 - TRUNK_W // 2
    for r in range(max(map(len, columns))):
        members = sorted(column[r] for column in columns if len(column) > r)
        h = max(info[n]["outline"][3] for n in members)
        # Bank 28 breaks out to the north. Only the bus via stacks need the
        # gap between the two full rows, so the usual bank clearance suffices.
        channel = {0: TOP_CHANNEL, 1: BANK_GAP, 2: MIM_CHANNEL}.get(r, ROW_CHANNEL)
        top = ceiling - channel
        rows.append({"row": r, "banks": members, "y_nm": top - h, "height_nm": h,
                     "channel_above_nm": [top, ceiling]})
        ceiling = top - h

    placements = {}
    left = X_START
    for axis, column in BANK_COLUMNS:
        for r, n in enumerate(column):
            x = axis - next(dx for pin, dx, _ in info[n]["pins"] if pin == "F1")
            if x < left:
                raise ValueError(f"bank {n} lacks its west placement clearance")
            y = rows[r]["channel_above_nm"][0] - info[n]["outline"][3]
            placements[n] = {"number": n, "x": x, "y": y, "row": r}
        right = max(placements[n]["x"] + info[n]["outline"][2] for n in column)
        if right > X_END:
            raise ValueError(f"bank column {column} exceeds the east placement boundary")
        left = right + BANK_GAP

    # Align the large specimens' south edges. The extra 3.8 µm of height
    # on 455 fits below its top-plate track at the east end of the channel.
    south = rows[2]["channel_above_nm"][0] - MIM_SIZES["454"][1]
    mim_y = {"454": south, "455": south,
             "453": south, "452": south + MIM_SIZES["453"][1] + SMALL_MIM_GAP}
    return {"rows": rows, "banks": placements, "mim_y_nm": mim_y,
            "trunk_spans_nm": trunk_spans(placements, info)}


def trunk_spans(placements, info):
    """Stop each signal track half a track width beyond its outermost via centre."""
    connections = {b["name"]: [PAD_X0[b["analog_pad"]] + PAD_W // 2]
                   for b in bus_interface.load()["buses"]}
    for n, at in placements.items():
        for pin, x, _ in info[n]["pins"]:
            if pin in connections:
                connections[pin].append(at["x"] + x)
    spans = {bus: [min(xs) - TRUNK_W // 2, max(xs) + TRUNK_W // 2]
             for bus, xs in connections.items()}
    spans["GUARD"] = [TRUNK_X0, TRUNK_X1]  # shield all four pairs along the channel
    return spans


def riser_column(info, at):
    """The x extent of a bank's global bus pins at its placement, halo included."""
    xs = [at["x"] + px for name, px, _ in info[at["number"]]["pins"] if name in BUSES]
    return [min(xs) - WIRE // 2 - HALO, max(xs) + WIRE // 2 + HALO]


def placement_area(floor, abstract):
    """Measure the tight envelope of the bank outlines and full MIM LEF footprints."""
    boxes = [db.Box(at["x"], at["y"], at["x"] + at["w"], at["y"] + at["h"])
             for at in floor["banks"].values()]
    for m in abstract["macros"].values():
        code = str(m["code"])
        if tuple(m["size_nm"]) != MIM_SIZES[code]:
            raise ValueError(f"MIM {code} footprint differs from its LEF size")
        x, y = MIM_X[code], floor["mim_y_nm"][code]
        w, h = m["size_nm"]
        boxes.append(db.Box(x, y, x + w, y + h))
    placed = db.Region(boxes).merged()
    bounds = placed.bbox()
    if placed.area() != sum(box.area() for box in boxes):
        raise ValueError("placed device footprints overlap")
    envelope_area = bounds.width() * bounds.height()
    empty = envelope_area - placed.area()
    return {"bounds_nm": [bounds.left, bounds.bottom, bounds.right, bounds.top],
            "footprint_area_nm2": placed.area(), "empty_area_nm2": empty,
            "empty_percent": round(100 * empty / envelope_area, 6)}


# ---------------------------------------------------------------- geometry


class Pen:
    """Draws into one cell and remembers every box by the net it belongs to."""

    def __init__(self, layout, cell):
        self.layout, self.cell, self.nets = layout, cell, {}

    def _record(self, net, layer, box):
        if net is not None:
            self.nets.setdefault(net, {}).setdefault(layer, db.Region()).insert(box)

    def box(self, layer, x0, y0, x1, y1, net=None):
        box = db.Box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        self.cell.shapes(self.layout.layer(*layer)).insert(box)
        self._record(net, layer, box)

    def square(self, layer, x, y, size, net=None):
        self.box(layer, x - size // 2, y - size // 2, x + size // 2, y + size // 2, net)

    def label(self, name, x, y):
        self.cell.shapes(self.layout.layer(METAL2[0], LABEL)).insert(db.Text(name, db.Trans(x, y)))


def windowed_banks(layout, floor, info):
    """Reserve space in each placed bank's fill for the signal risers and supply rails."""
    band = db.Box()
    for n, at in floor["banks"].items():
        band += db.Box(*info[n]["outline"]).moved(at["x"], at["y"])
    supplies = trial_grid.continuous_stripes(band)
    grid_keepouts = {number: (supplies[layer, "VDD"] + supplies[layer, "VSS"]).sized(HALO)
                     for layer, number in trial_grid.LAYERS.items()}
    columns = {n: riser_column(info, at) for n, at in floor["banks"].items()}
    windows = {}
    for n, at in sorted(floor["banks"].items()):
        x, y = at["x"], at["y"]
        w, h = info[n]["outline"][2:]
        outline = db.Region(db.Box(x, y, x + w, y + h))
        windows_on_bank = db.Region()
        for m, below in floor["banks"].items():
            if below["row"] > at["row"]:
                c0, c1 = columns[m]
                if c1 > x and c0 < x + w:
                    windows_on_bank.insert(db.Box(max(c0, x), y - 1000, min(c1, x + w), y + h + 1000))
        windows_on_bank.merge()
        windows[n] = [[b.left, b.bottom, b.right, b.top] for b in (p.bbox() for p in windows_on_bank.each())]
        fill = layout.cell(f"sw_bank_{n:02d}__density_fill")
        for number, keepout in grid_keepouts.items():
            cut = keepout & outline
            if number == METAL4[0]:
                cut += windows_on_bank
            shapes = fill.shapes(layout.layer(number, 4))
            remaining = landing.sturdy(db.Region(shapes) - cut.moved(-x, -y), layout.dbu)
            shapes.clear()
            shapes.insert(remaining)
    return windows


def build(floor, info, abstract, pins_only=False):
    """The routed cell. With `pins_only` the banks are cells of their recorded
    pin pads and labels alone (`pins_nm` of switch-banks.json, the geometry the
    committed abstracts describe): the view the top-level extraction runs on,
    since the transistor extraction of the filled banks does not finish on this
    host and is already recorded per bank by switch_banks.py."""
    interface = bus_interface.load()
    pad_of = {b["name"]: b["analog_pad"] for b in interface["buses"]}
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell(TOP)
    pen = Pen(layout, top)
    windows = {}
    if pins_only:
        for n in sorted(floor["banks"]):
            cell = layout.create_cell(f"sw_bank_{n:02d}")
            q = Pen(layout, cell)
            for name, x, y in info[n]["pins"]:
                q.box(METAL2, x - WIRE // 2, y - PIN_H // 2, x + WIRE // 2, y + PIN_H // 2)
                q.label(name, x, y)
    else:
        layout.read(str(BANK_GDS))
        windows = windowed_banks(layout, floor, info)
    for n, at in sorted(floor["banks"].items()):
        top.insert(db.CellInstArray(layout.cell(f"sw_bank_{n:02d}").cell_index(), db.Trans(at["x"], at["y"])))
    for name, m in sorted(abstract["macros"].items()):
        cell = layout.create_cell(f"{name}_abstract")
        for p in m["pins"].values():
            cell.shapes(layout.layer(*{"Metal3": METAL3, "Metal5": METAL5}[p["layer"]])).insert(db.Box(*p["rect_nm"]))
        top.insert(db.CellInstArray(cell.cell_index(), db.Trans(MIM_X[f"{m['code']}"], floor["mim_y_nm"][f"{m['code']}"])))

    # The Metal2 pad stubs cross under the Metal3 tracks, taking a Via2 only on their bus.
    tracks = {}
    for k, bus in enumerate(interface["tracks"]["order"]):
        yc = TRUNK_Y0 + k * TRUNK_PITCH
        left, right = floor["trunk_spans_nm"][bus]
        pen.box(METAL3, left, yc - TRUNK_W // 2, right, yc + TRUNK_W // 2, net=bus)
        tracks.setdefault(bus, []).append(yc)
    for bus, pad in sorted(pad_of.items(), key=lambda kv: kv[1]):
        x0, (bx0, bx1, by0, by1) = PAD_X0[pad], BAR
        sx, bottom = PAD_X0[pad] + PAD_W // 2, min(tracks[bus]) - WIRE // 2
        pen.box(METAL2, x0 + bx0, PAD_Y0 + by0, x0 + bx1, PAD_Y0 + by1, net=bus)
        pen.box(METAL2, sx - WIRE // 2, bottom, sx + WIRE // 2, PAD_Y0 + by0 + 1000, net=bus)
        for yc in tracks[bus]:
            pen.square(VIA2, sx, yc, VIA, net=bus)
        pen.label(bus, sx, PAD_Y0 + by0 + 1000)
    # Risers: every bank's bus pin straight up on Metal4 to its trunk track, over the rows above.
    riser_starts = {}
    risers = 0
    for n, at in sorted(floor["banks"].items()):
        top_y = at["y"] + info[n]["outline"][3]
        for name, px, _ in info[n]["pins"]:
            if name in BUSES:
                x, ys = at["x"] + px, top_y + STACK
                pen.box(METAL2, x - WIRE // 2, top_y - PIN_H, x + WIRE // 2, ys + WIRE // 2, net=name)
                pen.square(VIA2, x, ys, VIA, net=name)
                pen.box(METAL3, x - WIRE // 2, ys - WIRE // 2, x + WIRE // 2, ys + WIRE // 2, net=name)
                pen.square(VIA3, x, ys, VIA, net=name)
                key = (name, x)
                riser_starts[key] = min(ys, riser_starts.get(key, ys))
                risers += 1
    for (name, x), start in sorted(riser_starts.items()):
        end = tracks[name][0]
        pen.box(METAL4, x - WIRE // 2, start - WIRE // 2, x + WIRE // 2, end + WIRE // 2, net=name)
        pen.square(VIA3, x, end, VIA, net=name)
    return layout, top, pen, tracks, risers, windows


def mim_routes(floor, info, abstract, pen):
    """Bank 28's eight MIM DUT pins to the four MIM abstracts, crossing-free by
    layer separation: Metal2 risers up into the channel above bank 28,
    Metal3 lines west, Metal2 verticals down the west margin, Metal3 horizontals
    east along the channel south of the two full rows, then the approach beside the
    specimen on Metal3 for the bottom plate or Metal4 for the top plate, with
    local Via4 contacts to the Metal5 top-plate pins. The Kelvin sense contact joins the force contact
    at the DUT-side node, which is what `sense_contact: shared` says. Every net
    gets a labelled Metal2 pad at its approach corner."""
    at = floor["banks"][28]
    top_y = at["y"] + info[28]["outline"][3]
    dut = {name: at["x"] + px for name, px, _ in info[28]["pins"] if name[-3:] in MIM_SIZES}
    breakout_top = floor["rows"][at["row"]]["channel_above_nm"][1]
    channel_floor = floor["rows"][2]["channel_above_nm"][0]
    riser_order = sorted(dut, key=dut.get)
    # The four bottom-plate approaches go south on Metal3 through the horizontals,
    # so the one that turns furthest west takes the southernmost horizontal.
    plate_order = ["F2_454", "F2_453", "F2_452", "F2_455", "F1_452", "F1_453", "F1_454", "F1_455"]
    line_y = {net: breakout_top - FILL_SPACE - 1500 * i for i, net in enumerate(riser_order)}
    vert_x = {net: X_START - 24000 + 2000 * i for i, net in enumerate(riser_order)}
    hor_y = {net: channel_floor + FILL_SPACE + 1000 * i for i, net in enumerate(plate_order)}
    routes = {}
    for net in riser_order:
        pair, code = net[1], net[-3:]                   # F1_452 is pair 1, the top plate; F2_452 pair 2, the bottom
        m = abstract["macros"][f"mim_{code}_kelvin"]
        mx, my = MIM_X[code], floor["mim_y_nm"][code]
        force, sense = m["pins"][f"F{pair}"], m["pins"][f"S{pair}"]
        west, east = MIM_LANES[code]
        x_t = west if pair == "2" else east
        xr, xv, yl, yh = dut[net], vert_x[net], line_y[net], hor_y[net]
        pen.box(METAL2, xr - WIRE // 2, top_y - PIN_H, xr + WIRE // 2, yl + WIRE // 2, net=net)
        pen.square(VIA2, xr, yl, VIA, net=net)
        pen.box(METAL3, xv - WIRE // 2, yl - WIRE // 2, xr + WIRE // 2, yl + WIRE // 2, net=net)
        pen.square(VIA2, xv, yl, VIA, net=net)
        pen.box(METAL2, xv - WIRE // 2, yh - WIRE // 2, xv + WIRE // 2, yl + WIRE // 2, net=net)
        pen.square(VIA2, xv, yh, VIA, net=net)
        pen.box(METAL3, xv - WIRE // 2, yh - WIRE // 2, x_t + 1000, yh + WIRE // 2, net=net)
        pen.box(METAL2, x_t - WIRE // 2, yh - WIRE // 2, x_t + WIRE // 2, yh + WIRE // 2, net=net)
        pen.square(VIA2, x_t, yh, VIA, net=net)
        pen.label(net, x_t, yh)
        top_plate = force["layer"] == "Metal5"
        approach = METAL4 if top_plate else METAL3
        if top_plate:
            pen.square(VIA3, x_t, yh, VIA, net=net)
        for pin in (force, sense):
            px0, py0, px1, py1 = pin["rect_nm"]
            pin_y = my + (py0 + py1) // 2
            if top_plate:
                pen.square(VIA4, x_t, pin_y, VIA, net=net)
            reach = mx + (px0 if top_plate else px1)
            layer = METAL5 if top_plate else METAL3
            outer = x_t + WIRE // 2 if top_plate else x_t - WIRE // 2
            pen.box(layer, min(reach, outer), my + py0, max(reach, outer), my + py1, net=net)
        lowest_pin = min(my + (p["rect_nm"][1] + p["rect_nm"][3]) // 2 for p in (force, sense))
        pen.box(approach, x_t - WIRE // 2, lowest_pin - WIRE // 2,
                x_t + WIRE // 2, yh + WIRE // 2, net=net)
        routes[net] = {"dut_x_nm": xr, "line_y_nm": yl, "margin_x_nm": xv, "horizontal_y_nm": yh,
                       "approach_x_nm": x_t, "approach_layer": "Metal4" if top_plate else "Metal3",
                       "pins": [f"F{pair}", f"S{pair}"],
                       "mim": f"mim_{code}_kelvin", "code": code}
    return routes


def metal_lengths(pen):
    """Drawn length per net and layer in micrometres: each drawn box by its long dimension."""
    out = {}
    for net, layers in sorted(pen.nets.items()):
        entry = {}
        for layer, region in sorted(layers.items()):
            if layer in (METAL2, METAL3, METAL4, METAL5):
                entry[f"{layer[0]}/{layer[1]}"] = round(sum(max(p.bbox().width(), p.bbox().height())
                                                           for p in region.each()) * 0.001, 2)
        out[net] = entry
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdk", type=Path, required=True, help="pinned gf180mcuD directory")
    parser.add_argument("--mim-lef", type=Path, help="floor/mim.lef of the stream's input archive (rewrites the abstract)")
    parser.add_argument("--record", action="store_true", help="rewrite the committed record instead of comparing")
    parser.add_argument("--build-only", action="store_true", help="write the deterministic stream after checking its pad landings")
    parser.add_argument("--skip-drc", action="store_true", help="development: skip both DRC decks")
    args = parser.parse_args()
    pdk_root = args.pdk.resolve()
    if OPEN_PDKS not in (pdk_root / "SOURCES").read_text():
        raise ValueError("the PDK is not the pinned open_pdks revision")
    interface = bus_interface.load()
    pad_of = {b["name"]: b["analog_pad"] for b in interface["buses"]}
    info = banks()
    abstract = mim_abstract(args.mim_lef) if args.mim_lef else json.loads(MIM_ABSTRACT.read_text())
    if args.mim_lef:
        MIM_ABSTRACT.write_text(json.dumps(abstract, indent=1) + "\n")
    floor = plan(info)
    for at in floor["banks"].values():
        at["w"], at["h"] = info[at["number"]]["outline"][2], info[at["number"]]["outline"][3]
    streams, built = [], None
    for i in range(2):
        layout, top, pen, tracks, risers, windows = build(floor, info, abstract)
        routes = mim_routes(floor, info, abstract, pen)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "routing.gds"
            layout.write(str(path), options())
            streams.append(path.read_bytes())
        built = (layout, top, pen, tracks, risers, windows, routes)
    if streams[0] != streams[1]:
        raise ValueError("two builds of the same routing differ")
    layout, top, pen, tracks, risers, windows, routes = built
    pad_access.check_landings(layout, top, interface, PAD_ACCESS)
    GDS.write_bytes(streams[0])
    if args.build_only:
        print(f"built {TOP}: {risers} risers, {len(routes)} MIM routes, {sum(len(w) for w in windows.values())} fill windows; "
              f"rows {[r['y_nm'] for r in floor['rows']]}")
        return 0
    from layout.selection import route_verify as verify
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        sibling, sibling_pen = verify.pinonly_sibling(floor, info, abstract, scratch / "selection_top_pins_only.gds")
        trial_grid.check(layout, top, HALO)
        report = verify.extract_top(sibling, pdk_root, scratch, parasitics=True)
        top_nets = verify.top_model(report, floor)["nets"]
        bank_models, devices = verify.extract_banks(GDS, info, scratch, pdk_root, sorted(floor["banks"]))
        model = {"nets": top_nets + [n for m in bank_models.values() for n in m["nets"]],
                 "switches": [s for m in bank_models.values() for s in m["switches"]]}
        violations = probe.run(model, interface)
        if violations:
            raise ValueError(f"the routed path fails the probe: {violations[:4]}")
        conn = verify.connectivity(report, floor, info, interface)
        reach = verify.mim_reach(layout, top, floor, info, abstract, routes)
        record = {
            "schema_version": 1,
            "sources": {"interface_sha256": sha(bus_interface.JSON), "banks_gds_sha256": sha(BANK_GDS),
                        "banks_record_sha256": sha(BANK_RECORD), "mim_abstract_sha256": sha(MIM_ABSTRACT),
                        "open_pdks_commit": OPEN_PDKS, "klt": banks_module.klt_version(), "klayout": db.__version__,
                        "pad_access_sha256": sha(pad_access.RECORD)},
            "floorplan": {
                "core_nm": list(CORE), "pad_cell_nm": [PAD_W, PAD_H], "pad_y0_nm": PAD_Y0,
                "placed_device_area": placement_area(floor, abstract),
                "pads": [{"bus": bus, "analog_pad": pad, "x0_nm": PAD_X0[pad], "landing_nm": [PAD_X0[pad] + BAR[0], PAD_Y0 + BAR[2], PAD_X0[pad] + BAR[1], PAD_Y0 + BAR[3]],
                          "stub_x_nm": PAD_X0[pad] + PAD_W // 2} for bus, pad in sorted(pad_of.items(), key=lambda kv: kv[1])],
                "fingers_x_nm": [list(f) for f in FINGERS],
                "trunk": {"x_nm": [TRUNK_X0, TRUNK_X1], "bus_x_nm": floor["trunk_spans_nm"],
                          "track0_y_nm": TRUNK_Y0, "pitch_nm": TRUNK_PITCH, "width_nm": TRUNK_W,
                          "layer": "Metal3", "order": interface["tracks"]["order"], "stub_layer": "Metal2", "riser_layer": "Metal4"},
                "rows": floor["rows"], "row_channel_nm": ROW_CHANNEL, "top_channel_nm": TOP_CHANNEL, "west_margin_nm": [CORE[0], X_START],
                "banks": {f"{n:02d}": dict(at, riser_column_nm=riser_column(info, at), fill_windows_nm=windows[n]) for n, at in sorted(floor["banks"].items())},
                "mim": {code: {"macro": f"mim_{code}_kelvin", "x_nm": MIM_X[code], "y_nm": floor["mim_y_nm"][code], "size_nm": list(MIM_SIZES[code])} for code in MIM_SIZES},
                "regions_nm": {"decoder": list(DECODER), "oscillator": list(OSCILLATOR)},
            },
            "routing": {"risers": risers, "mim": routes, "length_um": metal_lengths(pen)},
            "trial_power_grid": {"gds_sha256": sha(trial_grid.GRID),
                                 "trial_record_sha256": sha(trial_grid.TRIAL),
                                 "clearance_nm": trial_grid.CLEARANCE_NM, "dummy_clearance_nm": HALO},
            "pin_only_bus_capacitance": verify.bus_capacitance(report),
            "extraction": {"mode": "the pin-only sibling (each bank its recorded pin pads and labels) extracted as " +
                           f"{TOP}, plus every windowed bank of {GDS.name} extracted in place; a bank's global bus, vdd "
                           "and vss pins carry the bank number in the model, so the path joins through metal only",
                           "sibling_sha256": sha(sibling), "top": {"nets": report["net_count"], "pins": report["pin_count"]},
                           "banks": {f"{n:02d}": {"nets": len(m["nets"]), "switches": len(m["switches"]), "devices": devices[n]}
                                     for n, m in sorted(bank_models.items())},
                           "devices": sum(devices.values()), "switches": sum(len(m["switches"]) for m in bank_models.values()),
                           "tool_gaps": ["2AMLogic/klayout-tools#8419: the transistor extraction of the filled banks does not "
                                         "finish on this host, with or without --abstract-cells"]},
            "connectivity": conn, "mim_reach": reach, "probe": violations,
            "loading": {"method": "off-branch population of the extracted tree times the committed single-branch "
                                 "controls at their worst condition; a whole-tree simulation with mismatch Monte Carlo "
                                 "is the remaining step", **verify.population(model, interface)},
            "controls": verify.controls(sibling, floor, info, pdk_root, scratch, interface, bank_models),
            "clearance": verify.clearance(layout, top, floor, info, routes),
            "name_joined": {"nets": ["vdd", "vss", "men<m>", "men_b<m>"], "ben": "per bank (ben00..ben62), not shared",
                            "reason": "the supplies and the decoder controls are not routed here: the supply grid is #91's "
                                      "integration and the complements come from the decoder (#119, #124)"},
            "files": {"gds_sha256": sha(GDS)},
        }
        if not args.skip_drc:
            record["drc"] = {"native": verify.native_drc(GDS, TOP, pdk_root, scratch), "curated": verify.curated_drc(GDS, TOP)}
    if args.record:
        RECORD.write_text(json.dumps(record, indent=1) + "\n")
        print(f"recorded {RECORD.name}: {risers} risers, probe {violations or 'clean'}, {conn['buses']['F1']['pins_on_net']} F1 pins on one net")
        return 0
    if json.loads(RECORD.read_text()) != record:
        raise ValueError("The physical evidence differs from the committed record")
    print(f"Replayed {TOP}: probe clean on the extracted routed path")
    return 0


if __name__ == "__main__":
    sys.modules.setdefault("layout.selection.route", sys.modules[__name__])
    sys.exit(main())
