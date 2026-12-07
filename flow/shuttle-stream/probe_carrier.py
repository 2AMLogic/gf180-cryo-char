"""Trace the saved carrier metal from package and controller ports through the compact core."""

import argparse
from collections import defaultdict
import importlib.util
import json
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace

import klayout.db as db

from assemble import ORIENT, digest, lef_sizes, parse_components, stream
from prepare_carrier import section
from selection_power import LAYERS, RAILS, bank_labels
from layout.gds import write_gds
from layout.selection import bus_interface, route
from kelvin_probe import BANK, CODES, PORTS, every_site, four_terminal_sites, verify_bank


# Kelvin resistor markers (110/11..15) sit over the metal that forms the resistor
# body; the body is a device, not a wire, so tracing must not join its ends.
RESISTOR_MARKER = {34: 11, 36: 12, 42: 13, 46: 14, 81: 15}
COMP, NWELL, DNWELL, PPLUS, CONTACT = (22, 0), (21, 0), (12, 0), (31, 0), (33, 0)
LVPWELL = (204, 0)
RING = "dut_ro_bank"
RING_RECORD = route.ROOT / "design/ro-isolation/return-trial"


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


def ring_return_paths(layout, top):
    """What the oscillator's local return reaches when the common substrate conducts.

    Pair 2 must be its only way to the package. Report the package rails and
    buses on its component, and the specimen banks' grounded VSS contacts."""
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
    grounded = defaultdict(set)
    returns = set()
    for inst in top.each_inst():
        name = inst.cell.name
        if not name.startswith("dut_"):
            continue
        for layer in (36, 42):
            for shape in inst.cell.shapes(layout.layer(layer, 10)).each():
                if not shape.is_text():
                    continue
                net = component(layer, inst.trans * db.Point(shape.text.x, shape.text.y))
                if name == RING and shape.text.string == "vss":
                    returns.add(net)
                elif name != RING and shape.text.string == "VSS":
                    grounded[net].add(f"{name}.VSS")
    if len(returns) != 1 or None in returns:
        raise ValueError("Expected one conductor at the oscillator return contact")
    (net,) = returns
    return {
        "package_nets": sorted(package.get(net, set())),
        "grounded_specimen_contacts": sorted(grounded.get(net, set())),
    }, sorted(pin for pins in grounded.values() for pin in pins)


def remove_ring_isolation(layout, top):
    """Fault control: delete the oscillator bank's deep Nwell and local P-wells."""
    (bank,) = [i.cell for i in top.each_inst() if i.cell.name == RING]
    cells = {bank.cell_index(), *bank.called_cells()}
    for inst in top.each_inst():
        if inst.cell.name != RING and cells & {
            inst.cell_index,
            *inst.cell.called_cells(),
        }:
            raise ValueError(f"{inst.cell.name} shares a cell with the oscillator bank")
    removed = 0
    for index in cells:
        for well in (DNWELL, LVPWELL):
            shapes = layout.cell(index).shapes(layout.layer(*well))
            removed += shapes.size()
            shapes.clear()
    if not removed:
        raise ValueError("The oscillator bank has no isolation wells to remove")
    return removed


def ring_pickups(layout, top, scratch):
    """Repeat the bank's own pickup and well-bias checks on its placed copy.

    The window keeps every mask and carrier conductor within 2 µm of the bank,
    so a strap or well that joined the return to substrate would be included."""
    spec = importlib.util.spec_from_file_location(
        "ring_return_probe", RING_RECORD / "probe.py"
    )
    bank_probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bank_probe)
    (bank,) = [i for i in top.each_inst() if i.cell.name == RING]
    box = bank.bbox().enlarged(2000)
    window = db.Layout()
    window.dbu = layout.dbu
    cell = window.create_cell("carrier_ring_window")
    for layer in layout.layer_indices():
        info = layout.get_info(layer)
        if info.datatype == 10:
            continue
        mask = db.Region(top.begin_shapes_rec_touching(layer, box)) & db.Region(box)
        cell.shapes(window.layer(info)).insert(mask)
    for metal in (34, 36, 42, 46, 81):
        labels = cell.shapes(window.layer(metal, 10))
        for shape in bank.cell.shapes(layout.layer(metal, 10)).each():
            if shape.is_text():
                labels.insert(shape, bank.trans)
    path = scratch / "ring-window.gds"
    write_gds(window, path)
    intact = bank_probe.probe(path, "isolated", None, check_domains=True)
    fault = bank_probe.probe(path, "bypassed", scratch / "ring-window-fault.gds")
    expected = json.loads((RING_RECORD / "bank/evidence.json").read_text())
    if intact.pop("well_domains") != expected["well_domains"]:
        raise ValueError("Placement changed an oscillator well bias or oxide class")
    if intact != expected["substrate"] or fault != expected["removed_wells"]:
        raise ValueError("Placement changed the oscillator's substrate isolation")
    return {"intact": intact, "without_isolation_wells": fault}


