"""Run an entry point as its README command does and record every stream KLayout reads.

usage: stream_reads.py READS_JSON ENTRY_POINT [ARGUMENT ...]

The record lists the path given to every `Layout.read` of the run, so a test
can require a stream to be opened once. The entry point runs in a process of
its own because a stream read changes the order KLayout returns merged
polygons in for the rest of a process."""

import json
from pathlib import Path
import runpy
import sys

import klayout.db as db


def main(argv=None):
    record, script, *arguments = sys.argv[1:] if argv is None else argv
    reads = []
    original = db.Layout.read

    def read(layout, path, *args, **kwargs):
        reads.append(str(path))
        return original(layout, path, *args, **kwargs)

    db.Layout.read = read
    code = 0
    try:
        sys.path.insert(0, str(Path(script).parent))
        sys.argv = [script, *arguments]
        runpy.run_path(script, run_name="__main__")
    except SystemExit as stop:
        code = stop.code if isinstance(stop.code, int) else 1
    finally:
        Path(record).write_text(json.dumps(reads, indent=2) + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
