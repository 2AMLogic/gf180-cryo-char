"""Build ``cryo_char_block``: the GDS, the DEF, the LEF abstract, the reference
netlist and the manifest of one scenario.

    python3 -m layout.block.build [--scenario region] [--out DIR]

The GDS places every macro the scenario keeps (``floorplan.place``) under one
top cell and adds the boundary pins of ``contract.json``:

* the nine north bus pins are Metal4 stubs at the north edge, each under the
  shared die's pad it runs to;
* VSS and VDD are two closed Metal5 rings, flush with the boundary and one
  spacing inside it. VSS lands on Metal5 and VDD reaches the edges on Metal4;
* the south pins extend the controller's own pins: each is a Metal2 stub from
  the controller pin the contract binds it to, straight down to the south
  edge, so the pin is connected to the controller in the GDS as delivered;
* ``RO_READ``, the oscillator receiver's mode control, is drawn by
  ``layout.block.receiver``: its stub rises into the ring bank's ``read`` pin,
  and one controller-supply inverter beside the bank makes ``read_b``.

Nothing else is wired at the top level in this increment: the buses, the
decoder routes, the specimen nets and the supply straps of the macros inside
the block are open, and the reference netlist says so (every pin nothing
connects gets a net of its own). The DEF is the reference's wiring source, as
in the die check; the LEF is what the shared die places and routes against.

The manifest binds the files by sha256, records the outline, the pins and
the sources, and states what the block does and does not connect.
"""

from __future__ import annotations

import argparse
import json
import shlex
import shutil
import sys
from pathlib import Path

from layout import netlist, stored
from layout.block import interface
from layout.block import macros as catalogue
from layout.block import receiver
from layout.block.floorplan import place
from layout.block.macros import CONTROLLER, Macro
from layout.gds import write_gds_digest
from layout.records import sha256_file

HERE = Path(__file__).resolve().parent
SCHEMA_MANIFEST = "gf180-cryo-char.layout.block-manifest/1"
ROUTING_LAYERS = {34: "Metal1", 36: "Metal2", 42: "Metal3", 46: "Metal4", 81: "Metal5"}
CONTROLLER_INSTANCE = "ctrl"


def _um(n: int) -> str:
    return f"{n / 1000:.3f}"


def _rect(box) -> str:
    return f"{_um(box.left)} {_um(box.bottom)} {_um(box.right)} {_um(box.top)}"


