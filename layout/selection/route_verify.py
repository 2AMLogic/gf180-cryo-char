"""The post-build checks of the selection routing (issue #90, PR 3), split from
`route.py` by #234: sense-metal tracing and its clearance to the decoder and oscillator
regions, stack tracing, the pin-only top extraction and the per-bank extraction with the
connectivity probe and its two fault controls, the native and curated DRC decks with the
spacing negative control, and the off-branch loading population of the extracted tree.

Sibling to the builder half. Every geometry constant and builder helper it reads comes
from `layout.selection.route` by reference, so a check cannot drift from the stream it
checks. `route.main()` imports this module lazily, inside its post-build verification
block: `--build-only` never loads it, and a script run (`uv run --script
layout/selection/route.py`) has registered itself as `layout.selection.route` first, so
the builder seen here is the running one. Prose: README.md beside it.
"""

import json
import re

import klayout.db as db

from layout.selection import bus_interface, probe
from layout.selection import switch_banks as banks_module
from layout.selection.route import (BAR, BUSES, DECODER, METAL2, METAL3, METAL4, METAL5, MIM_ABSTRACT, MIM_SIZES,
                                    MIM_X, OSCILLATOR, PAD_W, PAD_X0, PAD_Y0, ROOT, TOP, TRUNK_PITCH, TRUNK_Y0,
                                    VIA2, VIA3, VIA4, build, mim_routes, options, run)


def box_distance(a, b):
    """Euclidean distance between two boxes, 0 when they overlap."""
    dx, dy = max(a.left - b.right, b.left - a.right, 0), max(a.bottom - b.top, b.bottom - a.top, 0)
    return int(round((dx * dx + dy * dy) ** 0.5))


def sense_metal(layout, top, floor, info, routes):
    """Trace S1-S4 from their pad landings and the MIM nets from their pin
    rectangles. Return (net, layer, edge_box) for each drawn metal edge."""
    regs = regions(layout, top)
    seeds = []
    for pad in bus_interface.load()["buses"]:
        if pad["side"] == "sense":
            x = PAD_X0[pad["analog_pad"]] + PAD_W // 2
            y = PAD_Y0 + BAR[2] + 1000
            seeds.append((pad["name"], METAL2, (x - 100, y - 100, x + 100, y + 100)))
    abstract = json.loads(MIM_ABSTRACT.read_text())
    for net, r in sorted(routes.items()):
        m = abstract["macros"][r["mim"]]
        mx, my = MIM_X[r["code"]], floor["mim_y_nm"][r["code"]]
        for pin in r["pins"]:
            p = m["pins"][pin]
            x0, y0, x1, y1 = p["rect_nm"]
            seeds.append((net, {"Metal3": METAL3, "Metal5": METAL5}[p["layer"]], (mx + x0 + 1, my + y0 + 1, mx + x1 - 1, my + y1 - 1)))
    out = []
    for net, layer, seed in seeds:
        reached = trace(regs, layer, seed)
        for lay, region in reached.items():
            if lay in (METAL2, METAL3, METAL4, METAL5):
                for p in region.merged().each():
                    for e in p.each_edge():  # every edge is axis-parallel: its bounding box is the edge
                        out.append((net, lay, e.bbox()))
    return out


