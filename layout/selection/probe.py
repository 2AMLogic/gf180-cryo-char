"""Connectivity probe for the analog selection path (issue #90).

The probe takes a flat model of the path -- the labelled nets and the
switches between them -- and checks it against the bus interface:

* every connected address reaches its force bus and its sense bus from the
  DUT side of its force switch, each through exactly one switch of its own
  ("a separate branch"), and through nothing else;
* every populated bank reaches each global bus it uses through exactly one
  isolation switch;
* no net joins a force side to a sense side, anywhere. The one exception is
  the short calibration strap of code 511, which joins the DUT-side force
  and sense contacts on purpose; the open reference 510 must stay open;
* no reserved, dropped or cut address has a pin.

A model is `{"nets": [set of labels, ...], "switches": [{"a", "b", "control"}, ...]}`.
Labels that share a net are one physical node. `run` returns the violations;
an empty list is a pass. The switch-bank generators feed it the extracted
netlist. `reference_model` builds the path the contract itself describes;
the tests use it to show the probe accepts that path and rejects a shorted
branch. It is not layout evidence.
"""

import re

LABEL = re.compile(r"^(F|S)([1-4])(?:_B(\d{2})|_(\d{3}))?$")


def kind(label):
    """('bus'|'bank'|'dut', side, pair, bank-or-address) for a contract label, else None."""
    m = LABEL.match(label)
    if not m:
        return None
    side, pair, bank, address = m.groups()
    if bank is not None:
        return "bank", side, int(pair), int(bank)
    if address is not None:
        return "dut", side, int(pair), int(address)
    return "bus", side, int(pair), None


def components(nets):
    """Map each label to a representative label of its physical node."""
    parent = {}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    members = {}
    for net in nets:
        labels = sorted(net)
        for label in labels:
            parent.setdefault(label, label)
            members.setdefault(find(label), set()).add(label)
        for label in labels[1:]:
            root, other = find(labels[0]), find(label)
            if root != other:
                parent[other] = root
                members[root] |= members.pop(other)
    return {label: find(label) for label in parent}, members


def reference_model(interface):
    """The path the contract describes: one force switch per terminal, one
    sense switch per shared-contact terminal, one isolation switch per bus
    per populated bank, and the 511 straps."""
    shift = interface["addressing"]["bank_shift"]
    nets = [{bus["name"]} for bus in interface["buses"]]
    switches, banks = [], set()
    for entry in interface["codes"].values():
        if not entry.get("pins"):
            continue
        shared = interface["classes"][entry["class"]]["sense_contact"] == "shared"
        for address, pins in entry["pins"].items():
            bank = int(address) >> shift
            control = f"bank{bank:02d}_member{int(address) & 15:02d}"
            banks.add(bank)
            for pin in pins:
                _, side, pair, _ = kind(pin)
                nets.append({pin})
                switches.append({"a": pin, "b": f"{side}{pair}_B{bank:02d}", "control": control})
                if shared:
                    switches.append({"a": pin, "b": f"S{pair}_B{bank:02d}", "control": control})
            if entry.get("wiring") == "short":
                force = {pin[1]: pin for pin in pins if pin.startswith("F")}
                sense = {pin[1]: pin for pin in pins if pin.startswith("S")}
                nets.extend({force[pair], sense[pair]} for pair in force)
    for bank in sorted(banks):
        for name in ("F1", "S1", "F2", "S2", "F3", "S3", "F4", "S4"):
            nets.append({f"{name}_B{bank:02d}"})
            switches.append({"a": f"{name}_B{bank:02d}", "b": name, "control": f"bank{bank:02d}"})
    return {"nets": nets, "switches": switches}


