# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14", "klayout-tools==0.9.2"]
# ///
"""Route the analog selection switch banks to the nine north analog pads (issue #90, PR 3).

`selection_top` is the die-level cell of the selection path: the 29 switch
banks of `switch_banks.gds` placed in three rows under the north edge, the
13-track Metal3 trunk of `bus-interface.json` in the channel between the core
and the pad ring, one Metal2 riser from every bank's bus pin to its trunk
track, one Metal2 landing per analog pad on the `asig_5p0` core-side fingers,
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
from layout.selection import bus_interface, probe  # noqa: E402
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
# The nine analog pads of the configured frame (flow/shuttle-stream/frame.artifacts.json):
# asig_5p0 cells, 75 x 350 um with the south edge at y = 4746 um, 180 um apart, analog[8] after dvss[4].
PAD_W, PAD_H, PAD_Y0 = 75000, 350000, 4746000
PAD_X0 = [488500 + 180000 * k for k in range(8)] + [2108500]
# gf180mcu_fd_io__asig_5p0.lef: the eight 2.54 um Metal2 fingers of ASIG5V that reach the core-side edge.
FINGERS = [(15340, 17880), (21020, 23560), (26700, 29240), (32380, 34920),
           (40080, 42620), (45760, 48300), (51440, 53980), (57120, 59660)]
BAR = (15000, 60000, -5500, 500)              # the landing across the fingers, relative to (pad x0, PAD_Y0)
TRUNK_Y0 = 4679000                             # track 0 centre; the bundle sits in the pad-to-core channel
TRUNK_X0, TRUNK_X1 = 488000, 3483000
TOP_CHANNEL = 18500                            # top row to the trunk
ROW_CHANNEL = 16000                            # between rows: the DUT-pin breakouts of the row below
FILL_SPACE = 2500                               # DM.n.3 is 2.0: drawn metal in a channel stays this far from a bank's fill
X_START, X_END = 490000, 3480000               # the rows; x < X_START is the west margin channel
BANK_GAP = 4000                                # room for the supply gap straps #91 adds
HALO = 2000                                    # DM.n.3: drawn metal to the dummy metal of a neighbour's fill
MIM_CHANNEL = 40000                            # south of the bottom row
MIM_BOTTOM_ROW_Y = 3100000                     # the trial floorplan's lowest north-edge specimen (y = 3100 um)
MIM_MARGIN = 8000                              # the approach channel beside a specimen
MIM_SIZES = {"452": (286800, 130000), "453": (286800, 130000), "454": (1277000, 1036200), "455": (1280800, 1040000)}
MIM_X = {"452": 860000, "453": 2475000, "454": 625000, "455": 2090000}  # flow/shuttle-stream floor/full.def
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


def pack_row(names, widths, forced=None):
    """First-fit-decreasing of a row's banks from the west end, `BANK_GAP` apart.
    `forced` is a bank that takes the row's west end."""
    segments = [(X_START, X_END)]
    placed = {}

    def take(x, w):
        for i, (s0, s1) in enumerate(segments):
            if s0 <= x and x + w <= s1:
                segments[i] = (x + w + BANK_GAP, s1)
                return True
        return False

    if forced is not None:
        placed[forced] = X_START
        take(X_START, widths[forced])
    for n in names:
        if n == forced:
            continue
        for s0, _ in segments:
            if take(s0, widths[n]):
                placed[n] = s0
                break
        else:
            return None
    return placed


