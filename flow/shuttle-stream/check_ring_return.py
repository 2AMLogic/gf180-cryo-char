"""Check the selected Kelvin paths to the oscillator bank on a saved carrier.

The two selector masters that serve the eight oscillator addresses are cut
from the die, extracted and compared with their schematics. The extracted
transmission gates are then switched with ideal complementary levels. The
bank's well isolation is not repeated here: `probe_carrier.py` records it as
`oscillator_return` on every stage."""

import argparse
from collections import defaultdict, deque
import json
from pathlib import Path
import tempfile

import klayout.db as db

from assemble import digest, stream
from layout import klt
from layout.gds import write_gds
from layout.selection import switch_banks
from ring_codes import CODES

BANK = "dut_ro_bank"

BUSES = ("F1", "S1", "F2", "S2")


def cut(layout, name, path):
    """Write one cell of a stream, with its children, as the view an extraction reads."""
    return write_gds(layout, path, cell=layout.cell(name))


def extract_selectors(layout, scratch, pdk):
    reference = switch_banks.REFERENCE
    subcircuits = {row.split()[1]: row.split()[2:] for row in reference.read_text().splitlines()
                   if row.startswith(".subckt ")}
    models, counts = {}, {}
    for bank in sorted({code // 16 for code in CODES}):
        name = f"sw_bank_{bank}"
        pins = subcircuits[name]
        path = cut(layout, name, scratch / (name + ".gds"))
        report = klt.extract(path, name, scratch / (name + ".spi"), pdk=pdk, pins=pins,
                             cwd=switch_banks.HERE)
        result = switch_banks.lvs(path, name, pins, reference)
        counts[bank] = klt.lvs_matched(result, pins, devices=len(report["devices"]), multi_label=True, label=name)
        models[bank] = switch_banks.model_of(report)["switches"]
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


def refusal(check, *args, **kwargs):
    try:
        check(*args, **kwargs)
    except ValueError as error:
        return str(error)
    raise ValueError("A faulty selector passed the Kelvin path check")


def model_controls(models):
    """Four faults on the extracted switch list. Each must be refused."""
    code = CODES[0]
    bank, member = code // 16, f"men{code % 16:02d}"
    branch = f"F1_B{bank:02d}"

    def edited(change):
        copy = {number: [dict(switch) for switch in switches] for number, switches in models.items()}
        change(copy[bank])
        return copy

    def target(switches):
        (hit,) = [s for s in switches if s["control"] == member
                  and {s["a"], s["b"]} == {branch, f"F1_{code}"}]
        return hit

    def stuck(switches):
        for switch in switches:
            if switch["control"] == member:
                switch["control"] = "ben"

    def merged(switches):
        for switch in switches:
            for end in ("a", "b"):
                if switch[end] == f"S1_B{bank:02d}":
                    switch[end] = branch

    faults = {
        f"member gate from {branch} to F1_{code} removed": lambda s: s.remove(target(s)),
        f"gate added from F1_{code} to F2_{code}, switched by {member}":
            lambda s: s.append({"a": f"F1_{code}", "b": f"F2_{code}", "control": member}),
        f"every {member} gate of bank {bank} switched by ben instead": stuck,
        f"sense branch S1_B{bank:02d} joined to force branch {branch}": merged,
    }
    return {name: refusal(check_paths, edited(change)) for name, change in faults.items()}


def strap_mismatch(result, extracted, pins, name):
    """Require the single F1–S1 merge in the extraction and its effect on LVS."""
    counts, correspondence = klt.lvs_comparison(result, label=name)
    if result.get("status") != "mismatch":
        raise ValueError(f"{name}: expected an LVS mismatch for the F1–S1 strap, got {result.get('status')!r}")

    merged = [sorted(group["labels"]) for group in extracted["merged_net_labels"]]
    lost_pins = [finding["net"]["reference"] for finding in result["mismatches"]
                 if finding["category"] == "net.merged" and finding["severity"] == "error"]
    if merged != [["F1", "S1"]] or lost_pins not in (["F1"], ["S1"]):
        raise ValueError(f"{name}: the extraction and LVS must confirm a single F1–S1 merge")

    drawn_nets, drawn_devices = len(extracted["nets"]), len(extracted["devices"])
    expected = {"nets": (drawn_nets, drawn_nets + 1), "pins": (len(pins) - 1, len(pins)),
                "devices": (drawn_devices, drawn_devices)}
    for kind, (layout_count, reference_count) in expected.items():
        row = counts[kind]
        if (row["layout"] != layout_count or row["reference"] != reference_count
                or row["matched"] > reference_count):
            raise ValueError(f"{name}: inconsistent {kind} counts for the F1–S1 strap: {row}")
    if len(correspondence) != counts["nets"]["matched"] or not 0 < len(correspondence) <= drawn_nets:
        raise ValueError(f"{name}: incomplete LVS net correspondence for the F1–S1 strap")
    return f"LVS mismatch {counts}"


def strap_control(layout, scratch, pdk):
    """Draw a Metal2 bar between the F1 and S1 pin labels of one selector master."""
    name = f"sw_bank_{CODES[0] // 16}"
    pins = {row.split()[1]: row.split()[2:] for row in
            switch_banks.REFERENCE.read_text().splitlines() if row.startswith(".subckt ")}[name]
    copy = layout.dup()
    cell = copy.cell(name)
    at = {}
    for shape in cell.shapes(copy.layer(36, 10)).each():
        if shape.is_text() and shape.text.string in ("F1", "S1"):
            at.setdefault(shape.text.string, db.Point(shape.text.x, shape.text.y))
    bar = db.Box(at["F1"], at["S1"]).enlarged(210)
    cell.shapes(copy.layer(36, 0)).insert(bar)
    path = cut(copy, name, scratch / "strapped.gds")
    report = klt.extract(path, name, scratch / "strapped.spi", pdk=pdk, pins=pins, cwd=switch_banks.HERE)
    result = switch_banks.lvs(path, name, pins, switch_banks.REFERENCE, codes=(0, 3))
    reason = strap_mismatch(result, report, pins, name)
    return {"master": name, "metal2_bar_nm": [bar.left, bar.bottom, bar.right, bar.top], "lvs": reason}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gds", type=Path)
    parser.add_argument("pdk", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        layout = stream(args.gds)
        scratch = Path(tmp)
        pdk = args.pdk.resolve()
        models, counts = extract_selectors(layout, scratch, pdk)
        print(json.dumps({"gds_sha256": digest(args.gds), "selector_lvs": counts,
                          "kelvin": check_paths(models),
                          "refused_controls": {"switch_list": model_controls(models),
                                               "strapped_master": strap_control(layout, scratch, pdk)}},
                         indent=2))
