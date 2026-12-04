"""Trace the saved carrier metal from package and controller ports through the compact core."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

import klayout.db as db

from assemble import ORIENT, digest, lef_sizes, parse_components, stream
from prepare_carrier import section
from selection_power import LAYERS, RAILS, bank_labels
from layout.selection import bus_interface, route


# Kelvin resistor markers (110/11..15) sit over the metal that forms the resistor
# body; the body is a device, not a wire, so tracing must not join its ends.
RESISTOR_MARKER = {34: 11, 36: 12, 42: 13, 46: 14, 81: 15}
COMP, NWELL, DNWELL, PPLUS, CONTACT = (22, 0), (21, 0), (12, 0), (31, 0), (33, 0)


def region(layout, top, layer):
    return db.Region(top.begin_shapes_rec(layout.layer(*layer))).merged()


def substrate_taps(layout, top):
    """Contact cuts landing on P+ active outside every NWELL and DNWELL."""
    wells = region(layout, top, NWELL) + region(layout, top, DNWELL)
    pactive = (region(layout, top, COMP) & region(layout, top, PPLUS)) - wells
    return region(layout, top, CONTACT).interacting(pactive).merged()


def extract(layout, top, substrate=False):
    """Extract carrier connectivity through metal, vias and Kelvin-resistor cuts.

    With substrate=True the P+ substrate taps also join through the common
    p-substrate, which the Metal1-Metal5 trace cannot see."""
    graph = db.LayoutToNetlist("carrier", layout.dbu)
    metal = {n: region(layout, top, (n, 0)) for n in LAYERS}
    # In gf180mcuD (5LM, MIM option B), the foundry general_connections.lvs
    # joins adjacent routing metals through *_n_cap. Cuts over FUSEtop connect
    # the capacitor electrode. Treating them as ordinary vias shorts its plates.
    fuse = region(layout, top, (75, 0))
    for cut in (38, 40, 41):
        metal[cut] -= fuse
    for n, marker in RESISTOR_MARKER.items():
        metal[n] -= region(layout, top, (110, marker))
    for n, layer in metal.items():
        graph.register(layer, str(n))
        graph.connect(layer)
    for below, above in zip(LAYERS, LAYERS[1:]):
        graph.connect(metal[below], metal[above])
    if substrate:
        taps = substrate_taps(layout, top)
        graph.register(taps, "tap")
        graph.connect(taps)
        graph.connect(taps, metal[34])
        graph.connect_global(taps, "SUBSTRATE")
    graph.extract_netlist()
    return graph, metal


def ring_return_paths(layout, top, placed, labels):
    """Package rails and buses that reach each ring-bank return pin through substrate."""
    graph, metal = extract(layout, top, substrate=True)

    def component(layer, pt):
        net = graph.probe_net(metal[layer], pt)
        return None if net is None else net.cluster_id

    package = defaultdict(set)
    for shape in top.shapes(layout.layer(81, 10)).each():
        if shape.is_text() and (
            shape.text.string in RAILS or shape.text.string.startswith("analog_PAD[")
        ):
            package[component(81, db.Point(shape.text.x, shape.text.y))].add(
                shape.text.string
            )
    reached = set()
    for name, inst in placed.items():
        if name == "dut_ro_bank":
            for layer, pt in labels[inst.cell.name].get("vss", []):
                reached |= package.get(component(layer, inst.trans * pt), set())
    return sorted(reached)


def placements(layout, top, routed, lef_dir):
    sizes = lef_sizes(sorted(lef_dir.glob("*.lef")))
    mask = {}
    for inst in top.each_inst():
        master = inst.cell.name
        if master.startswith("gf180mcu_fd_io__"):
            point = sizes[master].transformed(inst.trans).p1
        elif master.startswith("gf180mcu_fd_sc_mcu7t5v0__"):
            point = db.Point(inst.trans.disp.x, inst.trans.disp.y)
        elif master == "cryo_char_ctrl" or master.startswith(
            ("sw_bank_", "mim_", "dut_")
        ):
            point = inst.bbox().p1
            if master.startswith("mim_"):
                master += "_kelvin"
        else:
            continue
        key = master, point.x * 2, point.y * 2, ORIENT[inst.trans.to_s().split()[0]]
        if key in mask:
            raise ValueError(f"Duplicate carrier placement {key}")
        mask[key] = inst
    components = parse_components(routed)
    if len(mask) != len(components) or set(mask) != set(components.values()):
        raise ValueError("The GDS and DEF instance placements differ")
    return {name: mask[key] for name, key in components.items()}


def dut_owners(interface, bank_components):
    """Check each DUT's bank contacts and identify its metal for the digital probe."""
    contacts = defaultdict(set)
    for (bank, pin), groups in bank_components.items():
        for net in groups:
            contacts[net].add(f"{bank}.{pin}")

    owners = {}
    bank_shift = interface["addressing"]["bank_shift"]
    for entry in interface["codes"].values():
        for address, pins in entry.get("pins", {}).items():
            bank = f"sw_bank_{int(address) >> bank_shift:02d}"
            for pin in pins:
                terminal = f"{bank}.{pin}"
                groups = bank_components.get((bank, pin), set())
                if len(groups) != 1:
                    raise ValueError(
                        f"DUT contact {terminal} has {len(groups)} components"
                    )
                (net,) = groups
                expected = {terminal}
                if entry.get("wiring") == "short":
                    # The short standard joins force and sense within each pair.
                    expected = {f"{bank}.{side}{pin[1:]}" for side in "FS"}
                if contacts[net] != expected:
                    raise ValueError(
                        f"DUT contact {terminal} expects {', '.join(sorted(expected))} "
                        f"on its component, found {', '.join(sorted(contacts[net]))}"
                    )
                owners[net] = terminal
    return owners