def clearance(layout, top, floor, info, routes):
    """Minimum distance from the drawn sense metal, read from the stream, to the
    decoder and the oscillator regions (`min_distance_um`, with the net, layer and
    edge of the nearest shape, which lies on drawn metal of the stream), and, as a separate
    conservative bound, from the outlines of the banks that carry bank-local sense
    tracks (`bank_outline_min_distance_um`)."""
    metal = sense_metal(layout, top, floor, info, routes)
    outlines = [db.Box(at["x"], at["y"], at["x"] + at["w"], at["y"] + at["h"]) for n, at in sorted(floor["banks"].items())]
    out = {}
    for name, box in (("decoder", DECODER), ("oscillator", OSCILLATOR)):
        region = db.Box(*box)
        d, net, layer, b = min(((box_distance(b, region), net, layer, b) for net, layer, b in metal), key=lambda t: (t[0], t[1], t[2], t[3].left, t[3].bottom))
        bank = min(box_distance(o, region) for o in outlines)
        out[name] = {"region_nm": list(box), "min_distance_um": round(d * 0.001, 3),
                     "closest_net": net, "closest_layer": f"{layer[0]}/{layer[1]}",
                     "closest_edge_nm": [b.left, b.bottom, b.right, b.top],
                     "bank_outline_min_distance_um": round(bank * 0.001, 3)}
    return out


# ---------------------------------------------------------------- checks

LAYERS = [(34, 0), (35, 0), METAL2, VIA2, METAL3, VIA3, METAL4, VIA4, METAL5]  # Metal1 .. Metal5 with their cuts


def regions(layout, top):
    return {layer: db.Region(top.begin_shapes_rec(layout.layer(*layer))).merged() for layer in LAYERS}


def trace(regs, seed_layer, seed_box):
    """Every shape of the routing stack one physical net reaches from `seed_box`
    on `seed_layer`: same-layer overlap, or a cut between neighbouring metals."""
    seen = {layer: set() for layer in LAYERS}
    seen[seed_layer].update(regs[seed_layer].overlapping(db.Region(db.Box(*seed_box))).each())
    frontier = [(seed_layer, p) for p in seen[seed_layer]]
    while frontier:
        layer, p = frontier.pop()
        i = LAYERS.index(layer)
        for j in (i - 1, i + 1):
            if 0 <= j < len(LAYERS):
                other, one = LAYERS[j], db.Region()
                one.insert(p)
                for q in regs[other].overlapping(one).each():
                    if q not in seen[other]:
                        seen[other].add(q)
                        frontier.append((other, q))
    return {layer: db.Region(list(polygons)) for layer, polygons in seen.items()}


def suffix(model, number):
    """A bank's global bus pins, vdd and vss carry the bank number, so the
    complete model joins banks through the routed metal and never through a
    shared name."""
    shared = set(BUSES) | {"vdd", "vss"}

    def rename(label):
        return f"{label}@{number:02d}" if label in shared else label
    nets = sorted({tuple(sorted(rename(label) for label in net)) for net in model["nets"]})
    switches = [dict(s, a=rename(s["a"]), b=rename(s["b"])) for s in model["switches"]]
    return {"nets": [list(n) for n in nets], "switches": switches}


def top_model(report, floor):
    """The pin-only extraction as a probe model. A label at a position inside a
    bank is that bank's pin and takes the bank number, as `suffix` gives it."""
    boxes = {n: db.Box(at["x"], at["y"], at["x"] + at["w"], at["y"] + at["h"]) for n, at in floor["banks"].items()}

    def rename(text, x, y):
        if text in set(BUSES) | {"vdd", "vss"}:
            for n, box in boxes.items():
                if box.contains(db.Point(int(round(x * 1000)), int(round(y * 1000)))):
                    return f"{text}@{n:02d}"
        return text
    nets = sorted({tuple(sorted({rename(p["text"], p["x_um"], p["y_um"]) for p in net["label_positions_um"]}))
                   for net in report["nets"]})
    return {"nets": [list(n) for n in nets], "switches": []}


def pinonly_sibling(floor, info, abstract, path):
    layout, top, pen, *_ = build(floor, info, abstract, pins_only=True)
    mim_routes(floor, info, abstract, pen)
    layout.write(str(path), options())
    return path, pen


