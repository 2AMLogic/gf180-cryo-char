"""Insert the isolated oscillator bank into the pad-repaired 428-signal carrier."""

import argparse
import gzip
import json
from pathlib import Path
import tempfile

import klayout.db as db

from assemble import STACK, digest, on_stream_grid, route_masks, stream
from layout.carrier import lef_files_in
from layout.selection import landing, route
from place_specimens import cut_mesh
from prepare_carrier import rectangle, section, write_section
from specimen_banks import pin_labels, write_lef

BANK = "dut_ro_bank"
SAMPLE = Path(__file__).resolve().parents[2] / "design/ro-isolation/return-trial/bank"
CARRIER_HASH = "bc8e4265265862e31b29af0dce12167b37d1a8858ed75d142de1462da807761d"


def guard_route(pin):
    """Reach the known ground stripe north of the socket without crossing VRO."""
    x, y = pin.x, pin.y
    lift = y + 560
    landing = db.Point(2037220, 2310860)
    end, high = landing.x, landing.y

    def square(cx, cy, half):
        return db.Box(cx - half, cy - half, cx + half, cy + half)

    return [
        (36, db.Box(x - 210, y - 210, x + 210, lift + 210)),
        (36, square(x, lift, 250)), (38, square(x, lift, 130)),
        (42, square(x, lift, 250)),
        (42, db.Box(x - 210, lift - 210, end + 210, lift + 210)),
        (42, db.Box(end - 210, lift - 210, end + 210, high + 210)),
        (42, square(end, high, 250)), (40, square(end, high, 130)),
        (46, square(end, high, 250)),
    ]


def vro_landing(source, inst):
    """Join the parallel VRO conductors at the socket on Metal2 and Metal3."""
    nets = section(source, "NETS")
    entry = nets["ring_vro"]
    if "( dut_ro_bank vro )" not in entry or "+ FIXED " not in entry:
        raise ValueError("Expected the fixed oscillator VRO signal")
    strokes = [("Metal2", x, 403700, x, 405070) for x in (95760, 95960, 96160)]
    strokes.append(("Metal3", 78210, 404640, 96350, 404640))
    for layer, x, y, xx, yy in strokes:
        a = inst.trans * db.Point(x, y)
        b = inst.trans * db.Point(xx, yy)
        entry += f"\n      NEW {layer} ( {2*a.x} {2*a.y} 0 ) ( {2*b.x} {2*b.y} 0 )"
    nets["ring_vro"] = entry
    return write_section(source, "NETS", nets)


def clear_carrier_fill(layout, top, inst):
    """Clear bank-owned dummy metal within 2 µm of installed carrier conductors."""
    fill = layout.cell("isolated_bank_density_fill")
    box = db.Region(inst.bbox().enlarged(2000))
    affected = {}
    for number in (34, 36, 42, 46, 81):
        mask = db.Region(top.shapes(layout.layer(number, 0))) & box
        keepout = mask.transformed(inst.trans.inverted()).sized(2000)
        shapes = fill.shapes(layout.layer(number, 4))
        before = db.Region(shapes)
        hits = before.interacting(keepout)
        affected[str(number)] = hits.count()
        if hits.is_empty():
            continue
        result = before.not_interacting(keepout) + landing.sturdy(hits - keepout, layout.dbu)
        shapes.clear()
        shapes.insert(result)
        if not (db.Region(shapes) & keepout).is_empty():
            raise ValueError(f"Bank dummy metal remains inside carrier clearance on {number}")
    return affected