def assemble(placement, macros: dict[str, Macro], contract: dict, mode: receiver.Plan | None = None):
    """The block layout: every source stream read into one layout, each kept
    master instanced at its place, the boundary pins drawn and labelled, the
    receiver's cells and wiring streamed."""
    import klayout.db as db

    mode = mode or receiver.plan(placement, macros)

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

    height, width = placement.height_nm, placement.width_nm
    pins: dict[str, list] = {}
    metal4, text4 = layout.layer(*interface.METAL4), layout.layer(*interface.METAL4_TEXT)
    for bus, x in interface.north_pin_x(contract).items():
        half = interface.BUS_PIN_WIDTH_NM // 2
        box = db.Box(x - half, height - interface.BUS_PIN_LENGTH_NM, x + half, height)
        top.shapes(metal4).insert(box)
        top.shapes(text4).insert(db.Text(bus, db.Trans(x, height - interface.BUS_PIN_LENGTH_NM // 2)))
        pins[bus] = [box]
    metal5, text5 = layout.layer(*interface.METAL5), layout.layer(*interface.METAL5_TEXT)
    for net, ring, _ in interface.rings(width, height):
        top.shapes(metal5).insert(ring)
        if net == "VSS":
            top.shapes(text5).insert(db.Text(net, db.Trans(width // 2, interface.RING_WIDTH_NM // 2)))
    via4 = layout.layer(41, 0)
    for net, box in interface.supply_segments(width, height):
        if net == "VDD":
            top.shapes(metal4).insert(box)
            # Four 0.26 µm Via4 cuts at the tab's inboard end, on VDD only.
            x = box.right - box.height() // 2 if box.left == 0 else box.left + box.height() // 2
            y = box.center().y
            for dx in (-400, 400):
                for dy in (-400, 400):
                    top.shapes(via4).insert(db.Box(-130, -130, 130, 130).moved(x + dx, y + dy))
            if net not in pins:
                top.shapes(text4).insert(db.Text(net, db.Trans(x, y)))
        pins.setdefault(net, []).append(box)

    metal2, text2 = layout.layer(*interface.METAL2), layout.layer(*interface.METAL2_TEXT)
    controller = layout.cell(CONTROLLER)
    cx, cy = placement.macros[CONTROLLER]
    box = controller.bbox()
    cx, cy = cx - box.left, cy - box.bottom
    pin_metal = db.Region(controller.begin_shapes_rec(metal2))
    bound = {}
    for name in contract["pin_order"]["south"]:
        instance, _, pin = contract["pins"][name]["bound"].rpartition(".")
        if instance != CONTROLLER_INSTANCE:
            if name != receiver.PIN:
                raise ValueError(f"{name} is bound to {instance}.{pin}, not the controller")
            if (instance, pin) not in mode.nets()[receiver.PIN]:
                raise ValueError(f"{name} is bound to {instance}.{pin}, which the receiver does not reach")
            continue
        labels = [
            shape.text
            for shape in controller.shapes(text2).each()
            if shape.is_text() and shape.text.string == pin
        ]
        if len(labels) != 1:
            raise ValueError(f"the controller carries {len(labels)} {pin} labels")
        at = labels[0]
        # The controller's pin metal under its label, and where that piece
        # meets the cell's south edge: the stub continues exactly that width
        # down to the block.
        under = pin_metal.merged().interacting(db.Region(db.Box(at.x - 1, at.y - 1, at.x + 1, at.y + 1)))
        if under.count() != 1:
            raise ValueError(f"{pin}: {under.count()} pieces of Metal2 under its label")
        pieces = under & db.Region(db.Box(box.left, box.bottom, box.right, box.bottom + 200))
        pieces = pieces.merged()
        if pieces.count() != 1:
            raise ValueError(f"{pin}: {pieces.count()} pieces of Metal2 meet the controller's south edge at its label")
        foot = pieces.bbox()
        stub = db.Box(cx + foot.left, 0, cx + foot.right, cy + 200)
        top.shapes(metal2).insert(stub)
        top.shapes(text2).insert(db.Text(name, db.Trans(cx + (foot.left + foot.right) // 2, 500)))
        pins[name] = [stub]
        bound[name] = pin
    pins.update(receiver.draw(layout, top, mode))
    return layout, top, pins, bound


def write_def(
    path: Path,
    placement,
    macros: dict[str, Macro],
    contract: dict,
    pins: dict[str, list],
    bound: dict,
    mode: receiver.Plan | None = None,
) -> None:
    """The DEF the reference netlist is generated from: the placements and the
    top-level wiring, including the physical terminals of every boundary net."""
    mode = mode or receiver.plan(placement, macros)
    order = interface.pin_names(contract)
    lines = [
        "VERSION 5.8 ;",
        f"DESIGN {contract['top']} ;",
        "UNITS DISTANCE MICRONS 1000 ;",
        f"DIEAREA ( 0 0 ) ( {placement.width_nm} {placement.height_nm} ) ;",
        f"COMPONENTS {len(placement.kept) + len(mode.cells)} ;",
    ]
    for name in placement.kept:
        x, y = placement.macros[name]
        instance = CONTROLLER_INSTANCE if name == CONTROLLER else name
        lines.append(f"   - {instance} {macros[name].lef_master} + FIXED ( {x} {y} ) N ;")
    for cell in mode.cells.values():
        x, y = cell.lower_left_nm
        lines.append(f"   - {cell.instance} {cell.master} + FIXED ( {x} {y} ) {cell.orientation} ;")
    lines.append("END COMPONENTS")
    lines.append(f"PINS {len(order)} ;")
    for name in order:
        pin = contract["pins"][name]
        lines.append(f"   - {name} + NET {name} + DIRECTION {pin['direction']} + USE {pin['use']}")
        for box in pins[name]:
            lines.append(f"     + PORT + LAYER {pin['layer']} ( 0 0 ) ( {box.width()} {box.height()} )")
            lines.append(f"       + FIXED ( {box.left} {box.bottom} ) N")
        lines[-1] += " ;"
    lines.append("END PINS")
    mode_nets = mode.nets()
    nets = []
    for name in order:
        use = contract["pins"][name]["use"]
        terms = [("PIN", name)]
        if name in bound:
            terms.append((CONTROLLER_INSTANCE, bound[name]))
        terms += [tuple(term) for term in mode_nets.get(name, ())]
        nets.append(f"   - {name} " + " ".join(f"( {i} {p} )" for i, p in terms) + f" + USE {use} ;")
    nets.append(f"   - {receiver.COMPLEMENT} " + " ".join(f"( {i} {p} )" for i, p in mode_nets[receiver.COMPLEMENT])
                + " + USE SIGNAL ;")
    lines.append(f"NETS {len(nets)} ;")
    lines.extend(nets)
    lines.append("END NETS")
    lines.append("SPECIALNETS 0 ;")
    lines.append("END SPECIALNETS")
    lines.append("END DESIGN")
    path.write_text("\n".join(lines) + "\n")


def write_lef(path: Path, placement, top, pins: dict[str, list], contract: dict) -> None:
    """The LEF abstract: the outline, every pin's shapes and the block as an
    obstruction on the five routing layers, the pin shapes cut out of it."""
    import klayout.db as db

    layers = {layout_number: top.layout().layer(layout_number, 0) for layout_number in ROUTING_LAYERS}
    obstructions = {n: db.Region(db.Box(0, 0, placement.width_nm, placement.height_nm)) for n in layers}
    lines = [
        "VERSION 5.8 ;",
        'BUSBITCHARS "[]" ;',
        'DIVIDERCHAR "/" ;',
        "UNITS",
        "  DATABASE MICRONS 1000 ;",
        "END UNITS",
        f"MACRO {contract['top']}",
        "  CLASS BLOCK ;",
        f"  FOREIGN {contract['top']} 0.000 0.000 ;",
        "  ORIGIN 0.000 0.000 ;",
        f"  SIZE {_um(placement.width_nm)} BY {_um(placement.height_nm)} ;",
        "  SYMMETRY X Y ;",
    ]
    for name in interface.pin_names(contract):
        spec = contract["pins"][name]
        layer = {"Metal5": 81, "Metal4": 46, "Metal2": 36}[spec["layer"]]
        lines.extend(
            [
                f"  PIN {name}",
                f"    DIRECTION {spec['direction']} ;",
                f"    USE {spec['use']} ;",
                "    PORT",
                f"      LAYER {spec['layer']} ;",
                *(f"        RECT {_rect(box)} ;" for box in pins[name]),
                "    END",
                f"  END {name}",
            ]
        )
        for box in pins[name]:
            obstructions[layer] -= db.Region(box)
    lines.append("  OBS")
    for number, layer_name in ROUTING_LAYERS.items():
        lines.append(f"    LAYER {layer_name} ;")
        region = obstructions[number].merged()
        for polygon in region.each():
            for part in polygon.decompose_trapezoids():
                box = part.bbox()
                if part.area() != box.area():
                    raise ValueError(f"the {layer_name} obstruction does not decompose into rectangles")
                lines.append(f"      RECT {_rect(box)} ;")
    lines.extend(["  END", f"END {contract['top']}", "END LIBRARY"])
    path.write_text("\n".join(lines) + "\n")


def build(out: Path, scenario: str = "region", work: Path | None = None) -> dict:
    """Build one scenario into ``out``; the manifest of what was written."""
    import klayout.db as db

    contract = interface.load()
    macros = catalogue.catalogue(work)
    placement = place(scenario, macros, contract)
    mode = receiver.plan(placement, macros)
    out.mkdir(parents=True, exist_ok=True)
    layout, top, pins, bound = assemble(placement, macros, contract, mode)
    tops = [cell.name for cell in layout.top_cells()]
    if tops != [contract["top"]]:
        raise ValueError(f"the block stream has the top cells {tops}")
    if (top.bbox().width(), top.bbox().height()) != (placement.width_nm, placement.height_nm) or top.bbox().p1 != db.Point(0, 0):
        raise ValueError(f"the block draws {top.bbox()}, not its outline")

    gds = out / f"{contract['top']}.gds"
    gds_sha256 = write_gds_digest(layout, gds)
    lef = out / f"{contract['top']}.lef"
    write_lef(lef, placement, top, pins, contract)
    def_file = out / f"{contract['top']}.def"
    write_def(def_file, placement, macros, contract, pins, bound, mode)

    pins_doc = out / "pins.json"
    netlist.cmd_pins(
        [str(gds), "--top", contract["top"], "--boundary-pins", "--join", str(HERE / "pin-groups.json"),
         "--out", str(pins_doc)]
    )
    confirm_pins(pins_doc, gds_sha256)
    spice = out / f"{contract['top']}.spice"
    netlist.cmd_emit([str(def_file), "--pins", str(pins_doc), "--out", str(spice)])
    request = out / "lvs.req.json"
    netlist.cmd_request(
        ["--pins", str(pins_doc), "--netlist", spice.name, "--gds", gds.name, "--out", str(request)]
    )

    kept = [macros[name] for name in placement.kept]
    north_margin = placement.height_nm - max(
        band["bottom_nm"] + band["height_nm"] for band in placement.bands
    )
    return {
        "schema": SCHEMA_MANIFEST,
        "top": contract["top"],
        "scenario": scenario,
        "outline_um": {"origin": [0, 0], "width": placement.width_nm / 1000, "height": placement.height_nm / 1000},
        "dbu_um": 0.001,
        "files": {
            name: {
                "name": path.name,
                "sha256": gds_sha256 if name == "gds" else sha256_file(path),
                "bytes": path.stat().st_size,
            }
            for name, path in (
                ("gds", gds), ("lef", lef), ("def", def_file), ("reference", spice),
                ("request", request), ("pins", pins_doc),
            )
        },
        "macros": {
            name: {
                "group": macro.group,
                "master": macro.name,
                "lower_left_nm": list(placement.macros[name]),
                "size_nm": [macro.width_nm, macro.height_nm],
                "codes": list(macro.codes),
                "supplies": macro.supplies(),
                "source": {"path": _relative(macro.gds), "sha256": macro.gds_sha256},
                "lef": {"master": macro.lef_master, "path": _relative(macro.lef), "sha256": sha256_file(macro.lef)},
            }
            for name, macro in ((name, macros[name]) for name in placement.kept)
        },
        "cut_codes": list(placement.cut),
        "bands": list(placement.bands),
        "north_margin_um": north_margin / 1000,
        "pins": {
            name: {
                "side": contract["pins"][name]["side"],
                "layer": contract["pins"][name]["layer"],
                "direction": contract["pins"][name]["direction"],
                "use": contract["pins"][name]["use"],
                "bound": contract["pins"][name]["bound"],
                "rects_nm": [[b.left, b.bottom, b.right, b.top] for b in pins[name]],
            }
            for name in interface.pin_names(contract)
        },
        "connected": {
            **{name: f"{CONTROLLER_INSTANCE}.{pin}" for name, pin in bound.items()},
            receiver.PIN: contract["pins"][receiver.PIN]["bound"],
        },
        "receiver": receiver.describe(mode, macros),
        "open": "every other top-level net: the buses, the decoder routes, the specimen nets and the macros' supply "
                "straps; the receiver's two cells and the receiver nets alone are wired",
        "sources": interface.sources(contract),
    }


def _relative(path: Path) -> str:
    return str(Path(path).resolve().relative_to(catalogue.REPO_ROOT))


def confirm_pins(pins_doc: Path, gds_sha256: str) -> None:
    """Refuse a pins document that was not read from the GDS the builder wrote."""
    found = json.loads(pins_doc.read_text()).get("gds_sha256")
    if found != gds_sha256:
        raise ValueError(f"{pins_doc} was read from GDS {str(found)[:12]}, not the {gds_sha256[:12]} this build wrote")


def install(out: Path, manifest: dict, command: str = "python3 -m layout.block.build --install") -> Path:
    """Copy a built block into ``layout/block/``: the GDS as ``layout.stored``
    delivers it, the rest as written, the manifest naming the committed files.
    The GDS is written without a timestamp, so the same build gives the same
    bytes. Up to the tracked-layout limit it is the gzip beside the manifest;
    above it the raw stream goes to the artifact store before anything here is
    touched, and the manifest names the stored revision instead. Only the GDS the
    build wrote and read its pins from is delivered: another file at that path
    never had the checks the delivery states."""
    gds = out / manifest["files"]["gds"]["name"]
    built = manifest["files"]["gds"]["sha256"]
    confirm_pins(out / manifest["files"]["pins"]["name"], built)
    held = stored.deliver(
        gds,
        f"layout/block/{gds.name}.gz",
        expected=built,
        command=command,
        checks=[
            "the stream has the one top cell of the contract",
            "the top cell draws exactly the scenario's outline",
            "each controller-bound south pin has one label over one piece of Metal2 that meets the controller's south edge",
        ],
    )
    for name in ("lef", "def", "reference", "request", "pins"):
        shutil.copyfile(out / manifest["files"][name]["name"], HERE / manifest["files"][name]["name"])
    for name in ("lef", "def", "reference", "request", "pins"):
        manifest["files"][name]["path"] = manifest["files"][name]["name"]
    manifest["files"]["gds"].update(held)
    manifest["sources"]["pin_groups"] = {"name": "pin-groups.json", "sha256": sha256_file(HERE / "pin-groups.json")}
    target = HERE / "manifest.json"
    target.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="layout.block.build", description=__doc__.split("\n\n")[0])
    parser.add_argument("--scenario", default="region", help="a scenario of contract.json (default: region)")
    parser.add_argument("--out", type=Path, default=HERE.parent / "_work/block/out", help="where to write the block's files")
    parser.add_argument("--install", action="store_true", help="also copy the built files into layout/block/")
    args = parser.parse_args(argv)
    manifest = build(args.out, args.scenario)
    target = args.out / "manifest.json"
    target.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    if args.install:
        target = install(args.out, manifest, shlex.join(["python3", "-m", "layout.block.build", *(argv or sys.argv[1:])]))
    print(f"{target}: {manifest['top']} {manifest['outline_um']['width']} x {manifest['outline_um']['height']} um, "
          f"{len(manifest['macros'])} macros, gds {manifest['files']['gds']['sha256'][:12]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
