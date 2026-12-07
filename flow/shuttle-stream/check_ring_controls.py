"""Name the routed enable nets that select each oscillator address's Kelvin paths.

`check_ring_return.py` closes the extracted transmission gates of selector
masters `sw_bank_30` and `sw_bank_62` with ideal levels on their control pins.
This check reads the route archive of the decoder stage and requires that, for
every oscillator address, the controller's bank and member enable nets and
their complements reach those pins of that master, each carrying a route. The
probe of that stage holds every fixed net one conductor over its declared
terminals; nothing is traced on the mask here.
"""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re

from check_ring_return import CODES

FLOW = Path(__file__).resolve().parent
ARCHIVE = FLOW / "device-carrier/decoder-routes.def.gz"
STAGE = FLOW / "device-carrier/decoder-routes-carrier.json"
TERMINAL = re.compile(r"\(\s*(\S+)\s+(\S+)\s*\)")


def nets(text):
    """Every net of a DEF's NETS section: its terminals and whether it carries a route."""
    block = re.search(r"^NETS \d+ ;\n(.*?)^END NETS", text, re.M | re.S)[1]
    starts = [m.start() for m in re.finditer(r"\n\s*-\s", "\n" + block)]
    found = {}
    for start, stop in zip(starts, [*starts[1:], len(block)]):
        entry = block[start:stop].strip()
        head = re.split(r"\n\s*\+ ", entry, 1)[0]
        found[re.match(r"-\s*(\S+)", head)[1]] = {
            "terminals": TERMINAL.findall(head),
            "wired": bool(re.search(r"\n\s*\+ (?:ROUTED|FIXED) ", entry)),
        }
    return found


def enables(bank, member):
    """The controller nets that switch one address's bank and member gates, by master pin."""
    return (
        (f"bank_enable[{bank}]", "ben"),
        (f"bank_enable_b[{bank}]", "ben_b"),
        (f"member_enable[{member}]", f"men{member:02d}"),
        (f"member_enable_b[{member}]", f"men_b{member:02d}"),
    )


def check_controls(found):
    """Require the four enable nets of every oscillator address routed from the controller to its master."""
    table = {}
    for code in CODES:
        bank, member = divmod(code, 16)
        master = f"sw_bank_{bank}"
        row = {}
        for net, pin in enables(bank, member):
            if net not in found:
                raise ValueError(f"Address {code} has no {net} net")
            if ("ctrl", net) not in found[net]["terminals"]:
                raise ValueError(f"{net} does not leave the controller for address {code}")
            if (master, pin) not in found[net]["terminals"]:
                raise ValueError(f"{net} does not reach {master}.{pin} for address {code}")
            if not found[net]["wired"]:
                raise ValueError(f"{net} carries no route for address {code}")
            row[pin] = net
        table[str(code)] = row
    return table


def refusal(check, *args):
    try:
        check(*args)
    except ValueError as error:
        return str(error)
    raise ValueError("A faulty netlist passed the routed-controls check")


def control_faults(text):
    """Four edits of the decoder stage's netlist. Each must be refused."""
    def edited(name, change):
        entry = re.search(rf"^\s*- {re.escape(name)} .*?(?=^\s*- |^END NETS)", text, re.M | re.S)[0]
        return nets(text.replace(entry, change(entry), 1))

    def drop_terminal(entry):
        return entry.replace("( sw_bank_30 men07 ) ", "", 1)

    def unwire(entry):
        return re.match(r"\s*- [^\n]*\+ USE SIGNAL", entry)[0] + " ;\n"

    def orphan(entry):
        return entry.replace("( ctrl member_enable[2] ) ", "", 1)

    def retarget(entry):
        return entry.replace("( sw_bank_30 men03 )", "( sw_bank_31 men03 )", 1)

    faults = {
        "sw_bank_30 men07 dropped from member_enable[7]": ("member_enable[7]", drop_terminal),
        "route removed from bank_enable_b[62]": ("bank_enable_b[62]", unwire),
        "controller terminal dropped from member_enable[2]": ("member_enable[2]", orphan),
        "member_enable[3] retargeted from sw_bank_30 to sw_bank_31": ("member_enable[3]", retarget),
    }
    return {name: refusal(check_controls, edited(net, change)) for name, (net, change) in faults.items()}


def run(archive, stage):
    """Check the committed route archive of the decoder stage against its stage record.

    The archive holds the 582 nets the stage's router was given: the 492 fixed
    before it and the 90 decoder nets it closed. The stream DEF it fixed them
    into, `def_sha256`, is in the artifact broker."""
    raw = archive.read_bytes()
    record = json.loads(stage.read_text())
    found = hashlib.sha256(raw).hexdigest()
    if found != record["routes_sha256"]:
        raise ValueError(
            f"Decoder route archive {found[:16]}… is not the recorded {record['routes_sha256'][:16]}…"
        )
    text = gzip.decompress(raw).decode()
    nets_found = nets(text)
    if len(nets_found) != record["route"]["fixed_nets_kept"] + record["route"]["routed_nets"]:
        raise ValueError("The archive does not hold the stage's fixed and routed nets")
    return {"routes_sha256": found, "def_sha256": record["def_sha256"], "gds_sha256": record["gds_sha256"],
            "nets": len(nets_found), "controls": check_controls(nets_found),
            "refused_controls": control_faults(text)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--stage", type=Path, default=STAGE)
    args = parser.parse_args()
    print(json.dumps(run(args.archive, args.stage), indent=2))
