"""The record half that `isofet_antenna.py`, `isofet_windows.py` and `decoder_antenna.py` share.

Each of the three repair stages ends with the same scaffolding around a record of
its own: `checked_stage` reads the stage directory against its build record, the
carrier probe and the native metal and via decks; `antenna_decks` reads the
antenna deck on the repaired and the parent stream against the parent record;
`dummy_decks` reads the dummy metal decks where the stage records them; and
`command_line` is the `build` and `record` command line. Each takes what differs
between the stages: the fixed nets the probe must connect, the carrier its parent
is named as in one refusal, and whether the stage refuses a marker on its own
antenna deck or keeps the markers that remain.

`repair_carrier_antenna.py` and `repair_carrier_power.py` write the earlier
record shape and keep their own checks. `decoder_routes.py` is bound by digest to
its record and stays as recorded. This is a sibling of `carrier_repair.py` rather
than a part of it: it reads a deck through `isofet_routes.deck_report`, and
`isofet_routes` imports `repair_carrier_antenna`, which imports `carrier_repair`."""

import argparse
import json
from pathlib import Path

from assemble import digest
from isofet_routes import deck_report

CATEGORIES = 52
ANTENNA = 24
DUMMY_CATEGORIES = 15


def checked_stage(out, interfaces, decks, fixed):
    """The stage's build record, candidate GDS, carrier probe and native metal and via report.

    Refuses a stage directory that holds other streams than its build record, a
    probe of another stream or one that connects fewer than the `fixed` nets of the
    carrier, and a metal or via deck with another rule count or a marker."""
    built = json.loads((out / "build.json").read_text())
    gds, definition = out / "candidate.gds", out / "candidate.def"
    if digest(gds) != built["gds_sha256"] or digest(definition) != built["def_sha256"]:
        raise ValueError("The stage directory does not hold the streams of its build record")
    probe = json.loads(Path(interfaces).read_text())
    if probe["gds_sha256"] != built["gds_sha256"]:
        raise ValueError("The probe describes another stream")
    if probe["signal_nets_physically_connected"] != fixed:
        raise ValueError(
            f"The probe connects {probe['signal_nets_physically_connected']} of the {fixed} fixed nets"
        )
    metal = deck_report(decks, gds)
    if metal["categories"] != CATEGORIES or metal["markers"]:
        raise ValueError(f"The native metal and via decks report {metal['markers']} on the repaired carrier")
    return built, gds, probe, metal


def antenna_decks(antenna, parent_antenna, gds, parent_gds, built, parent=None, carrier="repaired", clean=True):
    """The antenna deck on the repaired and on the parent stream, the parent's with the nets its record keeps.

    `parent` is the record of the `carrier` carrier the stage repairs. Refuses
    another rule count on either deck, a parent deck read on another stream than
    the build record's parent, and a parent deck that no longer reports the
    markers that record keeps. With `clean`, refuses any marker on the repaired
    carrier; without it, the caller records the markers that remain. A stage
    whose parent record keeps no antenna deck passes `None`."""
    ant, before = deck_report(antenna, gds, "ANT."), deck_report(parent_antenna, parent_gds, "ANT.")
    if ant["categories"] != ANTENNA or before["categories"] != ANTENNA:
        raise ValueError(f"Expected the {ANTENNA}-rule antenna deck on both streams")
    if before["gds_sha256"] != built["parent_gds_sha256"]:
        raise ValueError(f"The parent's antenna report was not read on the {carrier} carrier")
    if parent is not None:
        kept = json.loads(Path(parent).read_text())["native_drc"]["antenna"]["routed"]
        if before["markers"] != kept["markers"]:
            raise ValueError("The parent's antenna deck no longer reports what its record keeps")
        before["nets"] = kept["nets"]
    if clean and ant["markers"]:
        raise ValueError(f"The native antenna deck reports {ant['markers']} on the repaired carrier")
    return ant, before


def dummy_report(decks, gds):
    """One dummy metal deck's categories and markers."""
    found = deck_report(decks, gds, "DM")
    return {key: found[key] for key in ("gds_sha256", "categories", "markers")}


def dummy_decks(dummy, parent_dummy, gds, parent_gds, built, carrier, parent=None):
    """The dummy metal deck on the repaired and on the parent stream.

    Refuses another rule count on either deck, a parent deck read on another
    stream than the build record's parent, and a marker on the repaired carrier.
    Where the parent record `parent` keeps a dummy section, refuses a parent deck
    that no longer reports the markers it keeps; a stage whose parent record has
    none passes nothing."""
    now, before = dummy_report(dummy, gds), dummy_report(parent_dummy, parent_gds)
    if now["categories"] != DUMMY_CATEGORIES or before["categories"] != DUMMY_CATEGORIES:
        raise ValueError(f"Expected the {DUMMY_CATEGORIES}-rule dummy metal deck on both streams")
    if before["gds_sha256"] != built["parent_gds_sha256"]:
        raise ValueError(f"The parent's dummy metal report was not read on the {carrier} carrier")
    if parent is not None:
        kept = json.loads(Path(parent).read_text())["native_drc"]["dummy_metal"]["routed"]["markers"]
        if before["markers"] != kept:
            raise ValueError("The parent's dummy metal deck no longer reports what its record keeps")
    if now["markers"]:
        raise ValueError(f"The native dummy metal deck reports {now['markers']} on the repaired carrier")
    return now, before


def command_line(build, record, arguments, description):
    """Run the stage's `build` or `record` command from the command line.

    `build` takes the parent DEF and GDS, the LEFs, the technology and the
    output directory, and writes its result there as `build.json`. `record`
    takes the paths in `arguments`, in the order of the stage's parameters before
    `klayout` and `pdk`, then the output path and the required `--klayout` and
    `--pdk`, and writes the record to the output path. `description` is the
    stage's docstring, which `--help` prints."""
    parser = argparse.ArgumentParser(description=description)
    subs = parser.add_subparsers(dest="command", required=True)
    make = subs.add_parser("build")
    for name in ("parent_def", "parent_gds", "lefs", "tech", "out"):
        make.add_argument(name, type=Path)
    write = subs.add_parser("record")
    for name in (*arguments, "output"):
        write.add_argument(name, type=Path)
    for name in ("--klayout", "--pdk"):
        write.add_argument(name, required=True)
    args = vars(parser.parse_args())
    command = args.pop("command")
    if command == "build":
        result = build(**args)
        (args["out"] / "build.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))
    else:
        output = args.pop("output")
        output.write_text(json.dumps(record(**args), indent=2) + "\n")
