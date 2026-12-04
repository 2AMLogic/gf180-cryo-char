"""Read the ngspice samples attested by a KLT batch unit receipt."""

import hashlib
import json


def read_waveform(outdir, unit, deck, expected_includes=None):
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
        if expected_includes is not None:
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
