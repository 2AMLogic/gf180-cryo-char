#!/usr/bin/env bash
#
# Spot job: die-level LVS and DRC on one GDS (issue #91).
#
# usage, from the source root:
#   layout/jobs/diecheck.sh GDS OUTDIR DEF [--break INST.PIN]
#
# GDS is the die under check (density-filled: density is judged after fill),
# DEF the routed DEF it was assembled from, and OUTDIR (diecheck/out) the
# declared output. The reference netlist is generated here, in the job, from
# that DEF and the GDS's own pin labels (layout/netlist.py); nothing of it is
# shipped or hand-edited. Three verdicts follow, each from the pinned klt:
#
#   lvs.json        klt lvs of the die against the generated netlist
#   lvs-open.json   the same compare with one pin opened in the netlist copy:
#                   the negative control, which must mismatch
#   drc.json        klt drc with the PDK's own GF180D deck, every deck
#                   including density, on the same GDS
#
# and then klt lvs --check replays both LVS reports in place (lvs.check.json,
# lvs-open.check.json): a report whose own inputs no longer hash to what it
# recorded is a failed check, and diecheck.json says so.
#
# The PDK is the one the precheck bootstraps (open_pdks at the pinned commit,
# delivered by Ciel in the pinned precheck tree's flake). klt is installed
# here at the version signoff/klt-pin.txt names: the heavy image's own klt
# is not the repository's pin (0.9.0 on the 2026-11-11 image), and a report
# is evidence only under the pin. The standalone klayout the native deck
# needs is the one that flake's dev shell provides, so the DRC runs in it.
# The job's exit code is the LVS verdict, and whether the control failed and
# the DRC is clean is read from diecheck.json.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=nix-env.sh
. "$here/nix-env.sh"