def extract_top(gds, pdk_root, scratch, *, parasitics=False):
    """Unscoped: `--pins` would keep only the declared pins' nets and drop every
    DUT net, which hangs off the banks' undeclared pins."""
    report = banks_module.run(["extract", str(gds), "--deck", "gf180mcu", "--top", TOP, "--pdk", "gf180mcuD",
                               "--pdk-root", str(pdk_root.parent), "--deck-option", "metal_top=11K",
                               *(["--parasitics"] if parasitics else []), "-o", str(scratch / "selection_top.spice")])
    if report["status"] != "extracted" or report["ignored_layers"] or report["dead_metal"]:
        raise ValueError(f"{TOP}: extraction {report['status']}, ignored {report['ignored_layers']}, "
                         f"dead metal {report['dead_metal'][:2]}")
    return report


def bus_capacitance(report):
    """The pin-only routing view's effective ground C and vertical-overlap C per bus."""
    pex = report["parasitics"]
    if (pex["integrity"]["nets_with_findings"] or pex["metals_without_coefficient"]
            or pex["overlap_pairs_without_coefficient"]):
        raise ValueError("incomplete parasitic extraction on the routed bus view")
    values = {n["net"]: {"ground_ff": n["capacitance_ff"],
                         "vertical_coupling_ff": round(sum(c["capacitance_ff"] for c in n["coupled"]), 6)}
              for n in pex["nets"] if n["net"] in BUSES}
    if values.keys() != set(BUSES):
        raise ValueError(f"missing extracted buses: {set(BUSES) - values.keys()}")
    return values


def extract_banks(gds, info, scratch, pdk_root, numbers):
    models, devices = {}, {}
    for n in numbers:
        name = f"sw_bank_{n:02d}"
        pins = sorted({p for p, _, _ in info[n]["pins"]})
        report = banks_module.extract(gds, name, pins, scratch / f"{name}.spice", pdk_root)
        models[n] = suffix(banks_module.model_of(report), n)
        devices[n] = len(report["devices"])
    return models, devices


def connectivity(report, floor, info, interface):
    """From the top-level extraction: every bus is one net that carries its pad
    landing and the pin of every bank that has it; every MIM net carries its
    bank pin and its approach label."""
    pad_of = {b["name"]: b["analog_pad"] for b in interface["buses"]}
    boxes = {n: db.Box(at["x"], at["y"], at["x"] + at["w"], at["y"] + at["h"]) for n, at in floor["banks"].items()}

    def bank_at(x, y):
        pt = db.Point(int(round(x * 1000)), int(round(y * 1000)))
        return next((n for n, box in boxes.items() if box.contains(pt)), None)
    out = {"buses": {}, "mim": {}}
    for bus in sorted(pad_of):
        pins = {n for n in info if any(p == bus for p, _, _ in info[n]["pins"])}
        nets = [net for net in report["nets"] if any(p["text"] == bus for p in net["label_positions_um"])]
        if len(nets) != 1:
            raise ValueError(f"{bus} is on {len(nets)} nets, expected one")
        banks = sorted({bank_at(p["x_um"], p["y_um"]) for p in nets[0]["label_positions_um"]} - {None})
        if banks != sorted(pins):
            raise ValueError(f"{bus}: the net carries banks {banks}, expected {sorted(pins)}")
        landing = [p for p in nets[0]["label_positions_um"] if bank_at(p["x_um"], p["y_um"]) is None]
        if len(landing) != 1:
            raise ValueError(f"{bus}: {len(landing)} landings on the net, expected one")
        out["buses"][bus] = {"analog_pad": pad_of[bus], "pins_on_net": len(nets[0]["label_positions_um"]),
                             "banks": [f"{n:02d}" for n in banks], "landing_um": [landing[0]["x_um"], landing[0]["y_um"]]}
    for net in report["nets"]:
        labels = net["label_positions_um"]
        codes = {p["text"][-3:] for p in labels}
        if len(labels) == 2 and len(codes) == 1 and next(iter(codes)) in MIM_SIZES and labels[0]["text"][:2] in ("F1", "F2"):
            text = labels[0]["text"]
            bank_pin = [p for p in labels if bank_at(p["x_um"], p["y_um"]) is not None]
            corner = [p for p in labels if bank_at(p["x_um"], p["y_um"]) is None]
            if len(bank_pin) != 1 or len(corner) != 1 or bank_at(bank_pin[0]["x_um"], bank_pin[0]["y_um"]) != 28:
                raise ValueError(f"{text}: bank pin {bank_pin} and approach {corner} are not as routed")
            out["mim"][text] = {"bank_pin_um": [bank_pin[0]["x_um"], bank_pin[0]["y_um"]],
                                "approach_um": [corner[0]["x_um"], corner[0]["y_um"]], "bank": "28"}
    if len(out["mim"]) != 8:
        raise ValueError(f"{len(out['mim'])} MIM nets on the extraction, expected eight")
    return out


