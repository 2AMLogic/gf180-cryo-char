"""Place the extracted selection_top metal R/C network on the selection bench."""

import re


def circuit_cards(netlist):
    """Unfold the SPICE writer's continuation lines inside the one extracted cell."""
    body = re.search(r"^\.SUBCKT selection_top\b.*?\n(.*?)^\.ENDS selection_top$", netlist, re.M | re.S | re.I)
    if body is None:
        raise ValueError("missing extracted selection_top")
    cards = []
    for line in body[1].splitlines():
        if line.startswith("+"):
            if cards:  # Before the first device these are subcircuit pins.
                cards[-1].extend(line[1:].split())
        elif line and not line.startswith("*"):
            if line[0] not in "XRC":
                raise ValueError(f"unexpected extracted card {line}")
            cards.append(line.split())
    return cards


def routed_bench(report, netlist, preamble):
    """Keep the extractor's star resistances, ground C and pairwise coupling.

    Bank-local supplies and member controls are driven together by design.
    Each distinct bank enable hub is identified through the R leg of the
    transistor it controls, since repeated labels acquire writer suffixes.
    """
    pex = report["parasitics"]
    if (pex["integrity"]["nets_with_findings"] or pex["metals_without_coefficient"]
            or pex["overlap_pairs_without_coefficient"]):
        raise ValueError("incomplete selection_top parasitic extraction")
    cards = circuit_cards(netlist)
    hubs = {c[1]: c[2] for c in cards if c[0].startswith("R")}
    devices = {d["name"]: d for d in report["devices"]}
    enable = {}
    counts = dict(X=0, R=0, C=0)
    for card in cards:
        kind = card[0][0]
        counts[kind] += 1
        if kind != "X":
            continue
        device = devices[card[0][1:]]
        gate = device["nets"]["g"]
        if gate in ("ben", "ben_b"):
            local, = [n for n in (device["nets"]["d"], device["nets"]["s"]) if re.fullmatch(r"[FS][1-4]_B\d\d", n)]
            hub = hubs[card[2]]
            control = gate + local[-2:]
            if enable.setdefault(hub, control) != control:
                raise ValueError(f"{hub} controls multiple banks")
    expected = dict(X=len(devices), R=pex["r_count"] + len(pex["substrate_dc_tie"]["nets"]),
                    C=pex["c_count"] + pex["cc_count"])
    if counts != expected or len(enable) != len(set(enable.values())) or len(enable) != preamble.count("Vben"):
        raise ValueError(f"incomplete extracted circuit or bank control mapping: {counts}, {len(enable)} controls")

    def node(name):
        if name in enable:
            return enable[name]
        if name == "vsubs":  # Powered substrate at VSS, including the AC analysis.
            return "vss"
        if re.fullmatch(r"(?:men(?:_b)?\d\d|vdd|vss)(?:\$\d+)?", name):
            return name.split("$")[0]
        if re.fullmatch(r"F[1-4]_\d{3}\|S[1-4]_\d{3}", name):
            return name.split("|")[0]
        return name.replace("$", "_dup").replace("|", "_strap_")

    lines = [preamble.rstrip(), "* Routed metal R, ground C and vertical coupling from klt extract --parasitics.",
             "Vguard GUARD 0 0"]
    for i, card in enumerate(cards):
        kind = card[0][0]
        last = 5 if kind == "X" else 3
        lines.append(" ".join([f"{kind}pex{i}", *(node(n) for n in card[1:last]), *card[last:]]))
    return "\n".join(lines) + "\n"
