"""The ``chip_top`` reference netlist, generated from what placed the layout.

The die-level LVS (issue #91) compares the routed die against a top-level
SPICE netlist in which every placed cell is a black box and only the wiring
between cells is described. The macro internals are verified by their own
LVS records; what this netlist claims is which pin of which placed cell each
net reaches, and that is read from the sources that placed and routed the
die, never hand-edited:

* the routed DEF the stream was assembled from (``flow/shuttle-stream/
  assemble.py`` reads its ``COMPONENTS`` for the placements): its ``NETS``
  and ``SPECIALNETS`` are the signal and core-supply wiring;
* the foundry shuttle's supply pairing, ``DVDD`` on ``VDD`` and ``DVSS`` on
  ``VSS`` (``spec/die-plan.md``; ``flow/padframe-power/connect.py`` draws the
  108 straps that make it so), which the DEF carries only as geometry;
* the GDS itself, for each cell's pin list and for the package terminals:
  klt resolves an abstract cell's pins from the in-cell labels on the deck's
  label layers, one pin per distinct text, so the generator reads the same
  labels (``pins``). A package terminal's DEF instance is named by the
  stream assembler's own rule: a pad's DEF position is the lower left of its
  LEF box, transformed and doubled, which for a rotated or mirrored pad is
  not the cell's GDS origin (``place_terminals``).

Two steps, so the heavy read happens once and the result is reviewable::

    python3 -m layout.netlist pins GDS --out pins.json
    python3 -m layout.netlist emit DEF --pins pins.json --out chip_top.spice

``emit`` is deterministic: instances and pins are sorted, nets keep their DEF
names, and a pin nothing connects gets a net of its own. Three fault controls
produce the negative-control netlist the job also compares: ``--break
INST.PIN`` leaves one pin off its net (an open), ``--short A,B`` joins two
nets, and ``--unpair PIN`` gives a paired supply pin a net of its own.

A pad-free block (``layout/block/``, issue #405) has no package terminals: its
top-level labels are its boundary pins, and the DEF declares each as a ``( PIN
name )`` entry on the net it belongs to. ``pins --boundary-pins`` records the
labels as the block's boundary instead of resolving terminals, ``emit`` refuses
a DEF whose ports are not exactly those labels, and the reference's top takes
the name the pins document records (``--top``, ``chip_top`` by default).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

if __name__ == "__main__" and not __package__:
    # Direct file invocation puts layout/ on sys.path. Add its parent for package imports.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from layout.carrier import ORIENT, SUPPLY_PAIRS
from layout.records import sha256_file as _digest

TOP = "chip_top"
# The gf180mcu deck's conductor label purposes: Metal1 .. Metal5 pin text.
# The well label (21/10, NWELL) is left out on purpose: with every cell a
# black box, a well tie's body pin has no net on either side of the compare
# (substrate continuity through taps is not modelled in abstract mode), and
# the layout request turns that purpose off with ``label_layers``.
LABEL_LAYERS = ((34, 10), (36, 10), (42, 10), (46, 10), (81, 10))
# Where the padring names the package terminals, and the bondpad metal the
# names sit on.
TERMINAL_LAYER = (81, 10)
TERMINAL_METAL = (81, 0)
# The Kelvin LEF exposes two accesses per physical capacitor plate.
KELVIN_PLATES = {"F1": "top", "S1": "top", "F2": "bot", "S2": "bot"}
SCHEMA_PINS = "gf180-cryo-char.layout.die-pins/1"

_COMPONENT = re.compile(
    r"^\s*- (\S+) (\S+) \+ (?:FIXED|PLACED) \( (-?\d+) (-?\d+) \) (\w+)", re.M
)
_PIN = re.compile(r"\(\s*(\S+)\s+(\S+)\s*\)")


class NetlistError(RuntimeError):
    """The generator cannot describe the die; nothing was written."""


def read_def(text: str) -> dict:
    """``COMPONENTS``, ``NETS`` and ``SPECIALNETS`` of a routed DEF.

    Returns ``{"components": {instance: master}, "positions": {instance:
    (x, y)}, "orientations": {instance: orient}, "nets": {name: [(instance,
    pin), ...]}, "wildcards": {name: [pin, ...]}, "ports": [name, ...]}``; a
    ``( * PIN )`` entry goes to ``wildcards`` and a ``( PIN name )`` entry, a
    top-level port, to ``ports`` (once, in file order). Only the connection
    lists and the placements are read; the routing itself is the layout's
    business.
    """

    def section(name: str) -> tuple[int, str]:
        match = re.search(rf"^{name} (\d+) ;\n(.*?)^END {name}", text, re.M | re.S)
        if match is None:
            raise NetlistError(f"the DEF has no {name} section")
        return int(match.group(1)), match.group(2)

    declared, components_body = section("COMPONENTS")
    placed = {
        instance: (master, int(x), int(y), orient)
        for instance, master, x, y, orient in _COMPONENT.findall(components_body)
    }
    if not placed:
        raise NetlistError("the DEF places no component")
    if len(placed) != declared:
        raise NetlistError(
            f"the DEF declares {declared} components, read {len(placed)}"
        )
    components = {instance: master for instance, (master, _, _, _) in placed.items()}
    positions = {instance: (x, y) for instance, (_, x, y, _) in placed.items()}
    orientations = {instance: orient for instance, (_, _, _, orient) in placed.items()}
    nets: dict[str, list[tuple[str, str]]] = {}
    wildcards: dict[str, list[str]] = {}
    ports: list[str] = []
    for name in ("NETS", "SPECIALNETS"):
        _, body_section = section(name)
        for entry in re.finditer(
            r"^\s*- (\S+) (.*?)(?=^\s*- |^\s*\+ |\Z)", body_section, re.M | re.S
        ):
            net, body = entry.group(1), entry.group(2)
            connections = _PIN.findall(body)
            if not connections:
                raise NetlistError(f"net {net} names no pin")
            for instance, pin in connections:
                if instance == "PIN":
                    if pin != net:
                        raise NetlistError(f"net {net} declares the port {pin}, not its own name")
                    if pin not in ports:
                        ports.append(pin)
                elif instance == "*":
                    wildcards.setdefault(net, []).append(pin)
                else:
                    if instance not in components:
                        raise NetlistError(
                            f"net {net} names {instance}, which the DEF does not place"
                        )
                    nets.setdefault(net, []).append((instance, pin))
    return {
        "components": components,
        "positions": positions,
        "orientations": orientations,
        "nets": nets,
        "wildcards": wildcards,
        "ports": ports,
    }


def gds_master(master: str, pins: dict) -> str:
    """The GDS cell a DEF master names.

    The DEF carries the LEF abstract's name; the stream places the GDS cell.
    They are the same name except for the Kelvin MIMs, whose abstract
    ``mim_45N_kelvin`` names the ``mim_45N`` cell (assemble.py accepts
    exactly these two spellings).
    """
    if master in pins:
        return master
    if master.endswith("_kelvin") and master[: -len("_kelvin")] in pins:
        return master[: -len("_kelvin")]
    raise NetlistError(f"the DEF places a {master}, which the GDS does not hold")


def connections(defn: dict, pins: dict) -> dict[tuple[str, str], str]:
    """``(instance, pin) -> net`` for every connected pin of every placed cell.

    A DEF net wins; then a wildcard; then the supply pairing. A pin nothing
    names is absent, and ``emit`` gives it a net of its own.
    """
    where: dict[tuple[str, str], str] = {}
    for net, lst in defn["nets"].items():
        for instance, pin in lst:
            master = defn["components"][instance]
            if master.startswith("mim_") and master.endswith("_kelvin") and pin in KELVIN_PLATES:
                exposed = pins[gds_master(master, pins)]
                if pin not in exposed:
                    pin = KELVIN_PLATES[pin]
                    if pin not in exposed:
                        raise NetlistError(f"Kelvin capacitor {instance} has no {pin} plate in the GDS")
            existing = where.setdefault((instance, pin), net)
            if existing != net:
                raise NetlistError(f"{instance}.{pin} is assigned to both {existing} and {net}")
    for net, lst in defn["wildcards"].items():
        for pin in lst:
            for instance, master in defn["components"].items():
                if pin in pins.get(gds_master(master, pins), ()):
                    where.setdefault((instance, pin), net)
    for paired, core in SUPPLY_PAIRS.items():
        for instance, master in defn["components"].items():
            if paired in pins.get(gds_master(master, pins), ()):
                where.setdefault((instance, paired), core)
    return where


def class_offset(defn: dict, instances: list[dict], master: str, rot: str) -> tuple[int, int]:
    """The DEF offset, in DEF units, of every GDS instance of ``master`` whose
    transform is ``rot`` from its DEF position.

    ``assemble.py`` transferred the frame's pads as they stood and accepted
    them against the routed floorplan at the lower left of each pad's LEF box,
    transformed and doubled: a rotation or mirror moves that corner off the
    cell's GDS origin (an ``r90`` 350 um pad sits 350 um off). The LEF box is
    in neither the GDS nor the DEF, but every instance of one master and one
    transform shares the one offset, so it is recovered here: the only
    translation that puts the whole GDS class on the DEF instances of that
    master and orientation. None, or more than one, is a DEF and a GDS that do
    not describe one placement.
    """
    orient = ORIENT.get(rot)
    if orient is None:
        raise NetlistError(f"unknown transform {rot!r} on a {master}")
    gds = sorted(
        (2 * i["origin"][0], 2 * i["origin"][1])
        for i in instances
        if i["master"] == master and i["rot"] == rot
    )
    on_def = sorted(
        defn["positions"][instance]
        for instance, m in defn["components"].items()
        if m == master and defn["orientations"][instance] == orient
    )
    if len(gds) != len(on_def) or not gds:
        raise NetlistError(
            f"{master} instances lying {orient}: {len(gds)} in the GDS and "
            f"{len(on_def)} in the DEF"
        )
    first = gds[0]
    good = {
        (d[0] - first[0], d[1] - first[1])
        for d in on_def
        if sorted((g[0] + d[0] - first[0], g[1] + d[1] - first[1]) for g in gds) == on_def
    }
    if len(good) != 1:
        raise NetlistError(
            f"the {master} instances lying {orient} land on the DEF {len(good)} ways"
        )
    return good.pop()


def place_terminals(defn: dict, terminals: list[dict], instances: list[dict]) -> list[dict]:
    """Name the DEF instance each package terminal sits on.

    ``instances`` is every labelled instance ``pins`` found on top (master,
    transform code, GDS origin). A terminal's pad is placed by
    :func:`class_offset`, the stream assembler's rule, and must land on
    exactly one DEF instance of its master and orientation.
    """
    if not instances:
        raise NetlistError(
            "pins.json predates placed instances: run layout.netlist pins again"
        )
    placed = []
    offsets: dict[tuple[str, str], tuple[int, int]] = {}
    for terminal in terminals:
        master, rot = terminal["master"], terminal["rot"]
        if (master, rot) not in offsets:
            offsets[master, rot] = class_offset(defn, instances, master, rot)
        x, y = terminal["origin"]
        cx, cy = offsets[master, rot]
        at = (2 * x + cx, 2 * y + cy)
        hits = [
            instance
            for instance, m in defn["components"].items()
            if m == master and defn["positions"][instance] == at
        ]
        if len(hits) != 1:
            raise NetlistError(
                f"terminal {terminal['name']} sits on a {master} at "
                f"({x}, {y}) nm, which matches {len(hits)} placed instances"
            )
        placed.append({**terminal, "instance": hits[0]})
    return placed


def emit(
    defn: dict,
    pins: dict,
    terminals: list[dict],
    *,
    break_pin: tuple[str, str] | None = None,
    short: tuple[str, str] | None = None,
    unpair: str | None = None,
    ports: list[str] | None = None,
    top: str = TOP,
    joined: dict[str, list[list[str]]] | None = None,
) -> str:
    """The reference SPICE for the top cell ``top`` names.

    ``pins`` maps a master to its pin list (the order of every ``X`` call);
    ``terminals`` are the package terminals, each with its DEF ``instance``
    and the ``pin`` of that instance the terminal sits on. ``ports`` are the
    DEF's own ``( PIN name )`` entries, the boundary pins of a pad-free block;
    they default to the ones ``read_def`` found. ``joined`` maps a master to
    the groups of its pins that one conductor inside it carries
    (:func:`shared_pins`): every pin of a group is on the net the DEF gives
    any of them, or on one net of the group's own.
    """
    masters = {
        instance: gds_master(master, pins)
        for instance, master in defn["components"].items()
    }
    where = connections(defn, pins)
    group_of: dict[tuple[str, str], int] = {}
    for master, groups in (joined or {}).items():
        for index, group in enumerate(groups):
            for pin in group:
                if pin not in pins.get(master, ()):
                    raise NetlistError(f"{master} joins {pin}, which it does not expose")
                group_of[master, pin] = index
    own_group_nets: dict[tuple[str, int], str] = {}
    joined_pins = 0
    protected_nets = set(defn.get("ports", []) if ports is None else ports) | {
        t["name"] for t in terminals
    }
    for instance, master in masters.items():
        for group in sorted({group_of[master, pin] for pin in pins[master] if (master, pin) in group_of}):
            members = [pin for pin in pins[master] if group_of.get((master, pin)) == group]
            nets = sorted({where[instance, pin] for pin in members if (instance, pin) in where})
            if len([n for n in nets if n in protected_nets]) > 1:
                raise NetlistError(
                    f"{instance}: boundary/terminal nets {' and '.join(nets)} meet inside the master on {members}"
                )
            if nets:
                protected_hit = [n for n in nets if n in protected_nets]
                canonical = protected_hit[0] if protected_hit else nets[0]
                if len(nets) > 1:
                    merged_set = set(nets)
                    for k, v in list(where.items()):
                        if v in merged_set:
                            where[k] = canonical
                for pin in members:
                    where[instance, pin] = canonical
    for terminal in terminals:
        instance, pin = terminal["instance"], terminal["pin"]
        master = masters.get(instance)
        if master is None or pin not in pins[master]:
            raise NetlistError(
                f"terminal {terminal['name']} lands on {instance}.{pin}, which "
                "the DEF does not place or the cell does not expose"
            )
    if unpair is not None and unpair not in SUPPLY_PAIRS:
        raise NetlistError(f"--unpair wants one of {sorted(SUPPLY_PAIRS)}, got {unpair}")
    if short is not None and (len(short) != 2 or short[0] == short[1] or any(n not in defn["nets"] for n in short)):
        raise NetlistError(f"--short wants two DEF nets, got {','.join(short)}")

    boundary = list(defn.get("ports", []) if ports is None else ports)
    declared: list[str] = []
    for name in boundary:
        if name not in declared:
            declared.append(name)
    if len(declared) != len(boundary):
        raise NetlistError(f"the DEF declares a port twice: {boundary}")
    ports_out: list[str] = []
    for terminal in terminals:
        if terminal["name"] not in ports_out:
            ports_out.append(terminal["name"])
        where[(terminal["instance"], terminal["pin"])] = terminal["name"]
    for name in declared:
        if name in ports_out:
            raise NetlistError(f"{name} is both a package terminal and a DEF port")
        ports_out.append(name)
    if short is not None:
        a, b = short
        where = {k: (a if v == b else v) for k, v in where.items()}
    if unpair is not None:
        where = {
            k: (f"{unpair}_unpaired" if k[1] == unpair and v == SUPPLY_PAIRS[unpair] else v)
            for k, v in where.items()
        }
    if break_pin is not None:
        if break_pin not in where:
            raise NetlistError(f"--break wants a connected pin, got {'.'.join(break_pin)}")
        del where[break_pin]

    floating = 0
    taken = set(defn["nets"]) | set(where.values()) | set(ports_out)

    def net_of(instance: str, pin: str) -> str:
        nonlocal floating, joined_pins
        net = where.get((instance, pin))
        if net is not None:
            return net
        group = group_of.get((masters[instance], pin))
        if group is not None and break_pin != (instance, pin):
            joined_pins += 1
            key = (instance, group)
            if key not in own_group_nets:
                name = f"joined_{instance}_{group + 1}"
                while name in taken:
                    name += "_"
                taken.add(name)
                own_group_nets[key] = name
            return own_group_nets[key]
        floating += 1
        if break_pin == (instance, pin):
            name = f"open_{instance}_{pin}"
        else:
            name = f"n{floating}"
        while name in taken:
            name += "_"
        taken.add(name)
        return name

    body = []
    for master in sorted(set(masters.values())):
        body.append(f".subckt {master} {' '.join(pins[master])}")
        body.append(".ends")
    body.append(f".subckt {top} {' '.join(sorted(ports_out))}")
    for instance in sorted(defn["components"]):
        master = masters[instance]
        nets = " ".join(net_of(instance, pin) for pin in pins[master])
        body.append(f"X{instance} {nets} {master}")
    body.append(".ends")
    header = [
        f"* {top} reference netlist: generated by layout/netlist.py; do not edit.",
        f"* instances {len(defn['components'])}, nets {len(defn['nets'])}, "
        f"terminals {len(terminals)}, boundary pins {len(declared)}, unconnected pins {floating}, "
        f"pins joined inside a master {joined_pins}",
    ]
    return "\n".join(header + body) + "\n"


def cmd_pins(argv: list[str]) -> int:
    import klayout.db as db

    parser = argparse.ArgumentParser(prog="layout.netlist pins")
    parser.add_argument("gds", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--top", default=TOP)
    parser.add_argument(
        "--boundary-pins",
        action="store_true",
        help="the top's own labels are boundary pins (a pad-free block): "
        "record them and resolve no package terminals",
    )
    parser.add_argument(
        "--join",
        type=Path,
        help="with --boundary-pins: a JSON file {master: [[pin, ...], ...]} of "
        "the pin groups one conductor carries inside a master; every group "
        "must be one the GDS backs with metal",
    )
    args = parser.parse_args(argv)
    layout = db.Layout()
    layout.read(str(args.gds))
    top = layout.cell(args.top)
    if top is None:
        raise NetlistError(f"no {args.top} cell in {args.gds}")
    label_layers = [layout.layer(*ld) for ld in LABEL_LAYERS]
    cells: dict[str, list[str]] = {}
    unlabelled: list[str] = []
    for name in sorted({inst.cell.name for inst in top.each_inst()}):
        cell = layout.cell(name)
        texts = sorted(
            {
                shape.text.string
                for li in label_layers
                for shape in cell.shapes(li).each()
                if shape.is_text()
            }
        )
        if texts:
            cells[name] = texts
        else:
            unlabelled.append(name)
    boundary = []
    if args.boundary_pins:
        boundary = sorted(
            {
                shape.text.string
                for li in label_layers
                for shape in top.shapes(li).each()
                if shape.is_text()
            }
        )
        terminals = []
    else:
        terminals = package_terminals(layout, top, cells)
    report = {
        "schema": SCHEMA_PINS,
        "gds_sha256": _digest(args.gds),
        "top": args.top,
        "label_layers": [list(ld) for ld in LABEL_LAYERS],
        "abstract_cells": sorted(cells),
        "unlabelled": unlabelled,
        "cells": cells,
        "terminals": terminals,
        "instances": _instances(top, cells),
    }
    if args.boundary_pins:
        report["boundary"] = boundary
        report["shared_conductors"] = shared_pins(layout, top, cells)
        if args.join:
            report["joined"] = declared_groups(args.join, report["shared_conductors"], cells)
    elif args.join:
        raise NetlistError("--join needs --boundary-pins")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(
        f"{len(cells)} labelled masters, {len(unlabelled)} without pins, "
        f"{len(terminals)} package terminals, {len(boundary)} boundary pins -> {args.out}"
    )
    return 0


def _around(point) -> "db.Box":
    """A 2 nm box about ``point``: the probe klt's own pin resolution uses."""
    import klayout.db as db

    return db.Box(point.x - 1, point.y - 1, point.x + 1, point.y + 1)