def mim_reach(layout, top, floor, info, abstract, routes):
    """From the stream: the net of each MIM DUT pad, traced through the stack,
    covers both pin rectangles of its specimen (the force and the Kelvin sense contact)."""
    regs = regions(layout, top)
    out = {}
    for net, r in sorted(routes.items()):
        m = abstract["macros"][r["mim"]]
        mx, my = MIM_X[r["code"]], floor["mim_y_nm"][r["code"]]
        px = next(x for name, x, _ in info[28]["pins"] if name == net)
        reached = trace(regs, METAL2, (floor["banks"][28]["x"] + px - 200, floor["banks"][28]["y"] + info[28]["outline"][3] - 600,
                                       floor["banks"][28]["x"] + px + 200, floor["banks"][28]["y"] + info[28]["outline"][3] - 200))
        pins = {}
        for pin in r["pins"]:
            p = m["pins"][pin]
            layer = {"Metal3": METAL3, "Metal5": METAL5}[p["layer"]]
            x0, y0, x1, y1 = p["rect_nm"]
            box = db.Box(mx + x0, my + y0, mx + x1, my + y1)
            pins[pin] = (db.Region(box) - reached[layer]).is_empty()
        if not all(pins.values()):
            raise ValueError(f"{net}: the traced net does not cover {pins}")
        out[net] = {"pins": pins, "reached_shapes": sum(reg.count() for reg in reached.values())}
    return out


def controls(sibling, floor, info, pdk_root, scratch, interface, bank_models):
    """Two deliberate faults on the routed metal; the probe must see both."""
    tracks = bus_interface.load()["tracks"]["order"]
    yc = {bus: TRUNK_Y0 + k * TRUNK_PITCH for k, bus in enumerate(tracks)}
    at = floor["banks"][5]
    f1 = next(px for name, px, _ in info[5]["pins"] if name == "F1")
    faults = {
        # Cut the shared F1 riser above the top bank in the column containing bank 05.
        "cut_riser": ("erase", METAL4, (at["x"] + f1 - 300, TRUNK_Y0 - 14000, at["x"] + f1 + 300, TRUNK_Y0 - 13000)),
        "trunk_short": ("insert", METAL3, (2000000, yc["F1"] - 500, 2001000, yc["S1"] + 500)),
    }
    out = {}
    for fault, (op, layer, box) in faults.items():
        layout = db.Layout()
        layout.read(str(sibling))
        top = layout.cell(TOP)
        if op == "erase":
            shapes = top.shapes(layout.layer(*layer))
            keep = db.Region(shapes) - db.Region(db.Box(*box))
            shapes.clear()
            shapes.insert(keep)
        else:
            top.shapes(layout.layer(*layer)).insert(db.Box(*box))
        path = scratch / f"{fault}.gds"
        layout.write(str(path), options())
        report = extract_top(path, pdk_root, scratch)
        model = {"nets": top_model(report, floor)["nets"], "switches": [s for m in bank_models.values() for s in m["switches"]]}
        model["nets"] += [n for m in bank_models.values() for n in m["nets"]]
        violations = probe.run(model, interface)
        if not violations:
            raise ValueError(f"{fault} escaped the probe")
        out[fault] = {"probe": violations[:6], "probe_count": len(violations)}
    return out


