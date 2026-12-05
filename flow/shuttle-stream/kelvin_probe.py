"""The twelve four-terminal metal and via specimens and their carrier connections."""

from collections import defaultdict

import klayout.db as db

from layout import lef
from selection_power import LAYERS


BANK = "dut_meander_via_bank"
CODES = (465, 466, 467, 468, 471, 472, 473, 474, 478, 479, 480, 481)
PORTS = {f"{pin}_{code}": code for code in CODES for pin in ("F1", "F2", "S1", "S2")}


def verify_bank(layout, bank, lef_dir):
    """Read intrinsic conductivity and require every router port to land on its own label."""
    # On the GF180D 5LM stack, Metal5 (81/0) is the 11K top metal.
    graph = db.LayoutToNetlist("kelvin_bank", layout.dbu)
    regions = {}
    for layer in LAYERS:
        region = db.Region(bank.cell.begin_shapes_rec(layout.layer(layer, 0))).merged()
        regions[layer] = region
        graph.register(region, str(layer))
        graph.connect(region)
    for lower, upper in zip(LAYERS, LAYERS[1:]):
        graph.connect(regions[lower], regions[upper])
    graph.extract_netlist()
    labels = {
        sh.text.string: db.Point(sh.text.x, sh.text.y)
        for sh in bank.cell.shapes(layout.layer(36, 10)).each()
        if sh.is_text()
    }
    contacts = lef.parse_macros(lef_dir / (BANK + ".lef"))[BANK]["pins"]
    if set(contacts) != set(labels) or set(labels) != set(PORTS):
        raise ValueError("Expected four independent access names on each of twelve meanders")
    ports = db.Region()
    groups = defaultdict(set)
    for name, pt in labels.items():
        pin = contacts[name]
        if len(pin) != 1 or pin[0][:2] != ("Metal2", "RECT"):
            raise ValueError(f"Expected one Metal2 access on {name}")
        box = db.Box(*pin[0][2])
        if not box.contains(pt) or not (db.Region(box) - regions[36]).is_empty():
            raise ValueError(f"Kelvin port {name} misses its original labelled metal")
        ports.insert(box.transformed(bank.trans))
        conductor = graph.probe_net(regions[36], pt)
        if conductor is None:
            raise ValueError(f"No bank metal at {name}")
        groups[conductor.cluster_id].add(name)
    expected = {frozenset(n for n, c in PORTS.items() if c == code) for code in CODES}
    if {frozenset(m) for m in groups.values()} != expected or ports.merged().count() != 48:
        raise ValueError("Intrinsic Kelvin conductors or separate access rectangles changed")
    return ports


def four_terminal_sites(routed, components):
    """Require four separate carrier conductors at every routed Kelvin specimen.

    `components` gives, for each net, the conductors found at its terminals on
    an extraction that cuts the resistor bodies. A force wire joined to a sense
    wire ahead of the specimen would put two terminals on one conductor."""
    sites = 0
    for code in CODES:
        names = sorted(name for name, site in PORTS.items() if site == code)
        if not routed.intersection(names):
            continue
        if not routed.issuperset(names):
            raise ValueError(f"Kelvin specimen {code} has an unrouted terminal")
        conductors = {}
        for name in names:
            if len(components[name]) != 1:
                raise ValueError(f"Open Kelvin connection {name}")
            (net,) = components[name]
            other = conductors.setdefault(net, name)
            if other != name:
                raise ValueError(
                    f"Kelvin connection {name} is joined to {other} ahead of the specimen"
                )
        sites += 1
    return sites


def every_site(sites):
    """Refuse a stream that connects only some of the twelve specimens."""
    if sites != len(CODES):
        raise ValueError(f"Only {sites} of {len(CODES)} Kelvin specimens are connected")
    return sites