def package_terminals(layout, top, masters) -> list[dict]:
    """Every package-terminal label on ``top`` -> the pin it sits on.

    The padring names each terminal with a label on the bondpad metal. A cell
    is a black box to the compare, so the generator resolves which pin that
    metal belongs to the way klt would: the Metal5 polygon under the label,
    and the in-cell pin label drawn on that same polygon. The instance is
    recorded by master and GDS origin; ``place_terminals`` names it.
    """
    import klayout.db as db

    label_layer = layout.layer(*TERMINAL_LAYER)
    metal = layout.layer(*TERMINAL_METAL)
    pin_layers = {layout.layer(*ld) for ld in LABEL_LAYERS}
    found = []
    for shape in top.shapes(label_layer).each():
        if not shape.is_text():
            continue
        text = shape.text.string
        at = shape.text.trans.disp
        point = db.Point(at.x, at.y)
        hits = set()
        origin = None
        master = None
        rot = None
        for inst in top.each_inst():
            if not inst.bbox().contains(point):
                continue
            cell = inst.cell
            if cell.name not in masters:
                continue
            local = inst.trans.inverted() * point
            region = db.Region(cell.begin_shapes_rec(metal)).merged()
            under = region.interacting(db.Region(_around(local)))
            if under.is_empty():
                continue
            for li in pin_layers:
                for s in cell.shapes(li).each():
                    if not s.is_text():
                        continue
                    where = s.text.trans.disp
                    if not under.interacting(db.Region(_around(where))).is_empty():
                        hits.add(s.text.string)
            disp = inst.trans.disp
            origin = [disp.x, disp.y]
            master = cell.name
            rot = inst.trans.to_s().split()[0]
        if len(hits) != 1 or origin is None:
            raise NetlistError(
                f"terminal {text} at ({at.x}, {at.y}) sits on pins {sorted(hits)}"
            )
        found.append(
            {"name": text, "master": master, "origin": origin, "pin": hits.pop(), "rot": rot}
        )
    return sorted(found, key=lambda t: (t["name"], t["origin"]))


