"""The analog selection bus interface (issue #90, PR 1).

Every structure macro (#83-#88), the switch banks (#90) and the top netlist
(#91) draw their force/sense pins against `bus-interface.json`. The file is
derived here from the ratified spec -- the pad order in `spec/die-plan.md`,
the terminal-to-pair table in `spec/selection-readout.md` and the per-code
status in `spec/structure-map.md` -- plus the routing facts read from the
pinned gf180mcuD deck. `python3 -m layout.selection.bus_interface --check`
replays it and fails on any byte difference. Prose: README.md beside it.
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
JSON = HERE / "bus-interface.json"

OPEN_PDKS_COMMIT = "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
ADDRESS_WIDTH = 10
BANK_SHIFT = 4
PIN_ADDRESS_MAX = 999
# Codes removed from the build, each with the reason the family's README
# records. A cut code keeps its address reserved and has no pins.
NPFET_01V8_UNCONFIRMED = "npfet_01v8 reading unconfirmed; the map forbids generating it before the source review"
CUT = {code: NPFET_01V8_UNCONFIRMED for code in (418, 427, 428, 429)}
RESERVED = {0: "Low-bank code 0 opens every branch.",
            **{code: "Codes 494-509 are reserved." for code in range(494, 510)}}
CALIBRATION = {510: "open", 511: "short"}

KELVIN = (("FT", "F1"), ("ST", "S1"), ("FB", "F2"), ("SB", "S2"))
KELVIN_SOURCE = ("Precision resistors, metal and via chains: F1/S1 at the top end and F2/S2 at the "
                 "bottom end, with independent sense contacts inside the force connections.")
CLASSES = {
    "fet": dict(
        worksheets=("FETModules", "ISOFETs"), sense_contact="shared", replica=False,
        terminals=(("D", "F1"), ("G", "F2"), ("S", "F3"), ("B", "F4")),
        unconnected_roles=("X",),
        source="Array p-channel and isolated FET: pair 1 D, 2 G, 3 S, 4 B, the body an N-well or LVPWELL of the "
               "device's own, never the substrate. The isolated module's fifth source label X stays unconnected.",
    ),
    "fet_substrate": dict(
        worksheets=("FETModules",), sense_contact="shared", replica=False,
        terminals=(("D", "F1"), ("G", "F2"), ("S", "F3")), vss_roles=("B",),
        source="Array n-channel FET: pair 1 D, 2 G, 3 S. The body is the p-substrate, tied to VSS on the bank's "
               "one VSS pad, so there is no pair 4.",
    ),
    "moscap": dict(
        worksheets=("MOSCAPs",), sense_contact="shared", replica=False,
        terminals=(("G", "F1"), ("SDB", "F2")),
        source="MOS capacitors: pair 1 gate, 2 common S/D; the body is strapped to S/D at the cell, "
               "on an isolated N-well for a p-channel plate.",
    ),
    "moscap_substrate": dict(
        worksheets=("MOSCAPs",), sense_contact="shared", replica=False,
        terminals=(("G", "F1"),), vss_roles=("SDB",),
        source="N-channel MOS capacitors: pair 1 gate. The strapped S/D/B is the p-substrate and stays at VSS.",
    ),
    "moscap_body": dict(
        worksheets=("MOSCAPs", "MOSCAPOVLs"), sense_contact="shared", replica=False,
        terminals=(("G", "F1"), ("SD", "F2"), ("B", "F3")),
        source="MOS and overlap capacitors: pair 1 gate, 2 common S/D, 3 body when separate. "
               "A separate body is a p-channel N-well, which is isolated from the substrate.",
    ),
    "moscap_substrate_body": dict(
        worksheets=("MOSCAPOVLs",), sense_contact="shared", replica=False,
        terminals=(("G", "F1"), ("SD", "F2")), vss_roles=("B",),
        source="N-channel overlap capacitors: pair 1 gate, 2 common S/D. "
               "The body terminal is the p-substrate and stays at VSS, so there is no pair 3.",
    ),
    "diode": dict(
        worksheets=("AreaDiodes",), sense_contact="shared", replica=False,
        terminals=(("A", "F1"), ("C", "F2")),
        source="Diodes and MIM: pair 1 anode/top, 2 cathode/bottom.",
    ),
    "mim": dict(
        worksheets=("AreaMIMC", "PeriMIMC"), sense_contact="shared", replica=False,
        terminals=(("A", "F1"), ("C", "F2")),
        source="Diodes and MIM: pair 1 anode/top, 2 cathode/bottom.",
    ),
    "pres": dict(worksheets=("PrRES",), sense_contact="separate", replica=True,
                 terminals=KELVIN, source=KELVIN_SOURCE),
    "meander": dict(worksheets=("ResMet",), sense_contact="separate", replica=False,
                    terminals=KELVIN, source=KELVIN_SOURCE),
    "via_chain": dict(worksheets=("VDaisy",), sense_contact="separate", replica=False,
                      terminals=KELVIN, source=KELVIN_SOURCE),
    "ro": dict(
        worksheets=("ROSC",), sense_contact="shared", replica=True,
        terminals=(("VRO", "F1"), ("VSS", "F2")),
        source="Ring oscillators: pair 1 forces/senses VRO, pair 2 returns/senses local ground. RO_EN and the divided output are not bus pins.",
    ),
    "calibration": dict(
        worksheets=(), sense_contact="separate", replica=False, terminals=KELVIN,
        source="Codes 510 and 511 select open and short calibration structures with matched wiring on the two Kelvin terminals.",
    ),
}

BUSES = (
    ("F1", 0, "force", 1), ("S1", 1, "sense", 1),
    ("F2", 2, "force", 2), ("S2", 3, "sense", 2),
    ("F3", 4, "force", 3), ("S3", 5, "sense", 3),
    ("F4", 6, "force", 4), ("S4", 7, "sense", 4),
    ("GUARD", 8, "guard", None),
)
# Each F/S pair is adjacent (its two nets are equipotential) and every bus
# has GUARD on its other side, which is the geometry the shared-guard
# analysis in spec/selection-readout.md assumes.
TRACK_ORDER = ("GUARD", "F1", "S1", "GUARD", "F2", "S2", "GUARD", "F3", "S3", "GUARD", "F4", "S4", "GUARD")

METAL_RULES = {
    "Metal2": dict(min_width_um=0.28, min_space_um=0.28, space_to_wide_um=0.3, min_area_um2=0.1444,
                   thickness_nm=550, z_start_nm=2010,
                   rule_ids=dict(min_width="M2.1", min_space="M2.2a", space_to_wide="M2.2b", min_area="M2.3")),
    "Metal3": dict(min_width_um=0.28, min_space_um=0.28, space_to_wide_um=0.3, min_area_um2=0.1444,
                   thickness_nm=550, z_start_nm=3160,
                   rule_ids=dict(min_width="M3.1", min_space="M3.2a", space_to_wide="M3.2b", min_area="M3.3")),
}


def map_rows():
    rows = {}
    for line in (ROOT / "spec/structure-map.md").read_text().splitlines():
        fields = [field.strip() for field in line.strip("|").split("|")]
        if len(fields) == 7 and fields[0].isdigit():
            code = int(fields[0])
            if code in rows:
                raise ValueError(f"code {code} appears twice in the structure map")
            rows[code] = fields
    return rows


def classify(worksheet, target):
    if worksheet == "ISOFETs":
        return "fet"
    if worksheet == "FETModules":
        # An array n-channel body is the chip's p-substrate (spec/structure-map.md: a substrate body stays
        # at VSS); a p-channel body is its own N-well with a per-code pad. A dropped row names no GF180
        # device and takes the well class.
        return "fet_substrate" if target.startswith("nfet_") else "fet"
    if worksheet in ("MOSCAPs", "MOSCAPOVLs"):
        # Only an n-channel body is the chip's p-substrate (spec/structure-map.md:
        # a substrate body stays at VSS); a p-channel body is its own N-well. A
        # dropped row names no GF180 device and takes the well classes.
        name = "moscap_substrate" if target.startswith("nfet_") else "moscap"
        # An overlap capacitor always brings its body out; a plate only when the row says so.
        return name + "_body" if worksheet == "MOSCAPOVLs" or "separate body" in target else name
    for name, spec in CLASSES.items():
        if worksheet in spec["worksheets"]:
            return name
    raise ValueError(f"no bus class for worksheet {worksheet}")


def addresses(code, name):
    return (code, code + 512) if CLASSES[name]["replica"] else (code,)


def pins(name, code):
    by_address = {}
    for a in addresses(code, name):
        if a > PIN_ADDRESS_MAX:
            raise ValueError(f"code {code}: address {a} has no pin name. A pin address is written in exactly three "
                             f"decimal digits (at most {PIN_ADDRESS_MAX}), so a class with a replica takes codes up to "
                             f"{PIN_ADDRESS_MAX - 512}")
        by_address[str(a)] = [f"{bus}_{a:03d}" for _, bus in CLASSES[name]["terminals"]]
    return by_address


def bank_bus(bus, bank):
    return f"{bus}_B{bank:02d}"


def build():
    rows = map_rows()
    codes = {str(code): {"status": "reserved", "note": note} for code, note in RESERVED.items()}
    for code, fields in sorted(rows.items()):
        name = classify(fields[1].split("!")[0], fields[-1])
        if fields[-1].startswith(("Dropped", "Cut")):
            codes[str(code)] = {"status": "dropped", "class": name, "reason": fields[-1]}
        elif code in CUT:
            codes[str(code)] = {"status": "cut", "class": name, "reason": CUT[code]}
        else:
            codes[str(code)] = {"status": "built", "class": name, "pins": pins(name, code)}
    for code, wiring in CALIBRATION.items():
        codes[str(code)] = {"status": "calibration", "class": "calibration", "wiring": wiring,
                            "pins": pins("calibration", code)}
    classes = {}
    for name, spec in CLASSES.items():
        entry = {"worksheets": list(spec["worksheets"]), "sense_contact": spec["sense_contact"],
                 "replica": spec["replica"],
                 "terminals": [{"role": role, "bus": bus} for role, bus in spec["terminals"]]}
        for key in ("unconnected_roles", "vss_roles"):
            if spec.get(key):
                entry[key] = list(spec[key])
        entry["source"] = spec["source"]
        classes[name] = entry
    return {
        "schema_version": 1,
        "_comment": [
            "Analog selection bus interface (issue #90, PR 1): the contract every structure",
            "macro (#83-#88), the switch banks (#90) and the top netlist (#91) draw their",
            "force/sense pins against. Derived by layout/selection/bus_interface.py from",
            "the files in `sources`; do not edit by hand. Replay with",
            "`python3 -m layout.selection.bus_interface --check`. Prose: README.md.",
        ],
        "sources": {
            "structure_map": "spec/structure-map.md",
            "selection_readout": "spec/selection-readout.md",
            "die_plan": "spec/die-plan.md",
            "selector": "rtl/selector.v",
            "open_pdks_commit": OPEN_PDKS_COMMIT,
            "rules_source": "gf180mcuD/libs.tech/klayout/tech/drc/rule_decks/{metal,metaltop}.rb, variant D (5LM, top metal 11K)",
            "pad_lef": "gf180mcu_fd_io__asig_5p0.lef",
        },
        "addressing": {
            "bits": ADDRESS_WIDTH,
            "code": "addr[8:0]",
            "replica": "addr[9]",
            "bank": "addr[9:4]",
            "member": "addr[3:0]",
            "bank_shift": BANK_SHIFT,
            "bank_count": 64,
            "member_count": 16,
        },
        "pad": {
            "cell": "gf180mcu_fd_io__asig_5p0",
            "pin": "ASIG5V",
            "core_access": {"layer": "Metal2", "gds": [36, 0], "fingers": 8,
                            "finger_width_um": 2.54, "finger_pitch_um": 5.68},
        },
        "buses": [{"name": n, "analog_pad": p, "side": s, "pair": k} for n, p, s, k in BUSES],
        "tracks": {
            "pin_layer": {"name": "Metal2", "gds": [36, 0]},
            "trunk_layer": {"name": "Metal3", "gds": [42, 0]},
            "stub_via": {"name": "Via2", "gds": [38, 0], "size_um": 0.26},
            "width_um": 1.0,
            "space_um": 4.0,
            "pitch_um": 5.0,
            "order": list(TRACK_ORDER),
            "direction": "track index increases with the analog pad index along the north edge",
            "rules": METAL_RULES,
        },
        "naming": {
            "pad_net": "{bus}",
            "bank_bus_net": "{bus}_B{bank:02d}",
            "dut_pin": "{bus}_{address:03d}",
            "address_is": "the 10-bit selection address; a replica lives at its code + 512",
            "address_bound": "a pin name carries exactly three decimal digits, so a pin address is at most 999 although the ten-bit address reaches 1023; a class with a replica takes codes up to 487",
        },
        "classes": classes,
        "codes": {k: codes[k] for k in sorted(codes, key=int)},
    }


def _render(value, indent):
    """JSON with short values inline and one line per key or list item, except
    `codes`: the whole map is one compact line. It is 512 generated entries; the
    file is a byte-replayed artifact (`--check`) and the reviewable record of a
    cut is `CUT` in this module, so the map is not spread over the file."""
    pad = " " * indent
    inline = json.dumps(value, ensure_ascii=False)
    if not isinstance(value, (dict, list)) or len(inline) <= 100:
        return inline
    if isinstance(value, list):
        return "[\n" + ",\n".join(f"{pad}  {_render(v, indent + 2)}" for v in value) + f"\n{pad}]"
    items = [f'{pad}  {json.dumps(k)}: ' + (json.dumps(v, ensure_ascii=False) if k == "codes" else _render(v, indent + 2))
             for k, v in value.items()]
    return "{\n" + ",\n".join(items) + f"\n{pad}}}"


def dumps(interface):
    return _render(interface, 0) + "\n"


def write(path=JSON):
    path.write_text(dumps(build()), encoding="utf-8")


def load(path=JSON):
    return json.loads(path.read_text(encoding="utf-8"))


def connected_addresses(interface):
    return {int(a) for entry in interface["codes"].values() for a in entry.get("pins", {})}


def replica_codes(interface):
    """Primary codes whose class places a second specimen at code + 512."""
    return frozenset(int(code) for code, entry in interface["codes"].items()
                     if str(int(code) + 512) in entry.get("pins", {}))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Replay or rewrite layout/selection/bus-interface.json.")
    parser.add_argument("--check", action="store_true", help="replay and compare with the committed file")
    parser.add_argument("-o", "--output", type=Path, default=JSON)
    args = parser.parse_args(argv)
    expected = dumps(build()).encode("utf-8")
    if args.check:
        if args.output.read_bytes() != expected:
            print(f"{args.output} differs from the spec-derived interface; regenerate it", file=sys.stderr)
            return 1
        return 0
    args.output.write_bytes(expected)
    return 0


if __name__ == "__main__":
    sys.exit(main())