def run(model, interface):
    node, members = components(model["nets"])
    violations = []

    edges, incident = {}, {}
    for switch in model["switches"]:
        a, b = switch["a"], switch["b"]
        if a not in node or b not in node:
            violations.append(f"dangling switch: {a} {b}")
            continue
        key = tuple(sorted((node[a], node[b])))
        edges[key] = edges.get(key, 0) + 1
        incident[node[a]] = incident.get(node[a], 0) + 1
        incident[node[b]] = incident.get(node[b], 0) + 1

    def between(x, y):
        return edges.get(tuple(sorted((x, y))), 0)

    def labels(x):
        return sorted(members[x])

    shift = interface["addressing"]["bank_shift"]
    connected = {int(a): pins for entry in interface["codes"].values() for a, pins in entry.get("pins", {}).items()}
    entry_of = {int(a): entry for entry in interface["codes"].values() for a in entry.get("pins", {})}

    for label in sorted(node):
        info = kind(label)
        if info and info[0] == "dut" and label not in connected.get(info[3], ()):
            violations.append(f"pin {label} is not in the interface: address {info[3]} is not connected on that bus")

    for _x, group in sorted(members.items()):
        kinds = {label: kind(label) for label in group}
        sides = {k[1] for k in kinds.values() if k}
        if sides != {"F", "S"}:
            continue
        duts = [k for k in kinds.values() if k and k[0] == "dut"]
        strap = (len(duts) == 2 and len(duts) == len(kinds)
                 and {k[3] for k in duts} == {511} and len({k[2] for k in duts}) == 1)
        if not strap:
            violations.append(f"force/sense short: {' '.join(sorted(group))}")

    for address, pins in sorted(connected.items()):
        entry = entry_of[address]
        strap = entry.get("wiring") == "short"
        shared = interface["classes"][entry["class"]]["sense_contact"] == "shared"
        bank = address >> shift
        for pin in pins:
            if pin not in node:
                violations.append(f"{pin}: declared by the interface but absent from the model")
                continue
            _, side, pair, _ = kind(pin)
            force, sense = node.get(f"F{pair}_B{bank:02d}"), node.get(f"S{pair}_B{bank:02d}")
            if force is None or sense is None:
                violations.append(f"{pin}: bank {bank:02d} has no F{pair}/S{pair} local bus")
                continue
            target = force if side == "F" else sense
            if node[pin] == target or between(node[pin], target) != 1:
                violations.append(f"{pin}: {side.lower()} branch must be exactly one switch to {side}{pair}_B{bank:02d}")
            expected = 2 if (side == "F" and shared) or strap else 1
            if incident.get(node[pin], 0) != expected:
                violations.append(f"{pin}: carries {incident.get(node[pin], 0)} switches, expected {expected}")
            if side == "F" and shared and between(node[pin], sense) != 1:
                violations.append(f"{pin}: sense branch must leave the DUT side through exactly one switch to S{pair}_B{bank:02d}")

    for code, wiring in ((510, "open"), (511, "short")):
        for pair in (1, 2):
            f, s = node.get(f"F{pair}_{code:03d}"), node.get(f"S{pair}_{code:03d}")
            if f is not None and s is not None and (f == s) != (wiring == "short"):
                violations.append(f"{wiring} calibration {code}: F{pair} and S{pair} are {'joined' if f == s else 'separate'}")

    used = {}
    for address, pins in connected.items():
        for pin in pins:
            _, side, pair, _ = kind(pin)
            used.setdefault(address >> shift, set()).add(f"{side}{pair}")
    for bank in sorted(used):
        for name in sorted(used[bank]):
            local, globe = node.get(f"{name}_B{bank:02d}"), node.get(name)
            if local is None or globe is None:
                violations.append(f"bank {bank:02d}: missing {name}_B{bank:02d} or {name}")
            elif local == globe or between(local, globe) != 1:
                violations.append(f"bank {bank:02d}: {name} must be reached through exactly one isolation switch")

    # The only switch allowed between two bus-level nodes is the isolation
    # switch from a bank's local bus to the global bus of the same name.
    for a, b in sorted(edges):
        ka = next((kind(label) for label in labels(a) if kind(label) and kind(label)[0] != "dut"), None)
        kb = next((kind(label) for label in labels(b) if kind(label) and kind(label)[0] != "dut"), None)
        if ka and kb and not ((ka[1], ka[2]) == (kb[1], kb[2]) and {ka[0], kb[0]} == {"bank", "bus"}):
            violations.append(f"switch joins {' '.join(labels(a))} to {' '.join(labels(b))}")

    return violations