# The GF180D metal stack as the abstract pins' conductors: each metal and the
# via that joins it to the metal above.
_METALS = (34, 36, 42, 46, 81)
_VIAS = ((35, 34, 36), (38, 36, 42), (40, 42, 46), (41, 46, 81))


def shared_pins(layout, top, cells: dict[str, list[str]]) -> dict[str, list[list[str]]]:
    """``{master: [[pin, pin, ...], ...]}``: the groups of a master's pin names
    that one conductor inside the master carries.

    A cell abstracted to its pins is a black box whose only statement about
    its interior is which of its labels share metal: the layout extraction
    joins them, so the reference has to as well. The conductor is followed on
    the five metals through the four via layers; a label that sits on no
    metal of its own layer is a pin of its own.
    """
    import klayout.db as db

    found: dict[str, list[list[str]]] = {}
    for name, pins in cells.items():
        cell = layout.cell(name)
        metal = {n: db.Region(cell.begin_shapes_rec(layout.layer(n, 0))).merged() for n in _METALS}
        parent = list(range(sum(m.count() for m in metal.values())))

        def find(index):
            while parent[index] != index:
                parent[index] = parent[parent[index]]
                index = parent[index]
            return index

        ids = {}
        base = 0
        for n in _METALS:
            for polygon in metal[n].each():
                ids[n, polygon.bbox()] = base
                base += 1
        for via, below, above in _VIAS:
            for cut in db.Region(cell.begin_shapes_rec(layout.layer(via, 0))).merged().each():
                probe = db.Region(cut)
                ends = []
                for n in (below, above):
                    hits = [ids[n, p.bbox()] for p in metal[n].interacting(probe).each()]
                    if len(hits) != 1:
                        break
                    ends.append(hits[0])
                if len(ends) == 2:
                    parent[find(ends[0])] = find(ends[1])
        conductors: dict[int, set[str]] = {}
        for n in _METALS:
            for shape in cell.shapes(layout.layer(n, 10)).each():
                if not shape.is_text():
                    continue
                at = shape.text
                probe = db.Region(db.Box(at.x - 1, at.y - 1, at.x + 1, at.y + 1))
                hits = [find(ids[n, p.bbox()]) for p in metal[n].interacting(probe).each()]
                key = hits[0] if len(hits) == 1 else ("label", at.x, at.y, at.string)
                conductors.setdefault(key, set()).add(at.string)
        groups = sorted(sorted(names) for names in conductors.values() if len(names) > 1)
        if groups:
            found[name] = groups
    return found


