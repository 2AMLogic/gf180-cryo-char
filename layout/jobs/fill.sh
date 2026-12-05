#!/usr/bin/env bash
#
# Spot job: dummy-fill one GDS with the template's GF180D fill deck (issue #93).
#
# usage, from the source root:
#   layout/jobs/fill.sh GDS OUTDIR
#
# GDS is a path inside the job tree and OUTDIR is the declared output. The
# deck is the pinned open_pdks fill_all.rb, run by the locked KLayout of the
# wafer.space template's flake with the template's own KLAYOUT_FILLER_OPTIONS
# and eight worker threads: the fill the five-macro stream received.
#
# Declared output, OUTDIR: chip_top.gds (the filled stream), console.log,
# tools.json, phases.txt, input.sha256, output.sha256 and
# fill-scripts.sha256 (the deck scripts the run used).
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=nix-env.sh
. "$here/nix-env.sh"

if [ $# -ne 2 ]; then
	ws_log "usage: $0 GDS OUTDIR"
	exit 2
fi
input="$(readlink -f "$1")"
out="$2"
if [ ! -s "$input" ]; then
	ws_log "FATAL: no GDS at $input"
	exit 2
fi
ws_job_init "$out"
sha256sum "$input" >"$WS_OUT/input.sha256"
template=layout/vendor/template
filler=$(sed -n '/^KLAYOUT_FILLER_OPTIONS:/,+1p' "$template/librelane/config.yaml")
if [[ "$filler" != *"Metal2_ignore_active: true"* ]]; then
	ws_log "FATAL: the template's KLAYOUT_FILLER_OPTIONS no longer sets Metal2_ignore_active: true"
	exit 1
fi
ws_bootstrap "$template"
template="$(cd "$template" && pwd)"
pdk="$template/gf180mcu/$(ws_pin wafer_space.pdk.name)"
deck="$pdk/libs.tech/klayout/tech/scripts/fill_all.rb"
if [ ! -s "$deck" ]; then
	ws_log "FATAL: no fill deck at $deck"
	exit 1
fi
(cd "$(dirname "$deck")" && sha256sum fill_all.rb fill_comp.rb fill_poly2.rb \
		fill_metal.rb) >"$WS_OUT/fill-scripts.sha256"
ws_phase 'GF180D dummy fill with the template Metal2 setting and eight worker threads'
ws_nix_develop "$template" klayout -b -r "$here/invoke-fill.rb" \
	-rd "deck=$deck" -rd "input=$input" -rd "output=$WS_OUT/chip_top.gds" \
	>>"$WS_OUT/console.log" 2>&1
if [ ! -s "$WS_OUT/chip_top.gds" ]; then
	ws_log "FATAL: the fill finished without producing $WS_OUT/chip_top.gds"
	exit 1
fi
sha256sum "$WS_OUT/chip_top.gds" >"$WS_OUT/output.sha256"
ws_phase "done: chip_top.gds $(cut -d' ' -f1 "$WS_OUT/output.sha256")"
