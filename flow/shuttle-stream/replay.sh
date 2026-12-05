#!/usr/bin/env bash
set -euo pipefail
if (( $# < 2 || $# > 3 )); then
    echo 'Usage: replay.sh POWER_RUN OUTPUT_DIR [CONFIGURED_FRAME_GDS]' >&2
    exit 2
fi
here=$(cd "$(dirname "$0")" && pwd)
power=$(cd "$1" && pwd)
mkdir -p "$2"
out=$(cd "$2" && mktemp -d "$PWD/stream.XXXXXXXX")
echo "Building in $out"
frame=${3:-$out/frame.gds}
if (( $# == 2 )); then
    uv run --no-project --python 3.12 --with klayout-tools==0.9.2 klt artifact get \
        "$here/frame.artifacts.json" --repo 2AMLogic/gf180-cryo-char -o "$frame"
fi
routed=$power/connected/routed.def
inputs=$power/reference/inputs
py=(uv run --no-project --python 3.12 --with klayout==0.30.14 python)
"${py[@]}" - "$here/reference.json" "$frame" "$routed" <<'PY'
import hashlib
import json
from pathlib import Path
import sys

record = json.loads(Path(sys.argv[1]).read_text())
for path, key in zip(sys.argv[2:], ("frame_sha256", "routed_sha256"), strict=True):
    with open(path, "rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != record[key]:
            sys.exit(f"Input digest mismatch for {path}")
PY
"${py[@]}" "$here/assemble.py" "$frame" "$routed" "$inputs" "$out/chip_top.gds" "$out/integration.json"
"${py[@]}" "$here/check_members.py" "$out/chip_top.gds" "$frame" "$inputs" "$out/hierarchy.json" --routed "$routed"
"${py[@]}" - "$out/integration.json" "$here/reference.json" <<'PY'
import json
from pathlib import Path
import sys

actual, reference = (json.loads(Path(p).read_text()) for p in sys.argv[1:])
if actual != reference:
    sys.exit("Stream bytes or route geometry differ from the measured integration")
print("Verified stream", actual["gds_sha256"])
PY