def declared_groups(path: Path, conductors: dict[str, list[list[str]]], cells: dict[str, list[str]]) -> dict:
    """The pin groups a ``--join`` file declares, each checked against the
    conductors the GDS shows: a group must be one master's pins and all on one
    conductor. The layout's extraction joins them; the declaration says which
    joins the reference models, and leaves out those the deck's device rules
    separate (a capacitor's plates through its dielectric)."""
    document = json.loads(path.read_text())
    declared = {}
    for master, groups in document.items():
        if master.startswith("_"):
            continue
        if master not in cells:
            raise NetlistError(f"{path} joins pins of {master}, which the top does not place")
        seen = set()
        checked = []
        for group in groups:
            names = sorted(set(group))
            if len(names) < 2 or any(name not in cells[master] for name in names) or seen & set(names):
                raise NetlistError(
                    f"{path}: {master}'s group {names} is not two distinct pins the master exposes, or a pin is in two groups"
                )
            seen.update(names)
            backed = [set(c) for c in conductors.get(master, []) if set(names) <= set(c)]
            if not backed:
                raise NetlistError(f"{path}: no conductor of {master} carries {names} together")
            checked.append(names)
        declared[master] = checked
    return declared


def _instances(top, cells: dict[str, list[str]]) -> list[dict]:
    """Every instance on top of a labelled master: master, transform code and
    GDS origin, the population ``place_terminals`` recovers each class's DEF
    offset from."""
    placed = []
    for inst in top.each_inst():
        if inst.cell.name not in cells:
            continue
        disp = inst.trans.disp
        placed.append(
            {
                "master": inst.cell.name,
                "origin": [disp.x, disp.y],
                "rot": inst.trans.to_s().split()[0],
            }
        )
    return sorted(placed, key=lambda i: (i["master"], i["origin"]))


