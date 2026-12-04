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
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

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
# The foundry shuttle ties the I/O rails to the core rails of the same
# polarity (spec/die-plan.md: VDD and DVDD are both 3.3 V nominal, and the
# I/O library connects those domains). connect.py draws the straps from this
# same table; a test keeps the two equal.
SUPPLY_PAIRS = {"DVDD": "VDD", "DVSS": "VSS"}
# The Kelvin LEF exposes two accesses per physical capacitor plate
# (spec/selection-readout.md). The GDS black box labels the plates themselves.
KELVIN_PLATES = {"F1": "top", "S1": "top", "F2": "bot", "S2": "bot"}
# How the stream assembler read a KLayout transform as a DEF orientation when
# it accepted the frame's pads against the routed floorplan (assemble.py's
# ORIENT; a test keeps the two equal).
ORIENT = {
    "r0": "N",
    "r90": "W",
    "r180": "S",
    "r270": "E",
    "m0": "FS",
    "m45": "FW",
    "m90": "FN",
    "m135": "FE",
}
SCHEMA_PINS = "gf180-cryo-char.layout.die-pins/1"

_COMPONENT = re.compile(
    r"^\s*- (\S+) (\S+) \+ (?:FIXED|PLACED) \( (-?\d+) (-?\d+) \) (\w+)", re.M
)
_PIN = re.compile(r"\(\s*(\S+)\s+(\S+)\s*\)")


class NetlistError(RuntimeError):
    """The generator cannot describe the die; nothing was written."""


def _digest(path: Path) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def read_def(text: str) -> dict:
    """``COMPONENTS``, ``NETS`` and ``SPECIALNETS`` of a routed DEF.

    Returns ``{"components": {instance: master}, "positions": {instance:
    (x, y)}, "orientations": {instance: orient}, "nets": {name: [(instance,
    pin), ...]}, "wildcards": {name: [pin, ...]}}``; a ``( * PIN )`` entry
    goes to ``wildcards``. Only the connection lists and the placements are
    read; the routing itself is the layout's business.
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
                if instance == "*":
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
) -> str:
    """The reference SPICE for ``chip_top``.

    ``pins`` maps a master to its pin list (the order of every ``X`` call);
    ``terminals`` are the package terminals, each with its DEF ``instance``
    and the ``pin`` of that instance the terminal sits on.
    """
    masters = {
        instance: gds_master(master, pins)
        for instance, master in defn["components"].items()
    }
    where = connections(defn, pins)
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

    ports: list[str] = []
    for terminal in terminals:
        if terminal["name"] not in ports:
            ports.append(terminal["name"])
        where[(terminal["instance"], terminal["pin"])] = terminal["name"]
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
    taken = set(defn["nets"]) | set(where.values()) | set(ports)

    def net_of(instance: str, pin: str) -> str:
        nonlocal floating
        net = where.get((instance, pin))
        if net is not None:
            return net
        floating += 1
        if break_pin == (instance, pin):
            return f"open_{instance}_{pin}"
        name = f"n{floating}"
        while name in taken:
            name += "_"
        taken.add(name)
        return name

    body = []
    for master in sorted(set(masters.values())):
        body.append(f".subckt {master} {' '.join(pins[master])}")
        body.append(".ends")
    body.append(f".subckt {TOP} {' '.join(sorted(ports))}")
    for instance in sorted(defn["components"]):
        master = masters[instance]
        nets = " ".join(net_of(instance, pin) for pin in pins[master])
        body.append(f"X{instance} {nets} {master}")
    body.append(".ends")
    header = [
        "* chip_top reference netlist: generated by layout/netlist.py; do not edit.",
        f"* instances {len(defn['components'])}, nets {len(defn['nets'])}, "
        f"terminals {len(terminals)}, unconnected pins {floating}",
    ]
    return "\n".join(header + body) + "\n"


def cmd_pins(argv: list[str]) -> int:
    import klayout.db as db

    parser = argparse.ArgumentParser(prog="layout.netlist pins")
    parser.add_argument("gds", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--top", default=TOP)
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
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(
        f"{len(cells)} labelled masters, {len(unlabelled)} without pins, "
        f"{len(terminals)} package terminals -> {args.out}"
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
    terminals = place_terminals(defn, pins_doc["terminals"], pins_doc.get("instances"))
    lines = emit(
        defn,
        pins_doc["cells"],
        terminals,
        break_pin=tuple(args.break_pin.rsplit(".", 1)) if args.break_pin else None,
        short=tuple(args.short.split(",")) if args.short else None,
        unpair=args.unpair or None,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(lines)
    print(f"{args.out}: {len(defn['components'])} instances, {len(terminals)} terminals")
    return 0


DECK = "gf180mcu"
REQUEST_OPTIONS = {
    "anchor_top_level_pins": True,
    "flatten_layout": False,
    "flatten_reference": False,
}


def request(pins: dict, netlist: str, gds: str = "chip_top.gds") -> dict:
    """The ``klt lvs`` request for one reference netlist.

    ``pins`` is a ``pins`` document. The well label purpose is turned off
    (see :data:`LABEL_LAYERS`); the layout side abstracts exactly the
    labelled masters, and a master without pins is left to extract as plain
    geometry (the sealring and the shuttle marks draw no device).
    """
    return {
        "schema_version": 3,
        "engine": "klayout",
        "layout": {
            "file": gds,
            "top": TOP,
            "deck": DECK,
            "abstract_cells": pins["abstract_cells"],
            "label_layers": {"well": None},
            "deck_options": {"metal_top": "11K"},
        },
        "reference": {"netlist": netlist, "top": TOP},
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
