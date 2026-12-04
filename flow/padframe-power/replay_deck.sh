#!/usr/bin/env bash
# Replay the before/after deck-rule counts for the #93 pad-finger and tie-stack repairs.
# Runs the pre-connect static inputs through the connect step as it was on the base commit and
# as it is in this tree, then check_deck.py on each trial.def. No router, no fleet.
#   flow/padframe-power/replay_deck.sh [BASE_REF] [OUTDIR]
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
# "Before" is the commit that still writes the violating geometry (this fix's merge base), not
# origin/main: once the fix is on main that would compare the tree with itself and report success.
base=${1:-9dc078835ec747112c2b34b038f5a7aec3ccf5f6}
git -C "$repo" cat-file -e "$base:flow/padframe-power/connect.py" || {
    echo "replay_deck.sh: base '$base' has no flow/padframe-power/connect.py (shallow clone?)" >&2; exit 2; }
if git -C "$repo" show "$base:flow/padframe-power/connect.py" | cmp -s - "$here/connect.py"; then
    echo "replay_deck.sh: connect.py at '$base' is identical to this tree's: before equals after, nothing to compare" >&2
    exit 2
fi
dest=${2:-$(mktemp -d)}
mkdir -p "$dest"; dest=$(cd "$dest" && pwd)
uv run --no-project --python 3.12 --with klayout-tools==0.9.2 klt artifact get \
    --repo 2AMLogic/gf180-cryo-char "$here/inputs.artifacts.json" -o "$dest/in.tar.zst"
mkdir -p "$dest/ref" && tar --zstd -xf "$dest/in.tar.zst" -C "$dest/ref"
ref=$dest/ref; input=$ref/inputs; work=$dest/work; mkdir -p "$work"
py=(uv run --no-project --python 3.12 --with klayout==0.30.14 --with pyyaml==6.0.3 python)
cp "$input/floor/"{tech,ctrl,mim}.lef "$ref/scripts/route.tcl" "$work/"
"${py[@]}" "$ref/scripts/probe.py" "$work" "$input/floor" "$input/template" "$input/pdk" "$input/template.gds"
"${py[@]}" "$ref/scripts/add_pads.py" "$work" "$work/with-pads" "$input/pdk" "$input/template.gds"
"${py[@]}" "$ref/scripts/place_controls.py" "$work/with-pads" "$input/north-analog-slot.yaml" "$input/standard-cells" "$input/template.gds" "$work/static"
cmp "$work/static/trial.def" "$ref/records/trial.def"
mkdir -p "$dest/old" "$dest/new"
# The base commit's connect step (cut_plan.py did not exist there).
git -C "$repo" show "$base:flow/padframe-power/connect.py" > "$dest/old/connect.py"
"${py[@]}" "$dest/old/connect.py" "$work/static" "$input/template.gds" "$dest/old/out"
"${py[@]}" "$here/connect.py" "$work/static" "$input/template.gds" "$dest/new/out"
for k in old new; do
    "${py[@]}" "$here/check_deck.py" "$dest/$k/out/trial.def" "$dest/$k.json" \
        --lef-dir "$dest/$k/out" --technology "$input/technology/gf180mcu.lyt" > /dev/null
done
"${py[@]}" - "$dest" <<'PY'
import json, sys
d = sys.argv[1]
old, new = (json.load(open(f"{d}/{k}.json"))["counts"] for k in ("old", "new"))
for rule in sorted(old):
    if old[rule] or new[rule]:
        print(f"{rule}: {old[rule]} -> {new[rule]}")
sys.exit(1 if any(new.values()) else 0)
PY
echo "No deck-rule finding remains after the repairs (before/after JSON in $dest)."
