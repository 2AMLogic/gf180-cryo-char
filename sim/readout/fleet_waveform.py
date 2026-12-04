"""Read the ngspice samples attested by a KLT batch unit receipt."""

import hashlib
import json
from pathlib import Path
import shlex

REMOTE_PDK = Path("$PDK_ROOT/gf180mcuD")


def file_digests(paths):
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


def required_includes(deck, pins):
    names = set()
    for line in deck.splitlines():
        if line.startswith((".include ", ".lib ")):
            filename = shlex.split(line)[1]
            if not filename.startswith(f"{REMOTE_PDK}/"):
                names.add(filename)
    # The pinned wafer.space model library references the MIM library by name.
    if "sm141064.ngspice" in names:
        names.add("sm141064_mim.ngspice")
    return {name: pins[name] for name in names}


def read_waveform(outdir, unit, deck, pins):
    name = unit["id"]
    directory = outdir / name
    digest = hashlib.sha256(deck.encode()).hexdigest()
    try:
        receipt = json.loads((directory / "unit.json").read_text())
        key, result = receipt["key"], receipt["result"]
        if (result["id"] != name or key["deck_sha256"] != digest
                or unit["deck_sha256"] != digest or result["deck_sha256"] != digest):
            raise ValueError(f"Deck or unit ID differs for {name}")
        for record in (unit, result):
            if record["status"] != "pass" or record["missing_outputs"] or "wave.dat" not in record["outputs"]:
                raise ValueError(f"Incomplete simulation for {name}")
        expected_includes = required_includes(deck, pins)
        recorded = key["includes"]
        for filename in sorted(expected_includes.keys() | recorded.keys()):
            if filename not in expected_includes or recorded.get(filename) != expected_includes[filename]:
                raise ValueError(f"Staged input missing or mismatched for {name}: {filename}")
        data = (directory / "wave.dat").read_bytes()
        if hashlib.sha256(data).hexdigest() != receipt["output_sha256"]["wave.dat"]:
            raise ValueError(f"Waveform digest differs for {name}")
    except (OSError, KeyError, TypeError, AttributeError, json.JSONDecodeError) as error:
        raise ValueError(f"Invalid fleet evidence for {name}: {error}") from error
    return [tuple(map(float, line.split())) for line in data.splitlines()]
