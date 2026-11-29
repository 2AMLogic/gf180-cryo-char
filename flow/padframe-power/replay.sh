#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
destination=${1:-$(mktemp -d)}
mkdir -p "$destination"
destination=$(cd "$destination" && pwd)
work=$(mktemp -d "$destination/run.XXXXXXXX")
printf 'Replay directory %s\n' "$work"
input_bundle="$destination/cryo-static-pad-routes.tar.zst"
if [[ ! -f "$input_bundle" ]]; then
    input_bundle="$work/cryo-static-pad-routes.tar.zst"
    uv run --no-project --python 3.12 --with klayout-tools==0.9.2 klt artifact get \
        --repo 2AMLogic/gf180-cryo-char "$here/inputs.artifacts.json" -o "$input_bundle"
fi
python3 - "$input_bundle" "$here/inputs.artifacts.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import json
import sys
archive, manifest = map(Path, sys.argv[1:])
entry, = json.loads(manifest.read_text())["entries"]
if sha256(archive.read_bytes()).hexdigest() != entry["sha256"]:
    sys.exit("Input archive digest mismatch")
PY
ref=$work/reference
mkdir -p "$ref"
tar -xf "$input_bundle" -C "$ref"
input=$ref/inputs
py=(uv run --no-project --python 3.12 --with klayout==0.30.14 --with pyyaml==6.0.3 python)
cp "$input/floor/"{tech,ctrl,mim}.lef "$work/"
cp "$ref/scripts/route.tcl" "$work/"
"${py[@]}" "$ref/scripts/probe.py" "$work" "$input/floor" "$input/template" "$input/pdk" "$input/template.gds"
"${py[@]}" "$ref/scripts/add_pads.py" "$work" "$work/with-pads" "$input/pdk" "$input/template.gds"
"${py[@]}" "$ref/scripts/place_controls.py" "$work/with-pads" "$input/north-analog-slot.yaml" "$input/standard-cells" "$input/template.gds" "$work/static"
cmp "$work/static/trial.def" "$ref/records/trial.def"
out=$work/connected
"${py[@]}" "$here/connect.py" "$work/static" "$input/template.gds" "$out"
router=openroad/orfs@sha256:bb7f31697fb8466ab61852fc796376cc16d9df38f762ccb733218b8a5e55824b
docker run --rm --platform linux/amd64 -v "$out:/work" "$router" \
    /OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad \
    -no_init -exit /work/route.tcl > "$out/route.log"
test -f "$out/drc.txt"
test ! -s "$out/drc.txt"
"${py[@]}" "$here/check_fingers.py" "$out/routed.def" "$input/template.gds" \
    "$input/technology/gf180mcu.lyt" "$out/fingers.json"
"${py[@]}" "$here/check_open.py" "$out" "$input/template.gds" "$input/technology/gf180mcu.lyt"
python3 - "$out" "$here/evidence.json" <<'PY'
from hashlib import sha256
from pathlib import Path
import json
import sys
out, record = map(Path, sys.argv[1:])
for name, expected in json.loads(record.read_text())["sha256"].items():
    if sha256((out / name).read_bytes()).hexdigest() != expected:
        sys.exit(f"Rebuilt {name} differs from the recorded result")
print("The routed DEF and all 108 power-finger checks reproduce.")
PY