def ring_return(layout, top):
    """Check the opened die's oscillator return and prove the check sees a bypass.

    The fault control removes the bank's isolation wells from `layout` in
    place, so the caller must have finished every other check on it."""
    intact, grounded = ring_return_paths(layout, top)
    if intact["package_nets"] or intact["grounded_specimen_contacts"]:
        raise ValueError(
            f"Oscillator return bypasses the pair-2 selector through substrate: {intact}"
        )
    with tempfile.TemporaryDirectory() as scratch:
        pickups = ring_pickups(layout, top, Path(scratch))
    remove_ring_isolation(layout, top)
    fault, _ = ring_return_paths(layout, top)
    if "VSS" not in fault["package_nets"] or fault[
        "grounded_specimen_contacts"
    ] != grounded:
        raise ValueError("The substrate trace missed the well-removal bypass")
    return {
        "substrate_paths": intact,
        "grounded_specimen_contacts_checked": len(grounded),
        "without_isolation_wells": fault,
        "bank_pickups": pickups,
    }


def placements(layout, top, routed, lef_dir):
    sizes = lef_sizes(sorted(lef_dir.glob("*.lef")))
    mask = {}
    for inst in top.each_inst():
        master = inst.cell.name
        if master.startswith("gf180mcu_fd_io__"):
            point = sizes[master].transformed(inst.trans).p1
        elif master.startswith("gf180mcu_fd_sc_mcu7t5v0__"):
            point = db.Point(inst.trans.disp.x, inst.trans.disp.y)
        elif master.startswith("dut_"):
            # A specimen view is placed by its origin. The oscillator bank's
            # drawing starts 0.35 µm east of it.
            point = db.Point(inst.trans.disp.x, inst.trans.disp.y)
        elif master == "cryo_char_ctrl" or master.startswith(("sw_bank_", "mim_")):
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


def receiver_bond(bonds, pad_clusters, plates):
    name = "bidir_PAD[2]"
    bond = bonds.get(name, [])
    if len(bond) != 1 or pad_clusters != set(bond):
        raise ValueError("The RO_READ package bond misses pad802.PAD")
    cluster = bond[0]
    for other, clusters in bonds.items():
        if other != name and cluster in clusters:
            raise ValueError(f"The RO_READ package bond is shorted to {other}")
    if cluster in plates:
        raise ValueError("The RO_READ package bond is shorted to a capacitor plate")
    return cluster


def fixed_signals(fixed, signal_groups):
    """Require each fixed net to be one conductor that no other net reaches."""
    fixed_clusters = {}
    for name in sorted(fixed):
        groups = signal_groups[name]
        if len(groups) != 1:
            raise ValueError(f"Open fixed carrier signal {name}")
        fixed_clusters[next(iter(groups))] = name
    for name, groups in signal_groups.items():
        for cluster in groups:
            owner = fixed_clusters.get(cluster)
            if owner is not None and owner != name:
                raise ValueError(f"Fixed carrier signal {owner} also reaches {name}")
    return len(fixed_clusters)


def ring_supplies(interface, signals, fixed, signal_groups):
    """Require the metered supply and the local return to be two conductors.

    Each joins one oscillator contact to its own force terminal of all eight
    oscillator addresses. Returns nothing until both are routed."""
    shift = interface["addressing"]["bank_shift"]
    codes = sorted(
        int(address)
        for entry in interface["codes"].values()
        if entry.get("class") == "ro"
        for address in entry.get("pins", {})
    )
    wires = {"ring_vro": ("vro", "F1"), "ring_vss": ("vss", "F2")}
    if not set(wires) & fixed:
        return None
    conductors = {}
    for name, (contact, force) in wires.items():
        expected = {(RING, contact)} | {
            (f"sw_bank_{code >> shift:02d}", f"{force}_{code}") for code in codes
        }
        if len(codes) != 8 or set(signals.get(name, ())) != expected:
            raise ValueError(f"Oscillator supply {name} misses a declared terminal")
        groups = signal_groups[name]
        if name not in fixed or len(groups) != 1:
            raise ValueError(f"Open oscillator supply {name}")
        conductors[name] = next(iter(groups))
    if len(set(conductors.values())) != len(wires):
        raise ValueError("The oscillator supply ring_vro is joined to its return ring_vss")
    return {
        "oscillator_addresses": codes,
        "terminals": {name: len(signals[name]) for name in sorted(wires)},
        "distinct_conductors": len(set(conductors.values())),
    }