# The eight whole-top density rules of the native deck: they measure the global density of the
# stream, which a selection-path macro cannot set before the die fill (flow/shuttle-stream,
# check_fill.py; #4, #91). They are recorded by count, never waived.
DENSITY = {"DCF.1b", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT.3", "PL.8"}


def native_drc(gds, top, pdk_root, scratch):
    report = run(["drc", str(gds), "--deck", "gf180mcu", "--top", top, "--engine", "klayout", "--pdk", "gf180mcuD",
                  "--pdk-root", str(pdk_root.parent), "--deck-var", "variant=D", "--deck-var", "decks=all",
                  "--deck-var", "threads=1", "--timeout-s", "480"], codes=(0, 3))
    counts = {rule: n for rule, n in report["rule_counts"].items() if n}
    if set(counts) - DENSITY:
        raise ValueError(f"{top}: native DRC {report['status']} {counts}")
    # Negative control: two Metal2 lines 0.1 um apart at the top level must be reported.
    layout = db.Layout()
    layout.read(str(gds))
    fault = layout.cell(top)
    fault.shapes(layout.layer(*METAL2)).insert(db.Box(2200000, 4600000, 2210000, 4600500))
    fault.shapes(layout.layer(*METAL2)).insert(db.Box(2200000, 4600600, 2210000, 4601100))
    path = scratch / "spacing_fault.gds"
    layout.write(str(path), options())
    control = run(["drc", str(path), "--deck", "gf180mcu", "--top", top, "--engine", "klayout", "--pdk", "gf180mcuD",
                   "--pdk-root", str(pdk_root.parent), "--deck-var", "variant=D", "--deck-var", "decks=all",
                   "--deck-var", "threads=1", "--timeout-s", "480"], codes=(0, 3))
    spacing = {rule: n for rule, n in control["rule_counts"].items() if n and rule.startswith("M2.")}
    if not spacing or any(rule in control["rule_counts"] and control["rule_counts"][rule] != counts.get(rule, 0)
                          for rule in counts):
        raise ValueError(f"the Metal2 spacing fault escaped the native deck: {control['rule_counts']}")
    return {"status": "density_only" if counts else "clean", "violations": sum(counts.values()), "rule_counts": counts,
            "declared_categories": len(report["coverage"]["rule_categories"]),
            "deck": report["provenance"]["deck"]["content_hash"],
            "control": {"fault": "two Metal2 lines 0.1 um apart at (2200, 4600) um", "rules": spacing}}


def curated_drc(gds, top):
    report = run(["drc", str(gds), "--deck", "gf180mcu", "--top", top], codes=(0, 3))
    counts = {rule: n for rule, n in report["rule_counts"].items() if n}
    if set(counts) - DENSITY:
        raise ValueError(f"{top}: curated DRC {report['status']} {counts}")
    return {"status": report["status"], "violations": sum(counts.values()), "rule_counts": counts,
            "rules": len(report["coverage"]["rules_checked"])}


# ---------------------------------------------------------------- loading

# spec/selection-readout.md, "Numerical acceptance": the added-current allocation per measurement class.
ALLOCATION_PA = {
    "fet": ("FET drain, gate or body", 0.005, "dc"), "fet_substrate": ("FET drain, gate or body", 0.005, "dc"),
    "diode": ("Area diode I-V", 0.005, "dc"),
    "moscap": ("Area MOS C-V", 3.5, "ac"), "moscap_substrate": ("Area MOS C-V", 3.5, "ac"),
    "moscap_body": ("Overlap MOS C-V", 18, "ac"), "moscap_substrate_body": ("Overlap MOS C-V", 18, "ac"),
    "mim": ("MIM C-V", 4.1, "ac"),
    "pres": ("Precision poly R", 4.9, "ac"), "meander": ("Metal line R", 13, "ac"), "via_chain": ("Via-chain R", 74, "ac"),
    "ro": ("RO VRO current", 100000, "dc"),
}


def per_branch():
    """The committed single-switch controls at their worst condition: the DC
    terminal current with the deck's off controls (sim/switch-loading/measurements.csv,
    PMOS gate 3.3 V) and the AC magnitude of one branch (ac-loading.csv)."""
    import csv
    dc = [r for r in csv.DictReader((ROOT / "sim/switch-loading/measurements.csv").open())
          if float(r["pmos_gate_v"]) == 3.3 and float(r["far_v"]) == 3.3]
    worst = max(dc, key=lambda r: abs(float(r["terminal_a"])))
    ac = [r for r in csv.DictReader((ROOT / "sim/switch-loading/ac-loading.csv").open()) if r["branches"] == "1"]
    worst_ac = max(ac, key=lambda r: float(r["magnitude_pa"]))
    return {"dc_a": float(worst["terminal_a"]), "dc_condition": {k: worst[k] for k in ("process", "temperature_c", "far_v", "pmos_gate_v")},
            "ac_pa": float(worst_ac["magnitude_pa"]), "ac_condition": {k: worst_ac[k] for k in ("process", "temperature_c", "far_v")}}


def population(model, interface):
    """Every off branch a selected terminal looks into, from the extracted tree:
    on each of its buses, the isolation switches of the other banks on that bus
    and the other member switches of its own bank; the same on the sense bus for
    a shared-contact class. Per class: the worst code, the count, the loading the
    committed per-branch controls give for that count, and the allocation."""
    banks_on, members_on = {}, {}
    for switch in model["switches"]:
        for label in (switch["a"], switch["b"]):
            m = re.match(r"^([FS][1-4])_B(\d{2})$", label)
            if m:
                bus, bank = m[1], int(m[2])
                other = switch["b"] if label == switch["a"] else switch["a"]
                if re.match(rf"^{bus}@\d{{2}}$", other):
                    banks_on.setdefault(bus, set()).add(bank)
                else:
                    members_on[bank, bus] = members_on.get((bank, bus), 0) + 1
    per = per_branch()
    out = {}
    for code, entry in sorted(interface["codes"].items(), key=lambda kv: int(kv[0])):
        name = entry.get("class")
        if name not in ALLOCATION_PA or not entry.get("pins"):
            continue
        shared = interface["classes"][name]["sense_contact"] == "shared"
        for address, pins in entry["pins"].items():
            bank = int(address) >> interface["addressing"]["bank_shift"]
            count, detail = 0, {}
            for pin in pins:
                side, pair = pin[0], pin[1]
                buses = [f"{side}{pair}"] + ([f"S{pair}"] if side == "F" and shared else [])
                for bus in buses:
                    off = (len(banks_on.get(bus, ())) - 1) + (members_on.get((bank, bus), 0) - 1)
                    detail[bus] = {"isolation_off": len(banks_on.get(bus, ())) - 1, "member_off": members_on.get((bank, bus), 0) - 1}
                    count += off
            current = out.get(name)
            if current is None or count > current["worst"]["off_branches"]:
                label, allocation, kind = ALLOCATION_PA[name]
                loading = count * (abs(per["dc_a"]) * 1e12 if kind == "dc" else per["ac_pa"])
                out[name] = {"class": name, "measurement": label, "allocation_pa": allocation, "kind": kind,
                             "worst": {"code": int(address), "bank": f"{bank:02d}", "pins": list(pins), "off_branches": count,
                                       "by_bus": detail},
                             "loading_pa": round(loading, 4), "ratio": round(loading / allocation, 1),
                             "verdict": "within" if loading <= allocation else "miss",
                             "sign": "into the instrument" if per["dc_a"] < 0 else "out of the instrument"}
    return {"per_branch": per, "banks_on": {bus: len(v) for bus, v in sorted(banks_on.items())}, "classes": out}
