"""Measure the RO_READ pad transfer and fixture release with the emitted pad wiring."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import tempfile

from assemble import digest
from measure_receiver_mode import receiver_cards

HERE = Path(__file__).resolve().parent


PAD_ANALYSIS = """dc VSET 0 3.3 0.01
wrdata dc.dat v(pkg) v(read) v(readb)
tran 20n 151u
wrdata release.dat v(pkg) v(read) v(readb)"""


RELEASE_FIXTURE = """VSET ext 0 3.3
VEN ena 0 PWL(0 3.3 1u 3.3 1.001u 0)
Sdrive ext pkg ena 0 fixture
.model fixture SW(Ron=10 Roff=1e15 Vt=1.65 Vh=0.01)
Cfixture pkg 0 100p
Ileak 0 pkg 100n"""


def pad_deck(corner, temperature, pdk, cards, analysis=PAD_ANALYSIS, fixture=RELEASE_FIXTURE):
    models = pdk / "libs.tech/ngspice"
    cells = pdk / "libs.ref/gf180mcu_fd_sc_mcu7t5v0/spice/gf180mcu_fd_sc_mcu7t5v0.spice"
    return f"""GF180 RO_READ pad transfer and release
.include "{models}/design.ngspice"
.lib "{models}/sm141064.ngspice" {corner}
.include "{cells}"
.param sw_stat_global=0
.temp {temperature}
VLOGIC vc 0 3.3
{fixture}
{cards}
.control
set wr_vecnames
set wr_singlescale
{analysis}
quit
.endc
.end
"""


def measure(corner, temperature, pdk, cards, engine):
    deck = pad_deck(corner, temperature, pdk, cards)
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        (work / "pad.cir").write_text(deck)
        simulation = subprocess.run(
            [engine, "-b", "pad.cir"], cwd=work, capture_output=True, text=True
        )
        def samples(name):
            if simulation.returncode or not (work / name).is_file():
                raise ValueError(simulation.stderr[-3000:] + simulation.stdout[-1000:])
            return [tuple(map(float, row.split())) for row in (work / name).read_text().splitlines()[1:]]
        dc, released = samples("dc.dat"), samples("release.dat")

    def low(row):
        return row[2] <= 0.33 and row[3] >= 2.97

    def high(row):
        return row[2] >= 2.97 and row[3] <= 0.33

    if len(dc) != 331 or not low(dc[0]) or not high(dc[-1]) or not high(released[0]) or not low(released[-1]):
        raise ValueError(f"Missing input range or release at {corner}, {temperature} °C")
    low_end = next(i for i, row in enumerate(dc) if not low(row)) - 1
    high_start = max(i for i, row in enumerate(dc) if not high(row)) + 1
    settled = max(i for i, row in enumerate(released) if not low(row)) + 1
    return {
        "corner": corner, "temperature_c": temperature,
        "low_through_pin_v": dc[low_end][1], "high_from_pin_v": dc[high_start][1],
        "release_to_valid_low_us": (released[settled][0] - 1.001e-6) * 1e6,
        "released_steady_v": released[-1][1],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--spef", type=Path, default=HERE / "device-carrier/receiver.spef")
    args = parser.parse_args()
    if "ngspice-46 " not in subprocess.check_output([args.ngspice, "--version"], text=True):
        raise ValueError("Use ngspice 46 for these GF180 I/O models")
    pdk = args.pdk.resolve()
    cards = receiver_cards(pdk, args.reference, args.spef)
    cases = [(c, temp) for c in ("typical", "ss", "ff") for temp in (-40, 25, 125)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(lambda case: measure(*case, pdk, cards, args.ngspice), cases))
    report = {
        "logic_v": 3.3, "external_load_pf": 100, "leakage_into_pin_na": 100,
        "fixture_drive_ohm": 10, "dc_driver_step_v": 0.01, "passive_sections": "typical",
        "internal_low_max_v": 0.33, "internal_high_min_v": 2.97,
        "engine": "ngspice-46", "reference_sha256": digest(args.reference),
        "spef_sha256": digest(args.spef),
        "mos_model_sha256": digest(pdk / "libs.tech/ngspice/sm141064.ngspice"),
        "pad_library_sha256": digest(pdk / "libs.ref/gf180mcu_fd_io/spice/gf180mcu_fd_io.spice"),
        "cases": rows,
    }
    args.report.write_text(json.dumps(report, indent=2) + "\n")
