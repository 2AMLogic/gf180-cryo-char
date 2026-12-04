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
from kelvin_probe import BANK, PORTS, carrier_metals, verify_bank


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


def probe(path, routed, lef_dir, preview=False):
    signals = section(routed.read_text(), "NETS")
    routed_meanders = {
        name for name in PORTS if name in signals and
        any(kind in signals[name] for kind in ("+ FIXED ", "+ ROUTED "))
    }
    native = probe_view(path, routed, lef_dir, preview, signals, bool(routed_meanders), False)
    if routed_meanders:
        ports = probe_view(path, routed, lef_dir, preview, signals, True, True)
        if native != ports:
            raise ValueError("Meander port-only and complete-metal connectivity disagree")
        native["kelvin_meanders"] = {
            "intrinsic_four_terminal_conductors": 12,
            "distinct_port_windows": 48,
            "independently_routed_ports": len(routed_meanders),
        }
    return native


def probe_view(path, routed, lef_dir, preview, signals, kelvin, port_view):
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
    graph = db.LayoutToNetlist("carrier", layout.dbu)
    ports = verify_bank(layout, placed[BANK], lef_dir) if kelvin else None
    metal = carrier_metals(layout, top, ports if port_view else None)

    def group_name(name):
        return PORTS.get(name, name) if kelvin and not port_view else name

    # In gf180mcuD (5LM, MIM option B), the foundry general_connections.lvs
    # joins adjacent routing metals through *_n_cap. Cuts over FUSEtop connect
    # the capacitor electrode. Treating them as ordinary vias shorts its plates.
    fuse = db.Region(top.begin_shapes_rec(layout.layer(75, 0))).merged()
    for cut in (38, 40, 41):
        metal[cut] -= fuse
    for n, layer in metal.items():
        graph.register(layer, str(n))
        graph.connect(layer)
    for below, above in zip(LAYERS, LAYERS[1:]):
        graph.connect(metal[below], metal[above])
    graph.extract_netlist()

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
    buses = {
        b["name"]: ids[f"analog_PAD[{b['analog_pad']}]"]
        for b in bus_interface.load()["buses"]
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
    bank_points = {}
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
        bank_points[name, pin] = actual
    if (power_count, analog_count) != (87, 184) or fixed_faults:
        raise ValueError(
            f"Bank interface has {power_count} supply, {analog_count} analog contacts, faults {fixed_faults[:20]}"
        )
    plates = []
    caps = json.loads(route.MIM_ABSTRACT.read_text())["macros"]
    for macro in caps.values():
        code = macro["code"]
        base = placed[f"spec_{code}"].bbox().p1
        for pair in ("1", "2"):
            net = bank_points["sw_bank_28", f"F{pair}_{code}"]
            for role in ("F", "S"):
                box = db.Box(*macro["pins"][role + pair]["rect_nm"]).moved(
                    base.x, base.y
                )
                if component(81 if pair == "1" else 42, box.center()) != net:
                    raise ValueError(f"Capacitor {code} misses {role}{pair}")
            plates.append(net)
    if len(set(plates)) != 8 or set(plates) & set(ids.values()):
        raise ValueError(
            "Capacitor plates are not isolated from one another and the package buses"
        )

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
    vsub = "( dut_ro_bank vsub )" in section(routed.read_text(), "SPECIALNETS").get("VSS", "")
    if vsub != ("vsub" in labels.get("dut_ro_bank", {})):
        raise ValueError("Oscillator guard terminal differs between saved mask and VSS declaration")
    terminals_checked = bias_contacts = 0
    for name in sorted(devices):
        inst = placed[name]
        for pin, points in labels[inst.cell.name].items():
            nets = {component(n, inst.trans * pt) for n, pt in points}
            rail = "VDD" if pin == "vprog" else pin
            if name == "dut_ro_bank" and pin == "vsub":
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
    if devices:
        # The earlier placement used the 36-pin meander bank. Cross-check the
        # mask revision against the declared routes before accepting either view.
        restored = {
            f"{bus}_{code}"
            for code in (468, 474, 481)
            for bus in ("F1", "F2", "S1", "S2")
        }
        populated = restored.intersection(labels["dut_meander_via_bank"])
        if populated != restored.intersection(signals) or (
            populated and populated != restored
        ):
            raise ValueError(
                "MetalTop specimen contacts differ between the full bank and router input"
            )
        if (len(devices), terminals_checked, bias_contacts) != (
            11,
            1274 + len(populated) + int(vsub),
            11 + int(vsub),
        ):
            raise ValueError(
                f"Unexpected specimen interfaces: {len(devices)} banks, {terminals_checked} contacts, {bias_contacts} bias contacts"
            )
    if vsub and not {"ring_vss", "ring_vro"} <= signals.keys():
        raise ValueError("Missing oscillator measurement conductors")
    connected = 0
    digital = {}
    incomplete = []
    receiver = "ro_mode_inv" in placed
    signal_groups = {}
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
        if vsub and name in ("ring_vss", "ring_vro"):
            terminal, pair = ("vss", 2) if name == "ring_vss" else ("vro", 1)
            codes = (482, 483, 484, 487, 994, 995, 996, 999)
            expected = {("dut_ro_bank", terminal)} | {
                (f"sw_bank_{code // 16}", f"F{pair}_{code}") for code in codes
            }
            if len(pins) != len(expected) or set(pins) != expected or len(groups) != 1:
                raise ValueError(f"Incomplete oscillator measurement conductor {name}")
        if receiver:
            signal_groups[name] = groups.copy()
        if groups & (set(plates) | set(ids.values())):
            raise ValueError(
                f"Signal {name} reaches a package analog bus, capacitor or supply"
            )
        if len(groups) == 1:
            one = groups.pop()
            owner = digital.setdefault(one, name)
            if group_name(owner) != group_name(name):
                raise ValueError(f"Signal {name} is joined to {owner}")
            connected += 1
        else:
            incomplete.append(name)
    if receiver:
        fixed = {name for name, entry in signals.items() if "+ FIXED " in entry}
        fixed_clusters = {}
        for name in sorted(fixed):
            groups = signal_groups[name]
            if len(groups) != 1:
                raise ValueError(f"Open fixed carrier signal {name}")
            fixed_clusters[next(iter(groups))] = name
        for name, groups in signal_groups.items():
            for cluster in groups:
                owner = fixed_clusters.get(cluster)
                if owner is not None and group_name(owner) != group_name(name):
                    raise ValueError(f"Fixed carrier signal {owner} also reaches {name}")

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
        bond = [
            component(81, db.Point(s.text.x, s.text.y))
            for s in top.shapes(layout.layer(81, 10)).each()
            if s.is_text() and s.text.string == "bidir_PAD[2]"
        ]
        if len(bond) != 1 or clusters("pad802", "PAD") != set(bond):
            raise ValueError("The RO_READ package bond misses pad802.PAD")
        private = set()
        for name, terms in checked.items():
            nets = set().union(*(clusters(cell, pin) for cell, pin in terms))
            if len(nets) != 1 or nets != signal_groups.get(name):
                raise ValueError(f"Open or misconnected receiver signal {name}")
            if nets & (set(bond) | private):
                raise ValueError(
                    f"Receiver signal {name} touches another receiver net or PAD"
                )
            private.update(nets)
        for name, groups in signal_groups.items():
            if name not in checked and groups & (set(bond) | private):
                raise ValueError(f"Receiver conductors unexpectedly reach {name}")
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
    if devices:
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