def check_receiver_signal(name, nets, declared, bonds, other_receiver):
    if len(nets) != 1 or nets != declared:
        raise ValueError(f"Open or misconnected receiver signal {name}")
    for bond, clusters in bonds.items():
        if not nets.isdisjoint(clusters):
            raise ValueError(f"Receiver signal {name} is shorted to package bond {bond}")
    if nets & other_receiver:
        raise ValueError(f"Receiver signal {name} touches another receiver net")


def dut_owners(interface, bank_components, signals, grounded=()):
    """Check which selector contacts may share metal on a declared signal.

    A `grounded` contact is strapped to package VSS on purpose and was checked
    against that rail by the caller."""
    contacts = defaultdict(set)
    for (bank, pin), groups in bank_components.items():
        for net in groups:
            contacts[net].add(f"{bank}.{pin}")

    declared = {}
    for pins in signals.values():
        bank_pins = {
            f"{cell}.{pin}" for cell, pin in pins if (cell, pin) in bank_components
        }
        for terminal in bank_pins:
            declared[terminal] = bank_pins

    owners = {}
    bank_shift = interface["addressing"]["bank_shift"]
    for entry in interface["codes"].values():
        for address, pins in entry.get("pins", {}).items():
            bank = f"sw_bank_{int(address) >> bank_shift:02d}"
            for pin in pins:
                if (bank, pin) in grounded:
                    continue
                terminal = f"{bank}.{pin}"
                groups = bank_components.get((bank, pin), set())
                if len(groups) != 1:
                    raise ValueError(
                        f"DUT contact {terminal} has {len(groups)} components"
                    )
                (net,) = groups
                if entry.get("wiring") == "short":
                    # The short standard joins force and sense within each pair.
                    expected = {f"{bank}.{side}{pin[1:]}" for side in "FS"}
                    valid = contacts[net] == expected
                else:
                    # A partially routed signal may occupy several components.
                    expected = declared.get(terminal, {terminal})
                    valid = contacts[net] <= expected
                if not valid:
                    raise ValueError(
                        f"DUT contact {terminal} expects {', '.join(sorted(expected))} "
                        f"on its component, found {', '.join(sorted(contacts[net]))}"
                    )
                owners[net] = contacts[net]
    return owners