if [ $# -lt 3 ] || [ $# -gt 5 ]; then
	ws_log "usage: $0 GDS OUTDIR DEF [--break INST.PIN]"
	exit 2
fi
gds="$(readlink -f "$1")"
out="$2"
def="$(readlink -f "$3")"
shift 3
break_pin=
if [ $# -eq 2 ] && [ "$1" = "--break" ]; then
	break_pin="$2"
elif [ $# -ne 0 ]; then
	ws_log "FATAL: unknown argument: $*"
	exit 2
fi
for f in "$gds" "$def"; do
	[ -s "$f" ] || { ws_log "FATAL: no input at $f"; exit 2; }
done

# The job tree is a git archive with no .git. klt records an input's path
# relative to a repository root when it finds one, and that is what lets
# `klt lvs --check` replay the report later (layout/README.md, "Checking a
# committed report"); so the tree gets an empty repository, discarded with it.
command -v git >/dev/null 2>&1 && git init -q . && ws_log "git root for klt path scopes: $PWD"

precheck=layout/vendor/precheck
pdk_name="$(ws_pin wafer_space.pdk.name)"
ws_job_init "$out"
ws_bootstrap "$precheck"
pdk_root="$PWD/$precheck/gf180mcu"
deck="$pdk_root/$pdk_name/libs.tech/klayout/tech/drc/gf180mcu.drc"
[ -f "$deck" ] || { ws_log "FATAL: no DRC deck at $deck"; exit 1; }

ws_phase "install the pinned klt ($(cat signoff/klt-pin.txt))"
klt_home="${TMPDIR:-/var/tmp}/klt-pin"
python3 -m venv "$klt_home"
"$klt_home/bin/pip" install -q "$(cat signoff/klt-pin.txt)" >>"$WS_OUT/console.log" 2>&1
klt_bin="$klt_home/bin/klt"
klt_py="$klt_home/bin/python"
"$klt_bin" --version >>"$WS_OUT/console.log" 2>&1
ws_phase "klt $($klt_bin --version | head -n 1) on $klt_py"

# The generator is the layout package; klt lvs records input paths relative
# to a repository root (set above), so it runs from OUTDIR with the source
# root on the path.
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
# Relative to OUTDIR, where the request lives and klt runs: the staged GDS.
gds_in_job="../../${gds#"$PWD"/}"
cd "$out"
ws_phase "netlist: pins"
"$klt_py" -m layout.netlist pins "$gds" --out pins.json >>"$WS_OUT/console.log" 2>&1
ws_phase "netlist: reference"
"$klt_py" -m layout.netlist emit "$def" --pins pins.json --out chip_top.spice >>"$WS_OUT/console.log" 2>&1
"$klt_py" -m layout.netlist request --pins pins.json --gds "$gds_in_job" --netlist chip_top.spice --out lvs.req.json >>"$WS_OUT/console.log" 2>&1

ws_phase "klt lvs"
set +e
"$klt_bin" lvs lvs.req.json --format json -o lvs.json >>"$WS_OUT/console.log" 2>&1
rc_lvs=$?
set -e

if [ -n "$break_pin" ]; then
	ws_phase "netlist: open control $break_pin"
	"$klt_py" -m layout.netlist emit "$def" --pins pins.json --break "$break_pin" --out chip_top.open.spice >>"$WS_OUT/console.log" 2>&1
	"$klt_py" -m layout.netlist request --pins pins.json --gds "$gds_in_job" --netlist chip_top.open.spice --out lvs-open.req.json >>"$WS_OUT/console.log" 2>&1
	ws_phase "klt lvs: open control"
	set +e
	"$klt_bin" lvs lvs-open.req.json --format json -o lvs-open.json >>"$WS_OUT/console.log" 2>&1
	rc_open=$?
	set -e
else
	rc_open=-1
fi

ws_phase "klt drc: $deck (decks=all), in the flake's dev shell for its klayout"
klayout_bin="$(ws_nix_develop "$pdk_root/.." command -v klayout)"
# A native deck is "coverage_unknown" until its rule categories are asserted:
# list them from this deck and require exactly that set.
ws_nix_develop "$pdk_root/.." env "$klt_bin" drc --engine klayout --deck-file "$deck" \
	--klayout-binary "$klayout_bin" --pdk "$pdk_name" --pdk-root "$pdk_root" \
	--deck-var "variant=$pdk_name" --deck-var decks=all --deck-var workers=8 \
	--list-rule-categories >drc.categories.txt 2>>"$WS_OUT/console.log"
[ -s drc.categories.txt ] || { ws_log "FATAL: no rule categories listed for $deck"; exit 1; }
set +e
ws_nix_develop "$pdk_root/.." env "$klt_bin" drc "$gds" --top "$(ws_pin die.top)" \
	--engine klayout --deck-file "$deck" --klayout-binary "$klayout_bin" \
	--expect-rule-categories-file drc.categories.txt \
	--pdk "$pdk_name" --pdk-root "$pdk_root" --deck-var "variant=$pdk_name" \
	--deck-var decks=all --deck-var workers=8 --min-klayout-version 0.30.9 \
	--format json -o drc.json >>"$WS_OUT/console.log" 2>&1
rc_drc=$?
set -e

ws_phase "klt lvs --check on both reports"
set +e
"$klt_bin" lvs --check lvs.json --format json >lvs.check.json 2>>"$WS_OUT/console.log"
rc_check=$?
if [ -n "$break_pin" ]; then
	"$klt_bin" lvs --check lvs-open.json --format json >lvs-open.check.json 2>>"$WS_OUT/console.log"
	rc_check_open=$?
else
	rc_check_open=-1
fi
set -e

ws_phase "summary: lvs exit $rc_lvs, open control exit $rc_open, drc exit $rc_drc, check exits $rc_check/$rc_check_open"
"$klt_py" "$LAYOUT_JOBS_HELPER" diecheck "$WS_OUT" "$gds" "$def" "$rc_lvs" "$rc_open" "$rc_drc" "$rc_check" "$rc_check_open" "${break_pin:-}"
exit "$rc_lvs"