def probe(path, routed, lef_dir, preview=False):
    layout = stream(path)
    top = layout.top_cell()
    if top.name != "chip_top":
        raise ValueError("Expected the full carrier")
    placed = placements(layout, top, routed, lef_dir)
    core = [
        i.bbox()
        for i in top.each_inst()
        if i.cell.name.startswith(("sw_bank_", "mim_", "dut_"))
        or i.cell.name == "cryo_char_ctrl"
    ]
    for name, inst in placed.items():
        if name.startswith(("tap_", "tie_")) and any(
            inst.bbox().overlaps(b) for b in core
        ):
            raise ValueError(f"Static pad-control cell {name} overlaps a core macro")
    graph, metal = extract(layout, top)

    def component(layer, pt):
        net = graph.probe_net(metal[layer], pt)
        if net is None:
            raise ValueError(f"No drawing metal at {pt} on {layer}/0")
        return net.cluster_id

    bonds = defaultdict(list)
    for shape in top.shapes(layout.layer(81, 10)).each():
        if shape.is_text():
            text = shape.text
            if text.string in RAILS or text.string.startswith("analog_PAD["):
                bonds[text.string].append(component(81, db.Point(text.x, text.y)))
    ids = {name: values[0] for name, values in bonds.items() if len(set(values)) == 1}
    interface = bus_interface.load()
    buses = {
        b["name"]: ids[f"analog_PAD[{b['analog_pad']}]"] for b in interface["buses"]
    }
    if (
        len(bonds["VDD"]) != 8
        or len(bonds["VSS"]) != 10
        or len(ids) != 11
        or len(set(ids.values())) != 11
    ):
        raise ValueError(
            "The nine analog and two supply nets must be distinct at all package bonds"
        )

    analog_count = power_count = 0
    bank_components = defaultdict(set)
    fixed_faults = []
    devices = {name for name in placed if name.startswith("dut_")}
    diode_returns = (
        {("sw_bank_27", "F1_445"), ("sw_bank_28", "F1_450")} if devices else set()
    )
    for name, pin, pt in bank_labels(layout, top):
        actual = component(36, pt)
        if pin.upper() in RAILS:
            power_count += 1
            if actual != ids[pin.upper()]:
                fixed_faults.append([name, pin])
        elif pin in buses:
            analog_count += 1
            if actual != buses[pin]:
                fixed_faults.append([name, pin])
        elif (name, pin) in diode_returns:
            if actual != ids["VSS"]:
                fixed_faults.append([name, pin])
        elif actual in ids.values():
            fixed_faults.append([name, pin])
        bank_components[name, pin].add(actual)
    if (power_count, analog_count) != (87, 184) or fixed_faults:
        raise ValueError(
            f"Bank interface has {power_count} supply, {analog_count} analog contacts, faults {fixed_faults[:20]}"
        )
    plates = set()
    caps = json.loads(route.MIM_ABSTRACT.read_text())["macros"]
    for macro in caps.values():
        code = macro["code"]
        base = placed[f"spec_{code}"].bbox().p1
        for pair in ("1", "2"):
            terminal = ("sw_bank_28", f"F{pair}_{code}")
            for role in ("F", "S"):
                box = db.Box(*macro["pins"][role + pair]["rect_nm"]).moved(
                    base.x, base.y
                )
                net = component(81 if pair == "1" else 42, box.center())
                if bank_components[terminal] != {net}:
                    raise ValueError(f"Capacitor {code} misses {role}{pair}")
            plates.add(net)
    if len(plates) != 8 or plates.intersection(ids.values()):
        raise ValueError(
            "Capacitor plates are not isolated from one another and the package buses"
        )

    duts = dut_owners(interface, bank_components)

    labels = {}
    for name, inst in placed.items():
        master = inst.cell.name
        if master not in labels:
            by_name = defaultdict(list)
            for n in (34, 36, 42, 46, 81):
                for sh in inst.cell.shapes(layout.layer(n, 10)).each():
                    if sh.is_text():
                        by_name[sh.text.string].append(
                            (n, db.Point(sh.text.x, sh.text.y))
                        )
            labels[master] = by_name
    terminals_checked = bias_contacts = 0
    for name in sorted(devices):
        inst = placed[name]
        for pin, points in labels[inst.cell.name].items():
            nets = {component(n, inst.trans * pt) for n, pt in points}
            rail = "VDD" if pin == "vprog" else pin
            if name == "dut_area_diode_bank" and pin in ("F1_445", "F1_450"):
                rail = "VSS"
            if rail in RAILS:
                if nets != {ids[rail]}:
                    raise ValueError(f"Specimen contact {name}.{pin} misses {rail}")
                bias_contacts += 1
            elif nets & (set(ids.values()) | set(plates)):
                raise ValueError(
                    f"Specimen contact {name}.{pin} reaches a package rail, analog bus or MIM plate"
                )
            terminals_checked += 1
    if devices and (len(devices), terminals_checked, bias_contacts) != (11, 1274, 11):
        raise ValueError(
            f"Unexpected specimen interfaces: {len(devices)} banks, {terminals_checked} contacts, {bias_contacts} bias contacts"
        )
    connected = 0
    digital_owner = {}
    package_components = set(ids.values())
    incomplete = []
    signals = section(routed.read_text(), "NETS")
    for name, entry in signals.items():
        pins = re.findall(r"\( (\S+) (\S+) \)", entry.split(" + USE ")[0])
        if len(pins) < 2:
            raise ValueError(f"Missing terminals on {name}")
        groups = set()
        for cell, pin in pins:
            inst = placed[cell]
            points = labels[inst.cell.name].get(pin)
            if not points:
                raise ValueError(f"Missing physical pin {cell}.{pin}")
            groups.update(component(layer, inst.trans * pt) for layer, pt in points)
        if groups & package_components:
            raise ValueError(f"Signal {name} reaches a package analog bus or supply")
        for net in groups:
            if net in duts:
                raise ValueError(
                    f"Digital signal {name} reaches DUT contact {duts[net]}"
                )
            owner = digital_owner.setdefault(net, name)
            if owner != name:
                raise ValueError(
                    f"Digital signals {owner} and {name} share a component"
                )
        if len(groups) == 1:
            connected += 1
        else:
            incomplete.append(name)
    if incomplete and not preview:
        raise ValueError(
            f"{len(incomplete)} digital nets open in carrier, starting with {incomplete[:5]}"
        )
    report = {
        "gds_sha256": digest(path),
        "placed_instances": len(placed),
        "power_bonds": {r: len(bonds[r]) for r in RAILS},
        "bank_supply_contacts": power_count,
        "analog_pads": len(buses),
        "bank_bus_contacts": analog_count,
        "isolated_capacitor_plates": len(plates),
        "capacitor_contacts": 2 * len(plates),
        "digital_nets": len(signals),
        "digital_nets_physically_connected": connected,
        "placement_preview": preview,
    }
    if devices:
        shorted = ring_return_paths(layout, top, placed, labels)
        if shorted and not preview:
            raise ValueError(
                f"Oscillator return reaches {shorted} through the common substrate"
            )
        report["ring_return_substrate_paths"] = shorted
        report["signal_nets"] = report.pop("digital_nets")
        report["signal_nets_physically_connected"] = report.pop(
            "digital_nets_physically_connected"
        )
        report.update(
            specimen_banks=len(devices),
            specimen_contacts=terminals_checked,
            specimen_bias_contacts=bias_contacts,
            grounded_diode_selection_contacts=len(diode_returns),
        )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("gds", "routed", "lef_dir", "report"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--placement-preview", action="store_true")
    args = parser.parse_args()
    result = probe(args.gds, args.routed, args.lef_dir, args.placement_preview)
    args.report.write_text(json.dumps(result, indent=2) + "\n")
