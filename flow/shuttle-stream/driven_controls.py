"""The controller and the die wiring that drive the selector controls of the Kelvin bench.

`check_ring_return.py` closes the extracted selector masters with ideal levels and
`check_ring_controls.py` names the routed enable nets behind those levels. This module
turns the as-built controller netlist, its macro SPEF, the decoder stage's OpenRCX
extraction and the gate loads of every other selector those nets reach into SPICE
cards, so a bench can drive the two masters from the controller's own output stages.
"""

from pathlib import Path
import re

from check_ring_return import cut
from layout import klt
from ring_codes import CODES

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ASBUILT = ROOT / "flow/readout/cryo_char_ctrl.asbuilt.v"
MACRO_SPEF = ROOT / "flow/readout/cryo_char_ctrl.spef"
DIE_SPEF = HERE / "isolated-ring/driven-controls.spef.gz"
LIBRARY = "gf180mcu_fd_sc_mcu7t5v0"
CONTROLLER = "ctrl"
RAILS = {"VDD": "vc", "VNW": "vc", "VPW": "0", "VSS": "0"}
BANKS = sorted({code // 16 for code in CODES})
MASTERS = tuple(f"sw_bank_{bank}" for bank in BANKS)
CONTROL_NETS = sorted(
    [*(f"member_enable{bar}[{m}]" for bar in ("", "_b") for m in range(16)),
     *(f"bank_enable{bar}[{bank}]" for bank in BANKS for bar in ("", "_b"))]
)
BLOCK = re.compile(r"^\*D_NET \*(\d+) ([^\n]+)\n(.*?)^\*END$", re.M | re.S)
TERMINAL = re.compile(r"(?m)^\*I \*(\d+):(\S+) ")


def canon(name):
    """A net name without the escaping of Verilog, DEF or SPEF."""
    return name.replace("\\", "").replace(" ", "")


def safe(name):
    return re.sub(r"\W", "_", name)


def port_node(net):
    """The bench node of one controller port net."""
    bus = re.fullmatch(r"(\w+?)(_b)?\[(\d+)\]", net)
    if not bus:
        return net
    prefix = {"bank_enable": "be", "member_enable": "me", "ring_enable": "re",
              "ro_clk": "roc", "addr": "a"}[bus[1]]
    return prefix + (bus[2] or "").replace("_", "") + (f"{int(bus[3]):02d}" if bus[1] == "member_enable" else bus[3])


def subckt_pins(text, name):
    """The port list of one sub circuit of a SPICE library."""
    return re.search(rf"(?im)^\.subckt {re.escape(name)} (.+)$", re.sub(r"\n\+\s*", " ", text))[1].split()


def asbuilt(text):
    """The ports and the cell instances of a structural Verilog module. A bus is one port per bit."""
    ports = []
    for kind, low, high, name in re.findall(r"(?m)^\s*(input|output)\s+(?:\[(\d+):(\d+)\])?\s*(\w+)\s*;", text):
        bits = (int(low), int(high)) if low else (0, 0)
        ports += [(kind, f"{name}[{bit}]" if low else name) for bit in range(min(bits), max(bits) + 1)]
    body = text[text.index(");") + 2:text.rindex("endmodule")]
    instances = []
    for cell, name, connections in re.findall(r"(?ms)^\s*(\w+)\s+(\\\S+ |\w+)\s*\((.*?)\);", body):
        pins = {pin: canon(net) for pin, net in re.findall(r"\.(\w+)\(\s*(.*?)\s*\)", connections)}
        instances.append((cell, canon(name), pins))
    return ports, instances


def controller(pdk, *, verilog=ASBUILT, spef=MACRO_SPEF):
    """The controller's cells over the GF180D transistor models, and its wiring as lumped capacitance.

    The macro SPEF describes the routing inside the controller, one lumped capacitance
    per net. The wires from its ports to the selectors are the decoder stage's."""
    ports, instances = asbuilt(verilog.read_text())
    library = (pdk / "libs.ref" / LIBRARY / "spice" / (LIBRARY + ".spice")).read_text()
    order = {cell: subckt_pins(library, cell) for cell in sorted({c for c, _, _ in instances})}
    nets = sorted({net for _, _, pins in instances for net in pins.values()} | {canon(p) for _, p in ports})
    nodes = {net: f"c{i}" for i, net in enumerate(nets)}
    nodes.update({canon(name): port_node(canon(name)) for _, name in ports})
    caps = {canon(m[1]): float(m[2]) for m in re.finditer(r"^\*D_NET (\S+) (\S+)$", spef.read_text(), re.M)}
    missing = [net for net in nets if net not in caps]
    if missing:
        raise ValueError(f"The controller SPEF has no capacitance for {missing}")
    cards = []
    for i, (cell, name, pins) in enumerate(instances):
        cards.append("Xc%d %s %s" % (i, " ".join(
            RAILS[p] if p in RAILS else nodes[pins[p]] if p in pins else f"nc{i}_{p}"
            for p in order[cell]), cell))
    cards += [f"Cc{i} {nodes[net]} 0 {caps[net]}f" for i, net in enumerate(nets) if net not in ("VDD", "VSS")]
    return {"cards": cards, "nodes": nodes, "instances": len(instances), "cells": len(order),
            "nets": len(nets),
            "wiring_capacitance_ff": sum(caps[n] for n in nets if n not in ("VDD", "VSS"))}


def name_map(text):
    mapping = re.search(r"^\*NAME_MAP\n(.*?)\n\n", text, re.M | re.S)[1]
    pairs = [(int(index), canon(name)) for index, name in re.findall(r"^\*(\d+) (\S+)$", mapping, re.M)]
    return dict(pairs), {name: index for index, name in pairs}


def die_rc(text, nets, alias):
    """The RC cards of the named nets of an OpenRCX SPEF, and the node of each of their terminals.

    `alias` names the deck node of a terminal the bench models itself, by `(instance, pin)`;
    every other terminal keeps a node of its own. A coupling capacitor to a net outside
    `nets` is added to ground at its node here, and a terminal is returned with its net."""
    if "*C_UNIT 1 PF\n" not in text or "*R_UNIT 1 OHM\n" not in text:
        raise ValueError("Expected nominal OpenRCX pF and ohm units")
    names, by_name = name_map(text)
    blocks = {int(m[1]): m for m in BLOCK.finditer(text)}
    wanted = {}
    for net in nets:
        if net not in by_name or by_name[net] not in blocks:
            raise ValueError(f"The die extraction has no {net} net")
        wanted[by_name[net]] = net
    owner = {(int(index), canon(pin)): net_index for net_index, m in blocks.items()
             for index, pin in TERMINAL.findall(m[3].split("*CONN\n")[1].split("*CAP\n")[0])}

    def node(token):
        """The deck node of a SPEF node, and whether the bench holds it."""
        index, key = token[1:].split(":")
        index = int(index)
        if index in blocks:
            return f"n{index}_{key}", index in wanted
        terminal = (names[index], canon(key))
        if owner.get((index, terminal[1])) in wanted:
            return alias.get(terminal, f"t{index}_{safe(terminal[1])}"), True
        return f"t{index}_{safe(terminal[1])}", False

    cards, terminals, folded, couplings, report = [], {}, {}, {}, {}
    for index, net in wanted.items():
        total, block = blocks[index][2], blocks[index][3]
        capacitance, resistance = block.split("*CONN\n")[1].split("*CAP\n")[1].split("*RES\n")
        for instance, pin in TERMINAL.findall(block):
            terminals[names[int(instance)], canon(pin)] = (node(f"*{instance}:{pin}")[0], net)
        segments = len(resistance.splitlines())
        for line in resistance.splitlines():
            ordinal, start, end, ohms = line.split()
            a, b = node(start), node(end)
            if not (a[1] and b[1]):
                raise ValueError(f"A resistance of {net} leaves the bench at {start} or {end}")
            cards.append(f"Rw{index}_{ordinal} {a[0]} {b[0]} {ohms}")
        ground = kept = elsewhere = 0
        for line in capacitance.splitlines():
            parts = line.split()
            if not float(parts[-1]):
                continue
            if len(parts) == 3:
                cards.append(f"Cw{index}_{parts[0]} {node(parts[1])[0]} 0 {parts[2]}p")
                ground += 1
                continue
            a, b = node(parts[1]), node(parts[2])
            if a[1] and b[1]:
                key = tuple(sorted((a[0], b[0])))
                if couplings.setdefault(key, parts[3]) != parts[3]:
                    raise ValueError(f"Inconsistent mutual capacitance for {key}")
                kept += 1
            else:
                here = a if a[1] else b
                folded[here[0]] = folded.get(here[0], 0.0) + float(parts[-1])
                elsewhere += 1
        report[net] = {"index": index, "capacitance_pf": float(total), "resistance_segments": segments,
                       "ground_capacitances": ground, "couplings_kept": kept,
                       "couplings_to_other_nets": elsewhere}
    cards += [f"Cw_c{i} {a} {b} {v}p" for i, ((a, b), v) in enumerate(sorted(couplings.items()))]
    cards += [f"Cw_f{i} {n} 0 {v:.12g}p" for i, (n, v) in enumerate(sorted(folded.items())) if v]
    return {"cards": cards, "terminals": terminals, "nets": report}


def gate_loads(layout, work, pdk, terminals):
    """The gate of every transmission-gate transistor the other selector masters hang on the control nets.

    Each master is cut from the stream and extracted. A transistor whose gate is a
    control pin becomes a card with its channel terminals at the bench's `chan` node, so
    the gate keeps the capacitance of its own size and model."""
    others = sorted({inst for inst, _ in terminals if inst.startswith("sw_bank_") and inst not in MASTERS})
    cards, counts = [], {}
    for name in others:
        path = cut(layout, name, work / (name + ".gds"))
        klt.extract(path, name, work / (name + ".spi"), pdk=pdk)
        text = re.sub(r"\n\+\s*", " ", (work / (name + ".spi")).read_text())
        for line in text.splitlines():
            if line.startswith("X"):
                drain, gate, source, body, model, *params = line.split()[1:]
                if (name, gate) not in terminals:
                    continue
                if body not in ("vdd", "vss"):
                    raise ValueError(f"Unexpected body {body} on a gate of {name}")
                node, net = terminals[name, gate]
                cards.append(f"Xgl{len(cards)} chan {node} chan {'vc' if body == 'vdd' else '0'} "
                             f"{model} {' '.join(params)}")
                counts[net] = counts.get(net, 0) + 1
    return {"cards": cards, "masters": others, "gates": counts}


def reduce_spef(full, nets):
    """The header, the name map and the named nets of an OpenRCX SPEF, verbatim."""
    _, by_name = name_map(full)
    blocks = {int(m[1]): m[0] for m in BLOCK.finditer(full)}
    missing = [net for net in nets if by_name.get(net) not in blocks]
    if missing:
        raise ValueError(f"The OpenRCX SPEF has no {missing}")
    return full[:full.index("*D_NET")] + "".join(blocks[by_name[net]] + "\n\n" for net in nets)
