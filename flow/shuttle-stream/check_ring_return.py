"""Check the carrier's oscillator well isolation and selected Kelvin paths."""

import argparse
import json
import sys
import tempfile
from collections import defaultdict, deque
from pathlib import Path

from assemble import stream
from integrate_ring_return import BANK, SAMPLE
from klayout import db

from layout.selection import route, switch_banks

sys.path.insert(0, str(SAMPLE.parent))
from probe import probe as substrate_probe

CODES = (482, 483, 484, 487, 994, 995, 996, 999)
BUSES = ("F1", "S1", "F2", "S2")


def check_bodies(layout, scratch):
    """Preserve all carrier conductors and well masks intersecting the placed bank."""
    top = layout.top_cell()
    bank, = [inst for inst in top.each_inst() if inst.cell.name == BANK]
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
        dest = cell.shapes(window.layer(metal, 10))
        for shape in bank.cell.shapes(layout.layer(metal, 10)).each():
            if shape.is_text():
                dest.insert(shape, bank.trans)
    path = scratch / "body.gds"
    window.write(str(path), route.options())
    intact = substrate_probe(path, "isolated", None, check_domains=True)
    fault = substrate_probe(path, "bypassed", scratch / "removed-wells.gds")
    bank_report = json.loads((SAMPLE / "evidence.json").read_text())
    if intact.pop("well_domains") != bank_report["well_domains"]:
        raise ValueError(
            "Carrier wiring changed oscillator well bias or oxide separation"
        )
    if intact != bank_report["substrate"] or fault != bank_report["removed_wells"]:
        raise ValueError("Carrier wiring changed oscillator substrate isolation")
    return {"intact": intact, "removed_wells": fault}


def extract_selectors(layout, scratch, pdk):
    reference = switch_banks.REFERENCE
    subcircuits = {row.split()[1]: row.split()[2:] for row in reference.read_text().splitlines()
                   if row.startswith(".subckt ")}
    models, counts = {}, {}
    for bank in sorted({code // 16 for code in CODES}):
        name = f"sw_bank_{bank}"
        pins = subcircuits[name]
        opts = route.options()
        opts.select_cell(layout.cell(name).cell_index())
        path = scratch / (name + ".gds")
        layout.write(str(path), opts)
        report = switch_banks.extract(path, name, pins, scratch / (name + ".spi"), pdk)
        result = switch_banks.lvs(path, name, pins, reference)
        switch_banks.matched(result, pins, len(report["devices"]))
        models[bank] = switch_banks.model_of(report)["switches"]
        counts[bank] = result["counts"]
    return models, counts


def selected_graph(models, code, bank_enabled=True, member_enabled=True, removed_branch=None):
    """Apply complementary ideal control levels to the extracted transmission gates."""
    graph = defaultdict(set)
    bank = code // 16

    def node(name):
        for pair, rail in ((1, "ring_vro"), (2, "ring_vss")):
            if name in {f"F{pair}_{address}" for address in CODES}:
                return rail
        return name

    for switch in models[bank]:
        endpoints = (switch["a"], switch["b"])
        bank_on = bank_enabled and switch["control"] == "ben"
        branch_on = member_enabled and switch["control"] == f"men{code % 16:02d}"
        if bank_on or (branch_on and removed_branch not in endpoints):
            a, b = map(node, endpoints)
            graph[a].add(b)
            graph[b].add(a)
    return graph


def distance(graph, a, b):
    queue = deque([(a, 0)])
    seen = {a}
    while queue:
        node, length = queue.popleft()
        if node == b:
            return length
        for other in graph[node] - seen:
            queue.append((other, length + 1))
            seen.add(other)
    return None


def check_paths(models):
    rails = ("ring_vro", "ring_vss")
    for code in CODES:
        for bank_on, member_on in ((False, False), (True, False), (False, True)):
            graph = selected_graph(models, code, bank_on, member_on)
            if any(distance(graph, bus, rail) is not None for bus in BUSES for rail in rails):
                raise ValueError(f"Disabled oscillator {code} reaches a measurement bus")
        selected = selected_graph(models, code)
        if any(distance(selected, a, b) is not None for a, b in
               ((rails[0], rails[1]), (rails[0], "vss"), (rails[1], "vss"))):
            raise ValueError(f"Shorted oscillator supply at {code}")
        for bus in BUSES:
            index = int(bus[-1]) - 1
            if distance(selected, bus, rails[index]) != 2 or distance(selected, bus, rails[1-index]) is not None:
                raise ValueError(f"Expected two transmission gates between {bus} and {rails[index]} at {code}")
            opened = selected_graph(models, code, removed_branch=f"{bus}_B{code // 16:02d}")
            partner = ("F" if bus.startswith("S") else "S") + bus[-1]
            if distance(opened, bus, rails[index]) is not None or distance(opened, partner, rails[index]) != 2:
                raise ValueError(f"Opening {code} {bus} also compromised its Kelvin partner")
    return {"addresses": list(CODES), "transmission_gates_per_selected_path": 2,
            "independent_branch_removals": 4 * len(CODES),
            "member_disabled": len(CODES), "bank_disabled": len(CODES),
            "stimulus": "ideal complementary selector controls"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gds", type=Path)
    parser.add_argument("pdk", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        layout = stream(args.gds)
        scratch = Path(tmp)
        bodies = check_bodies(layout, scratch)
        models, counts = extract_selectors(layout, scratch, args.pdk.resolve())
        print(json.dumps({"substrate": bodies, "selector_lvs": counts,
                          "kelvin": check_paths(models)}, indent=2))