def trace(path, routed, lef_dir, interface=None):
    """Place and extract the saved carrier and trace its bonds, banks and every signal.

    Returns what `probe` reports on and what `isofet_readback.py` lists per terminal:
    the conductors each signal's declared terminals touch, as the metal draws them."""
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

    receiver = "ro_mode_inv" in placed
    bonds = defaultdict(list)
    for shape in top.shapes(layout.layer(81, 10)).each():
        if shape.is_text():
            text = shape.text
            if receiver or text.string in RAILS or text.string.startswith("analog_PAD["):
                bonds[text.string].append(component(81, db.Point(text.x, text.y)))
    ids = {
        name: values[0] for name, values in bonds.items()
        if (name in RAILS or name.startswith("analog_PAD[")) and len(set(values)) == 1
    }
    if interface is None:
        import earlier_selection

        interface = earlier_selection.interface() if earlier_selection.enabled() else bus_interface.load()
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

    entries = section(routed.read_text(), "NETS")
    fixed = {name for name, entry in entries.items() if "+ FIXED " in entry}
    signals = {
        name: re.findall(r"\( (\S+) (\S+) \)", entry.split(" + USE ")[0])
        for name, entry in entries.items()
    }
    duts = dut_owners(interface, bank_components, signals, diode_returns)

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
            if name == RING and pin == "vsub":
                rail = "VSS"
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
    if devices and (len(devices), terminals_checked, bias_contacts) != (11, 1287, 12):
        raise ValueError(
            f"Unexpected specimen interfaces: {len(devices)} banks, {terminals_checked} contacts, {bias_contacts} bias contacts"
        )
    connected = 0
    digital_owner = {}
    package_components = set(ids.values()) | plates
    incomplete = []
    signal_groups = {}
    for name, pins in signals.items():
        if len(pins) < 2:
            raise ValueError(f"Missing terminals on {name}")
        groups = set()
        for cell, pin in pins:
            inst = placed[cell]
            points = labels[inst.cell.name].get(pin)
            if not points:
                raise ValueError(f"Missing physical pin {cell}.{pin}")
            groups.update(component(layer, inst.trans * pt) for layer, pt in points)
        signal_groups[name] = groups.copy()
        if groups & package_components:
            raise ValueError(
                f"Signal {name} reaches a package analog bus, capacitor or supply"
            )
        # A specimen net ends on the selector contacts it declares.
        declared = {f"{cell}.{pin}" for cell, pin in pins}
        for net in groups:
            unexpected = duts.get(net, set()) - declared
            if unexpected:
                raise ValueError(
                    f"Signal {name} reaches DUT contact {', '.join(sorted(unexpected))}"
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
    return SimpleNamespace(
        layout=layout,
        placed=placed,
        labels=labels,
        component=component,
        receiver=receiver,
        bonds=bonds,
        ids=ids,
        interface=interface,
        fixed=fixed,
        signals=signals,
        entries=entries,
        plates=plates,
        signal_groups=signal_groups,
        connected=connected,
        incomplete=incomplete,
        power_count=power_count,
        buses=buses,
        analog_count=analog_count,
        devices=devices,
        terminals_checked=terminals_checked,
        bias_contacts=bias_contacts,
        diode_returns=diode_returns,
    )


def probe(path, routed, lef_dir, preview=False, interface=None):
    traced = trace(path, routed, lef_dir, interface)
    receiver, bonds, fixed, ids = traced.receiver, traced.bonds, traced.fixed, traced.ids
    placed, labels, component = traced.placed, traced.labels, traced.component
    interface, signals, entries = traced.interface, traced.signals, traced.entries
    plates, signal_groups = traced.plates, traced.signal_groups
    connected, incomplete, layout = traced.connected, traced.incomplete, traced.layout
    power_count, buses = traced.power_count, traced.buses
    analog_count, devices = traced.analog_count, traced.devices
    terminals_checked, bias_contacts = traced.terminals_checked, traced.bias_contacts
    diode_returns = traced.diode_returns
    if receiver:
        fixed_signals(fixed, signal_groups)

        def clusters(cell, pin):
            inst = placed[cell]
            return {
                component(n, inst.trans * pt) for n, pt in labels[inst.cell.name][pin]
            }

        checked = {
            "ro_read": [("pad802", "Y"), ("ro_mode_inv", "I"), ("dut_ro_bank", "read")],
            "ro_read_b": [("ro_mode_inv", "ZN"), ("dut_ro_bank", "read_b")],
        }
        static = {"IE": 1, "PD": 1, "OE": 0, "PU": 0, "A": 0, "CS": 0, "SL": 0}
        for pin, value in static.items():
            tie = f"tie_pad802_{pin}"
            master, output = ("tieh", "Z") if value else ("tiel", "ZN")
            if placed[tie].cell.name != "gf180mcu_fd_sc_mcu7t5v0__" + master:
                raise ValueError(f"Wrong physical tie for pad802.{pin}")
            checked[f"static_pad802_{pin}"] = [(tie, output), ("pad802", pin)]
        for cell in ["ro_mode_inv", *(f"tie_pad802_{p}" for p in static)]:
            for rail in RAILS:
                if clusters(cell, rail) != {ids[rail]}:
                    raise ValueError(f"Receiver standard cell {cell} misses {rail}")
        if not set(checked) <= fixed:
            raise ValueError("A receiver net is not fixed in the DEF")
        private = {receiver_bond(bonds, clusters("pad802", "PAD"), plates)}
        for name, terms in checked.items():
            nets = set().union(*(clusters(cell, pin) for cell, pin in terms))
            check_receiver_signal(name, nets, signal_groups.get(name), bonds, private)
            private.update(nets)
        for name, groups in signal_groups.items():
            if name not in checked and groups & private:
                raise ValueError(f"Receiver conductors unexpectedly reach {name}")
    supplies = ring_supplies(interface, signals, fixed, signal_groups)
    kelvin = {
        name
        for name in PORTS
        if any(kind in entries.get(name, "") for kind in ("+ FIXED ", "+ ROUTED "))
    }
    if kelvin:
        # The marker cut above separates the four terminals of each specimen.
        # The bank's uncut metal must still join them into one resistor.
        windows = verify_bank(layout, placed[BANK], lef_dir)
        sites = every_site(four_terminal_sites(kelvin, signal_groups))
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
    if receiver:
        report["receiver_mode"] = {
            "package_input": "bidir_PAD[2]",
            "pad": "pad802",
            "static_controls": static,
            "isolated_routed_nets": sorted(checked),
            "powered_standard_cells": 1 + len(static),
        }
    if supplies:
        report["oscillator_supply"] = supplies
    if kelvin:
        report["kelvin_meanders"] = {
            "intrinsic_four_terminal_conductors": len(CODES),
            "distinct_port_windows": windows.merged().count(),
            "independently_routed_ports": len(kelvin),
            "sites_with_four_separate_conductors": sites,
            "unrouted_sites": sorted(
                {code for name, code in PORTS.items() if name not in kelvin}
            ),
        }
    if devices:
        report["oscillator_return"] = ring_return(layout, layout.top_cell())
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