def _stream(parent_def, parent_gds, lefs, tech, contacts, out):
    if digest(parent_gds) != CARRIER_HASH:
        raise ValueError("Expected the recorded 428-signal GDS with repaired pad power")
    layout = stream(parent_gds)
    top = layout.top_cell()
    inst, = [item for item in top.each_inst() if item.cell.name == BANK]
    old = inst.cell
    former = pin_labels(old)
    with tempfile.TemporaryDirectory() as scratch:
        gds = Path(scratch) / "bank.gds"
        gds.write_bytes(gzip.decompress((SAMPLE / "ro_bank.gds.gz").read_bytes()))
        if digest(gds) != json.loads((SAMPLE / "evidence.json").read_text())["gds_sha256"]:
            raise ValueError("Isolated oscillator GDS digest changed")
        bank = stream(gds)
    donor = bank.top_cell()
    guard = db.Point(152000, 403360)
    labels = pin_labels(donor)
    if labels != {**former, (36, guard.x, guard.y): {"vsub"}}:
        raise ValueError("The revised bank must preserve the original oscillator socket")
    for cell in bank.each_cell():
        cell.name = "isolated_bank_" + cell.name
    old.clear()
    old.copy_tree(donor)
    # Preserve the full original vss pin window and the DEF origin.
    old.shapes(layout.layer(36, 0)).insert(db.Box(0, 402860, 850, 403860))
    box = inst.bbox()
    if box != db.Box(1870000, 1900000, 2180410, 2321560):
        raise ValueError(f"Unexpected mask extent at the oscillator socket: {box}")

    shapes = guard_route(inst.trans * guard)
    # The mesh runs on a 0.1 µm grid and DEF coordinates are half-nanometres.
    halo = box.enlarged(6000)
    halo_def = db.Box(200 * (halo.left // 100), 200 * (halo.bottom // 100),
                      200 * ((halo.right + 99) // 100), 200 * ((halo.top + 99) // 100))
    source = vro_landing(parent_def.read_text(), inst)
    rails = section(source, "SPECIALNETS")
    clipped = {}
    for rail in ("VDD", "VSS"):
        rails[rail], clipped[rail] = cut_mesh(rails[rail], [halo_def], ("Metal5",))
    rails["VSS"] = rails["VSS"].replace("+ USE GROUND", "( dut_ro_bank vsub ) + USE GROUND", 1)
    for number, metal_box in shapes:
        rails["VSS"] += "\n      " + rectangle(number, metal_box)

    out.mkdir(parents=True, exist_ok=True)
    routed = out / "isolated.def"
    routed.write_text(write_section(source, "SPECIALNETS", rails))
    libs = lef_files_in(lefs.resolve())
    before = route_masks(parent_def, tech, lefs=libs)
    after = route_masks(routed, tech, lefs=libs)
    for name in after:
        bare = top.shapes(layout.layer(STACK[name], 0))
        old_mask = on_stream_grid(name, before[name])
        new_mask = on_stream_grid(name, after[name])
        if not (old_mask ^ db.Region(bare)).is_empty():
            raise ValueError(f"Source GDS disagrees with original DEF on {name}")
        if not ((old_mask ^ new_mask) - db.Region(halo.enlarged(6000))).is_empty():
            raise ValueError(f"Carrier wiring outside the oscillator region changed on {name}")
        bare.clear()
        bare.insert(new_mask)
    affected = clear_carrier_fill(layout, top, inst)
    opts = route.options()
    opts.select_cell(top.cell_index())
    gds = out / "isolated.gds"
    layout.write(str(gds), opts)

    view = json.loads(contacts.read_text())[BANK]
    view["width_nm"], view["height_nm"] = box.width(), box.height()
    view["pins"]["vsub"] = {
        "source_label": "vsub", "layer": 36, "center_nm": [guard.x, guard.y],
        "rect_nm": [guard.x - 500, guard.y - 500, guard.x + 500, guard.y + 500],
    }
    if set(view["pins"]) != {pin for pins in labels.values() for pin in pins}:
        raise ValueError("Router contacts differ from saved oscillator pins")
    for pin, info in view["pins"].items():
        mask = db.Region(old.begin_shapes_rec(layout.layer(info["layer"], 0)))
        if not (db.Region(db.Box(*info["rect_nm"])) - mask).is_empty():
            raise ValueError(f"Pin window escapes saved conductor at {pin}")
    write_lef(old, view, out / (BANK + ".lef"))
    return {"gds_sha256": digest(gds), "def_sha256": digest(routed),
            "parent_gds_sha256": digest(parent_gds), "clipped_mesh_elements": clipped,
            "trimmed_fill_tiles": affected, "routing_ports": len(view["pins"])}


def integrate(parent_def, parent_gds, lefs, tech, contacts, out):
    outputs = [out / "isolated.def", out / "isolated.gds", out / (BANK + ".lef")]
    sources = [parent_def, parent_gds, contacts, tech, lefs / (BANK + ".lef")]
    if {p.resolve() for p in outputs} & {p.resolve() for p in sources}:
        raise ValueError("A generated view would replace a source file")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as folder:
        tmp = Path(folder)
        result = _stream(parent_def, parent_gds, lefs, tech, contacts, tmp)
        for dest in outputs:
            (tmp / dest.name).replace(dest)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("parent_def", "parent_gds", "lefs", "tech", "contacts", "out"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    print(json.dumps(integrate(**vars(args)), indent=2))
