"""Replace the compact selection block's four capacitor abstracts with their mask hierarchies."""

import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile

import klayout.db as db

from assemble import Masters, digest, stream
from check_members import match
from layout.selection import route, route_verify


PLATES = {"1": ("Metal5", route.METAL5, "top"), "2": ("Metal3", route.METAL3, "bot")}


def instances(top):
    result = {}
    for inst in top.each_inst():
        if inst.cell.name in result or inst.is_complex() or inst.is_regular_array():
            raise ValueError(f"Unexpected placement of {inst.cell.name}")
        result[inst.cell.name] = inst
    return result


def label_probe(cell, layer, name, transform):
    labels = [
        shape.text
        for shape in cell.shapes(cell.layout().layer(layer[0], route.LABEL)).each()
        if shape.is_text() and shape.text.string == name
    ]
    if len(labels) != 1:
        raise ValueError(f"Expected one {name} label in {cell.name} on {layer}")
    point = transform * db.Point(labels[0].x, labels[0].y)
    return db.Box(point.x - 1, point.y - 1, point.x + 1, point.y + 1)


def physical_contacts(layout, top, macros, origins):
    placed = instances(top)
    # Trace only the parent wiring so a child pin or plate cannot close a broken route.
    wires = {
        layer: db.Region(top.shapes(layout.layer(*layer))).merged()
        for layer in route_verify.LAYERS
    }
    bank = placed["sw_bank_28"]
    bank_metal = db.Region(bank.cell.shapes(layout.layer(*route.METAL2)))
    electrodes = {}
    accesses = {}
    for macro, abstract in macros.items():
        code = str(abstract["code"])
        inst = placed[f"mim_{code}"]
        origin = origins[macro]
        expected = db.Box(0, 0, *abstract["size_nm"]).transformed(origin)
        if inst.bbox() != expected or inst.trans.angle or inst.trans.is_mirror():
            raise ValueError(f"{macro} no longer occupies its reserved footprint")
        for pair, (lef_layer, layer, label) in PLATES.items():
            probe = label_probe(inst.cell, layer, label, db.Trans())
            plate = db.Region(inst.cell.begin_shapes_rec(layout.layer(*layer))).merged()
            plate = plate.overlapping(db.Region(probe))
            if plate.count() != 1:
                raise ValueError(f"{macro} has no unique {label} electrode")
            net = f"F{pair}_{code}"
            electrodes[net] = (layer, plate.transformed(inst.trans))
            accesses[net] = {}
            for name in (f"F{pair}", f"S{pair}"):
                pin = abstract["pins"][name]
                if pin["layer"] != lef_layer:
                    raise ValueError(f"Unexpected layer for {macro} {name}")
                accesses[net][name] = db.Box(*pin["rect_nm"]).transformed(origin)

    contacts = {}
    for net, pins in accesses.items():
        bank_pin = label_probe(bank.cell, route.METAL2, net, db.Trans())
        if not (db.Region(bank_pin) - bank_metal).is_empty():
            raise ValueError(f"{net} label has no underlying bank pin metal")
        seed = bank_pin.transformed(bank.trans)
        reached = route_verify.trace(
            wires, route.METAL2, (seed.left, seed.bottom, seed.right, seed.top)
        )
        layer, plate = electrodes[net]
        connection = reached[layer] & plate
        contacts[net] = {}
        for name, box in pins.items():
            if not (db.Region(box) - connection).is_empty():
                raise ValueError(f"{net} misses the physical plate at {name}")
            contacts[net][name] = box.width() * box.height()
        for other, (other_layer, other_plate) in electrodes.items():
            if (
                other != net
                and not reached[other_layer].interacting(other_plate).is_empty()
            ):
                raise ValueError(f"{net} also reaches the physical plate of {other}")
    return contacts


def populate(selection_path, donor_path, output_path):
    selection = stream(selection_path)
    donor = stream(donor_path)
    top = selection.top_cell()
    if top.name != route.TOP:
        raise ValueError(f"Expected {route.TOP}, found {top.name}")
    macros = json.loads(route.MIM_ABSTRACT.read_text())["macros"]
    placed = instances(top)
    banks = {f"sw_bank_{number:02d}" for number in route.banks()}
    if set(placed) != banks | {f"{name}_abstract" for name in macros}:
        raise ValueError(
            "Expected one instance of every selection bank and capacitor abstract"
        )
    pool = Masters(selection)
    origins = {}
    for macro, abstract in sorted(macros.items()):
        inst = placed[f"{macro}_abstract"]
        if inst.trans.angle or inst.trans.is_mirror():
            raise ValueError(f"Unsupported rotation or mirror for {macro}")
        origins[macro] = inst.trans
        source = donor.cell(f"mim_{abstract['code']}")
        if source is None:
            raise ValueError(f"Missing physical capacitor for {macro}")
        box = source.bbox()
        if [box.width(), box.height()] != abstract["size_nm"]:
            raise ValueError(
                f"Physical capacitor has a different footprint from {macro}"
            )
        abstract_cell = inst.cell
        inst.cell_index = pool.copy(source).cell_index()
        inst.trans = origins[macro] * db.Trans(-box.left, -box.bottom)
        selection.delete_cell(abstract_cell.cell_index())

    with tempfile.TemporaryDirectory(dir=output_path.parent) as tmp:
        candidate = Path(tmp) / "populated.gds"
        opts = route.options()
        opts.select_cell(top.cell_index())
        selection.write(str(candidate), opts)
        saved = stream(candidate)
        actual = instances(saved.top_cell())
        names = banks | {f"mim_{abstract['code']}" for abstract in macros.values()}
        if set(actual) != names or any(
            c.name.endswith("_abstract") for c in saved.each_cell()
        ):
            raise ValueError("Unexpected master hierarchy in populated stream")
        original = stream(selection_path)
        old_top = original.top_cell()
        old = instances(old_top)
        for name in banks:
            if actual[name].trans != old[name].trans:
                raise ValueError(f"Moved bank {name}")
            match(actual[name].cell, old[name].cell)
        for layer in old_top.layout().layer_infos():
            before = old_top.shapes(original.layer(layer))
            after = saved.top_cell().shapes(saved.layer(layer))
            if Counter(s.to_s() for s in before.each()) != Counter(
                s.to_s() for s in after.each()
            ):
                raise ValueError(f"Changed selection top wiring on {layer}")
        for abstract in macros.values():
            name = f"mim_{abstract['code']}"
            match(actual[name].cell, donor.cell(name))
        contacts = physical_contacts(saved, saved.top_cell(), macros, origins)
        footprints = {}
        for name in sorted(names - banks):
            box = actual[name].bbox()
            footprints[name] = [box.left, box.bottom, box.right, box.top]
        result = {
            "selection_gds_sha256": digest(selection_path),
            "capacitor_source_gds_sha256": digest(donor_path),
            "populated_gds_sha256": digest(candidate),
            "bank_count": len(banks),
            "capacitor_footprints_nm": footprints,
            "plate_contact_area_nm2": contacts,
        }
        candidate.replace(output_path)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("selection", "capacitor_donor", "output", "report"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    paths = [p.resolve() for p in vars(args).values()]
    if len(set(paths)) != len(paths):
        parser.error("each input and output must have a different path")
    result = populate(args.selection, args.capacitor_donor, args.output)
    args.report.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