def plan(info):
    """Three tightly packed rows under the north edge, largest banks first.
    The bottom row carries bank 28 at its west end so the MIM routes leave
    through the west margin. The risers run on Metal4 over the rows above, so
    no row waits for another's riser. The first split that fits wins."""
    numbers = sorted(info)
    widths = {n: info[n]["outline"][2] for n in numbers}
    order = [28] + sorted((n for n in numbers if n != 28), key=lambda n: (-widths[n], n))
    for n_bottom in range(9, 13):
        for n_middle in range(9, 13):
            bottom, middle = order[:n_bottom], order[n_bottom:n_bottom + n_middle]
            rows = [order[n_bottom + n_middle:], middle, bottom]          # index 0 is the top row
            if any(not r for r in rows):
                continue
            placed_rows = [pack_row(names, widths, forced=28 if i == 2 else None) for i, names in enumerate(rows)]
            if all(p is not None for p in placed_rows):
                break
        else:
            continue
        break
    else:
        raise ValueError("the 29 banks do not fit in three rows")
    heights = [max(info[n]["outline"][3] for n in r) for r in rows]
    y, top = {}, TRUNK_Y0 - TRUNK_W // 2 - TOP_CHANNEL
    for r in (0, 1, 2):
        y[r] = top - heights[r]
        top = y[r] - ROW_CHANNEL
    placements = {n: {"number": n, "x": x, "y": y[r], "row": r} for r, placed in enumerate(placed_rows) for n, x in placed.items()}
    mim_y = {code: (y[2] - MIM_CHANNEL - MIM_SIZES[code][1] if code in ("452", "453") else MIM_BOTTOM_ROW_Y)
             for code in MIM_SIZES}
    return {"rows": [{"row": r, "banks": sorted(placed_rows[r]), "y_nm": y[r], "height_nm": heights[r],
                      "channel_above_nm": [y[r] + heights[r], y[r - 1] if r else TRUNK_Y0 - TRUNK_W // 2]}
                     for r in (0, 1, 2)],
            "banks": placements, "mim_y_nm": mim_y}


def riser_column(info, at):
    """The x extent of a bank's global bus pins at its placement, halo included."""
    xs = [at["x"] + px for name, px, _ in info[at["number"]]["pins"] if name in BUSES]
    return [min(xs) - WIRE // 2 - HALO, max(xs) + WIRE // 2 + HALO]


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
    """For every bank a `sw_bank_NN` cell for the routed stream: the bank of
    `switch_banks.gds` with its density-fill instance pointed at a copy whose
    Metal4 dummy (`46/4`) has a window cut for each riser column of a bank
    below it that crosses it. Nothing else changes, so the committed abstract
    (`banks/sw_bank_NN.lef`) still describes it. The untouched cells are kept
    as `*_source` and pruned from the stream."""
    columns = {n: riser_column(info, at) for n, at in floor["banks"].items()}
    windows = {}
    for n, at in sorted(floor["banks"].items()):
        name, w = f"sw_bank_{n:02d}", info[n]["outline"][2]
        boxes = []
        h = info[n]["outline"][3]
        for m, below in sorted(floor["banks"].items()):
            if below["row"] <= at["row"]:
                continue
            c0, c1 = columns[m]
            if c1 > at["x"] and c0 < at["x"] + w:
                # In this bank's frame: the riser column of the bank below, across this bank's whole height.
                boxes.append(db.Box(max(c0, at["x"]) - at["x"], -1000, min(c1, at["x"] + w) - at["x"], h + 1000))
        source, fill = layout.cell(name), layout.cell(f"{name}__density_fill")
        source.name, fill.name = f"{name}_source", f"{name}__density_fill_source"
        cut = db.Region(boxes)
        new_fill = layout.create_cell(f"{name}__density_fill")
        for li in layout.layer_indexes():
            info_li = layout.get_info(li)
            if info_li.layer == METAL4[0] and info_li.datatype == 4 and boxes:
                new_fill.shapes(li).insert(db.Region(fill.shapes(li)) - cut)
            else:
                new_fill.shapes(li).insert(fill.shapes(li))
        cell = layout.create_cell(name)
        for li in layout.layer_indexes():
            cell.shapes(li).insert(source.shapes(li))
        for inst in source.each_inst():
            target = new_fill if inst.cell.name == fill.name else inst.cell
            cell.insert(db.CellInstArray(target.cell_index(), inst.trans))
        windows[n] = [[b.left + at["x"], b.bottom + at["y"], b.right + at["x"], b.top + at["y"]] for b in boxes]
    for n in sorted(floor["banks"]):
        for suffix in ("_source", "__density_fill_source"):
            layout.delete_cell(layout.cell(f"sw_bank_{n:02d}{suffix}").cell_index())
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

    # Trunk: 13 Metal3 tracks across the whole band. The banks sit under the pads, so a
    # track reaches every riser west and east of its own pad; the pad stubs are Metal2 under
    # the tracks they cross and take a Via2 only where they meet their own.
    tracks = {}
    for k, bus in enumerate(interface["tracks"]["order"]):
        yc = TRUNK_Y0 + k * TRUNK_PITCH
        pen.box(METAL3, TRUNK_X0, yc - TRUNK_W // 2, TRUNK_X1, yc + TRUNK_W // 2, net=bus)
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
    risers = 0
    for n, at in sorted(floor["banks"].items()):
        top_y = at["y"] + info[n]["outline"][3]
        for name, px, _ in info[n]["pins"]:
            if name in BUSES:
                x, ys, yc = at["x"] + px, top_y + STACK, tracks[name][0]
                pen.box(METAL2, x - WIRE // 2, top_y - PIN_H, x + WIRE // 2, ys + WIRE // 2, net=name)
                pen.square(VIA2, x, ys, VIA, net=name)
                pen.box(METAL3, x - WIRE // 2, ys - WIRE // 2, x + WIRE // 2, ys + WIRE // 2, net=name)
                pen.square(VIA3, x, ys, VIA, net=name)
                pen.box(METAL4, x - WIRE // 2, ys - WIRE // 2, x + WIRE // 2, yc + WIRE // 2, net=name)
                pen.square(VIA3, x, yc, VIA, net=name)
                risers += 1
    return layout, top, pen, tracks, risers, windows


def mim_routes(floor, info, abstract, pen):
    """Bank 28's eight MIM DUT pins to the four MIM abstracts, crossing-free by
    layer separation: Metal2 risers up into the channel above the bottom row,
    Metal3 lines west, Metal2 verticals down the west margin, Metal3 horizontals
    east along the channel south of the bottom row, then the approach beside the
    specimen on the pin's own layer: Metal3 for the bottom plate (F2/S2), Metal5
    for the top plate (F1/S1). The Kelvin sense contact joins the force contact
    at the DUT-side node, which is what `sense_contact: shared` says. Every net
    gets a labelled Metal2 pad at its approach corner."""
    at = floor["banks"][28]
    top_y = at["y"] + info[28]["outline"][3]
    dut = {name: at["x"] + px for name, px, _ in info[28]["pins"] if name[-3:] in MIM_SIZES}
    ch2_top = floor["rows"][2]["channel_above_nm"][1]
    mim_south = floor["rows"][2]["y_nm"] - MIM_CHANNEL
    riser_order = sorted(dut, key=dut.get)
    # The four bottom-plate approaches go south on Metal3 through the horizontals,
    # so the one that turns furthest west takes the southernmost horizontal.
    plate_order = ["F2_454", "F2_452", "F2_455", "F2_453", "F1_452", "F1_453", "F1_454", "F1_455"]
    line_y = {net: ch2_top - FILL_SPACE - 1500 * i for i, net in enumerate(riser_order)}
    vert_x = {net: X_START - 20000 + 2000 * i for i, net in enumerate(riser_order)}
    hor_y = {net: mim_south + 4000 + 2000 * i for i, net in enumerate(plate_order)}
    routes = {}
    for net in riser_order:
        pair, code = net[1], net[-3:]                   # F1_452 is pair 1, the top plate; F2_452 pair 2, the bottom
        m = abstract["macros"][f"mim_{code}_kelvin"]
        mx, my = MIM_X[code], floor["mim_y_nm"][code]
        force, sense = m["pins"][f"F{pair}"], m["pins"][f"S{pair}"]
        x_t = mx - MIM_MARGIN if pair == "2" else mx + m["size_nm"][0] + MIM_MARGIN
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
        low = min(my + force["rect_nm"][1], my + sense["rect_nm"][1])
        layer = {"Metal3": METAL3, "Metal5": METAL5}[force["layer"]]
        if layer == METAL5:
            pen.square(VIA3, x_t, yh, VIA, net=net)
            pen.box(METAL4, x_t - WIRE // 2, yh - WIRE // 2, x_t + WIRE // 2, yh + WIRE // 2, net=net)
            pen.square(VIA4, x_t, yh, VIA, net=net)
        pen.box(layer, x_t - WIRE // 2, low - WIRE // 2, x_t + WIRE // 2, yh + WIRE // 2, net=net)
        for p in (force, sense):
            px0, py0, px1, py1 = p["rect_nm"]
            reach = mx + px1 if layer == METAL3 else mx + px0
            pen.box(layer, min(reach, x_t), my + py0, max(reach, x_t), my + py1, net=net)
        routes[net] = {"dut_x_nm": xr, "line_y_nm": yl, "margin_x_nm": xv, "horizontal_y_nm": yh,
                       "approach_x_nm": x_t, "approach_layer": force["layer"], "pins": [f"F{pair}", f"S{pair}"],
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
    parser.add_argument("--build-only", action="store_true", help="write the stream, check nothing")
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
    GDS.write_bytes(streams[0])
    layout, top, pen, tracks, risers, windows, routes = built
    if args.build_only:
        print(f"built {TOP}: {risers} risers, {len(routes)} MIM routes, {sum(len(w) for w in windows.values())} fill windows; "
              f"rows {[r['y_nm'] for r in floor['rows']]}")
        return 0
    from layout.selection import route_verify as verify
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        sibling, sibling_pen = verify.pinonly_sibling(floor, info, abstract, scratch / "selection_top_pins_only.gds")
        report = verify.extract_top(sibling, pdk_root, scratch)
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
                        "pads": "flow/shuttle-stream/frame.artifacts.json: the configured nine-analog-pad frame"},
            "floorplan": {
                "core_nm": list(CORE), "pad_cell_nm": [PAD_W, PAD_H], "pad_y0_nm": PAD_Y0,
                "pads": [{"bus": bus, "analog_pad": pad, "x0_nm": PAD_X0[pad], "landing_nm": [PAD_X0[pad] + BAR[0], PAD_Y0 + BAR[2], PAD_X0[pad] + BAR[1], PAD_Y0 + BAR[3]],
                          "stub_x_nm": PAD_X0[pad] + PAD_W // 2} for bus, pad in sorted(pad_of.items(), key=lambda kv: kv[1])],
                "fingers_x_nm": [list(f) for f in FINGERS],
                "trunk": {"x_nm": [TRUNK_X0, TRUNK_X1], "track0_y_nm": TRUNK_Y0, "pitch_nm": TRUNK_PITCH, "width_nm": TRUNK_W,
                          "layer": "Metal3", "order": interface["tracks"]["order"], "stub_layer": "Metal2", "riser_layer": "Metal4"},
                "rows": floor["rows"], "row_channel_nm": ROW_CHANNEL, "top_channel_nm": TOP_CHANNEL, "west_margin_nm": [CORE[0], X_START],
                "banks": {f"{n:02d}": dict(at, riser_column_nm=riser_column(info, at), fill_windows_nm=windows[n]) for n, at in sorted(floor["banks"].items())},
                "mim": {code: {"macro": f"mim_{code}_kelvin", "x_nm": MIM_X[code], "y_nm": floor["mim_y_nm"][code], "size_nm": list(MIM_SIZES[code])} for code in MIM_SIZES},
                "regions_nm": {"decoder": list(DECODER), "oscillator": list(OSCILLATOR)},
            },
            "routing": {"risers": risers, "mim": routes, "length_um": metal_lengths(pen)},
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