def cmd_emit(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="layout.netlist emit")
    parser.add_argument("def_file", type=Path)
    parser.add_argument("--pins", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--break", dest="break_pin", default="", metavar="INST.PIN")
    parser.add_argument("--short", default="", metavar="NET,NET")
    parser.add_argument("--unpair", default="", metavar="PIN")
    args = parser.parse_args(argv)
    defn = read_def(args.def_file.read_text())
    pins_doc = json.loads(args.pins.read_text())
    if "boundary" in pins_doc:
        terminals = []
        if sorted(defn["ports"]) != pins_doc["boundary"]:
            raise NetlistError(
                f"the DEF's ports {sorted(defn['ports'])} are not the "
                f"{pins_doc['top']} labels {pins_doc['boundary']}"
            )
    else:
        terminals = place_terminals(defn, pins_doc["terminals"], pins_doc.get("instances"))
    lines = emit(
        defn,
        pins_doc["cells"],
        terminals,
        break_pin=tuple(args.break_pin.rsplit(".", 1)) if args.break_pin else None,
        short=tuple(args.short.split(",")) if args.short else None,
        unpair=args.unpair or None,
        top=pins_doc.get("top", TOP),
        joined=pins_doc.get("joined"),
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(lines)
    print(
        f"{args.out}: {len(defn['components'])} instances, "
        f"{len(terminals)} terminals, {len(defn['ports'])} boundary pins"
    )
    return 0


DECK = "gf180mcu"
REQUEST_OPTIONS = {
    "anchor_top_level_pins": True,
    "flatten_layout": False,
    "flatten_reference": False,
}


def request(pins: dict, netlist: str, gds: str = "chip_top.gds") -> dict:
    """The ``klt lvs`` request for one reference netlist.

    ``pins`` is a ``pins`` document; its ``top`` names the circuit compared
    (``chip_top`` unless the document says otherwise). The well label purpose
    is turned off (see :data:`LABEL_LAYERS`); the layout side abstracts
    exactly the labelled masters, and a master without pins is left to extract
    as plain geometry (the sealring and the shuttle marks draw no device).
    """
    top = pins.get("top", TOP)
    return {
        "schema_version": 3,
        "engine": "klayout",
        "layout": {
            "file": gds,
            "top": top,
            "deck": DECK,
            "abstract_cells": pins["abstract_cells"],
            "label_layers": {"well": None},
            "deck_options": {"metal_top": "11K"},
        },
        "reference": {"netlist": netlist, "top": top},
        "options": dict(REQUEST_OPTIONS),
    }


def cmd_request(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="layout.netlist request")
    parser.add_argument("--pins", type=Path, required=True)
    parser.add_argument("--netlist", required=True)
    parser.add_argument("--gds", default="chip_top.gds")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    pins = json.loads(args.pins.read_text())
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(request(pins, args.netlist, args.gds), indent=2, sort_keys=True) + "\n"
    )
    print(f"{args.out}")
    return 0


_COMMANDS = {"pins": cmd_pins, "emit": cmd_emit, "request": cmd_request}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] not in _COMMANDS:
        print(
            "usage: python3 -m layout.netlist {pins GDS --out F | emit DEF "
            "--pins F --out F [--break I.P] [--short A,B] [--unpair P] | "
            "request --pins F --netlist SPICE --out F}",
            file=sys.stderr,
        )
        return 2
    try:
        return _COMMANDS[argv[0]](argv[1:])
    except NetlistError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
