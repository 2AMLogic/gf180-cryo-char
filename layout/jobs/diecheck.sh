#!/usr/bin/env bash
#
# Spot job: die-level LVS and DRC on one GDS (issue #91).
#
# usage, from the source root:
#   layout/jobs/diecheck.sh GDS OUTDIR DEF [--break INST.PIN] [--budget STAGE=SECONDS]... [--top CELL] [--join FILE]
#
# GDS is the die under check (density-filled: density is judged after fill),
# DEF the routed DEF it was assembled from, and OUTDIR (diecheck/out) the
# declared output. The reference netlist is generated here, in the job, from
# that DEF and the GDS's own pin labels (layout/netlist.py); nothing of it is
# shipped or hand-edited. The verdicts follow, each from the pinned klt:
#
# --top CELL checks a pad-free block instead of the die (layout/block/,
# issue #405): its top-level labels are its boundary pins, the reference
# netlist takes the block's name, --join names the pin groups one conductor
# carries inside a master, the CUP deck and its census do not run (the block
# has no pads) and the summary is blockcheck.json. The budget names are then
# lvs, drc, density and antenna.
#
#   lvs.json          klt lvs of the die against the generated netlist
#   lvs-open.json     the same compare with one pin opened in the netlist copy:
#                     the negative control, which must mismatch
#   drc.json          klt drc with the PDK's own GF180D deck on the precheck's
#                     selection (diecheck.decks.drc: every deck but antenna,
#                     density and cup)
#   drc-density.json  the density deck, as the precheck's own stage runs it
#   drc-antenna.json  the antenna decks, as the precheck's own stage runs them
#   drc-cup.json      the CUP deck, which the precheck switches off: it runs
#                     here as a pinned census (cup-census.json,
#                     layout/cup_census.py), never for the verdict
#
# The pass verdict is the precheck's: the three selection decks clean. The
# census fails the check when a CUP marker lies outside the unmodified pad
# cells or the pinned marker count or digest moves (operator ruling,
# 2026-12-05; layout/README.md, "The CUP census"). Each deck invocation lists
# its selection's rule categories on an empty layout first and then requires
# exactly that set: a native deck is "coverage_unknown" until its rule
# categories are asserted.
#
# and then klt lvs --check replays both LVS reports in place (lvs.check.json,
# lvs-open.check.json): a report whose own inputs no longer hash to what it
# recorded is a failed check, and diecheck.json says so.
#
# --budget applies to each LVS compare (lvs) and to each deck invocation
# (drc, density, antenna, cup). Exit 124 without a report, or a budgeted
# SIGKILL (137) before the writer finishes, records a timeout and the job
# continues. Verdicts without a budget run until completion or the outer cap.
# Reaching that cap before the summary can leave the job without
# diecheck.json.
# The open control and the replays need the compare's report: when the compare
# has no complete report they are not run (exit -2 in diecheck.json). The
# census needs the CUP deck's report: without one it is recorded as failed.
#
# The PDK is the one the precheck bootstraps (open_pdks at the pinned commit,
# delivered by Ciel in the pinned precheck tree's flake). klt is installed
# from the archived layout/toolchain.json. WS_KLT_HOME can supply an existing
# venv. Both installs must report the pinned commit and a clean tree before LVS.
# The native decks run with the standalone klayout from the flake's dev shell.
# The job's exit code is the LVS verdict, and whether the control failed, the
# decks are clean and the census holds is read from diecheck.json.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=nix-env.sh
. "$here/nix-env.sh"

usage() {
	ws_log "usage: $0 GDS OUTDIR DEF [--break INST.PIN] [--budget STAGE=SECONDS]..."
	ws_log "--budget names lvs, drc, density, antenna or cup"
	exit 2
}

if [ $# -lt 3 ]; then
	usage
fi
gds="$(readlink -f "$1")"
out="$2"
def="$(readlink -f "$3")"
shift 3
break_pin=
budget_lvs=0
budget_drc=0
budget_density=0
budget_antenna=0
budget_cup=0
block_top=
join_file=
while [ $# -ne 0 ]; do
	case "$1" in
	--top)
		[ $# -ge 2 ] && [ -n "$2" ] || usage
		block_top="$2"
		shift 2
		;;
	--join)
		[ $# -ge 2 ] && [ -n "$2" ] || usage
		join_file="$(readlink -f "$2")"
		shift 2
		;;
	--break)
		[ $# -ge 2 ] && [ -n "$2" ] || usage
		break_pin="$2"
		shift 2
		;;
	--budget)
		[ $# -ge 2 ] || usage
		stage="${2%%=*}"
		secs="${2#*=}"
		case "$stage" in
		lvs | drc | density | antenna | cup) ;;
		*) ws_log "FATAL: --budget names lvs, drc, density, antenna or cup, not $stage"; exit 2 ;;
		esac
		[[ "$secs" =~ ^[1-9][0-9]*$ ]] || { ws_log "FATAL: --budget wants STAGE=SECONDS, got $2"; exit 2; }
		case "$stage" in
		lvs) budget_lvs="$secs" ;;
		drc) budget_drc="$secs" ;;
		density) budget_density="$secs" ;;
		antenna) budget_antenna="$secs" ;;
		cup) budget_cup="$secs" ;;
		esac
		shift 2
		;;
	*)
		ws_log "FATAL: unknown argument: $1"
		exit 2
		;;
	esac
done
for f in "$gds" "$def"; do
	[ -s "$f" ] || { ws_log "FATAL: no input at $f"; exit 2; }
done
if [ -n "$block_top" ] && [ -n "$join_file" ] && [ ! -s "$join_file" ]; then
	ws_log "FATAL: no pin groups at $join_file"
	exit 2
fi
gds_given="$gds"

# Run one verdict under its wall budget (0: none). A verdict that outlives it
# is killed, process group included. Submit reserves the 60 s kill grace for
# each bounded invocation.
budgeted() {
	local secs="$1"
	shift
	if [ "$secs" -gt 0 ]; then
		timeout -k 60 "$secs" "$@"
	else
		"$@"
	fi
}

log_timeout() {
	local name="$1" secs="$2" rc="$3"
	if (( rc == 124 || (rc == 137 && secs > 0) )); then
		ws_phase "$name: timeout after ${secs}s"
	fi
}

# A SIGKILL can interrupt klt after it opens the output file.
has_lvs_report() {
	local report="$1" rc="$2"
	[ -s "$report" ] || return 1
	if (( rc == 137 && budget_lvs > 0 )); then
		"$klt_py" "$LAYOUT_JOBS_HELPER" report-complete "$report"
	fi
}

# The job tree is a git archive with no .git. klt records an input's path
# relative to a repository root when it finds one, and that is what lets
# `klt lvs --check` replay the report later (layout/README.md, "Checking a
# committed report"); so the tree gets an empty repository, discarded with it.
command -v git >/dev/null 2>&1 && git init -q . && ws_log "git root for klt path scopes: $PWD"

precheck=layout/vendor/precheck
pdk_name="$(ws_pin wafer_space.pdk.name)"
decks_drc="$(ws_pin diecheck.decks.drc)"
decks_density="$(ws_pin diecheck.decks.density)"
decks_antenna="$(ws_pin diecheck.decks.antenna)"
decks_cup="$(ws_pin diecheck.decks.cup)"
pad_library="$(ws_pin wafer_space.template.pad)"
die_top="$(ws_pin die.top)"
if [ -z "$block_top" ]; then
	block_check=false
	budget_cup="${budget_cup:-0}"
else
	block_check=true
	die_top="$block_top"
fi
summary=diecheck
if "$block_check"; then
	summary=blockcheck
fi
ws_job_init "$out"
ws_bootstrap "$precheck"
pdk_root="$PWD/$precheck/gf180mcu"
deck="$pdk_root/$pdk_name/libs.tech/klayout/tech/drc/gf180mcu.drc"
[ -f "$deck" ] || { ws_log "FATAL: no DRC deck at $deck"; exit 1; }

if [ -n "${WS_KLT_HOME:-}" ] && [ -x "$WS_KLT_HOME/bin/klt" ]; then
	klt_home="$(cd "$WS_KLT_HOME" && pwd)"
	ws_phase "use the pinned klt already at $klt_home"
else
	klt_install="$(ws_pin klt_install)"
	ws_phase "install the pinned klt ($klt_install)"
	klt_home="${TMPDIR:-/var/tmp}/klt-pin"
	python3 -m venv "$klt_home"
	"$klt_home/bin/pip" install -q "$klt_install" >>"$WS_OUT/console.log" 2>&1
fi
klt_bin="$klt_home/bin/klt"
klt_py="$klt_home/bin/python"
installed_commit="$("$klt_bin" version --format json | python3 "$LAYOUT_JOBS_HELPER" verify-klt)"
ws_phase "installed klt git commit $installed_commit"
io_library="$pdk_root/$pdk_name/libs.ref/$pad_library/gds/$pad_library.gds"
[ -s "$io_library" ] || { ws_log "FATAL: no pad library GDS at $io_library"; exit 1; }

# A block fills itself before the decks run: density is judged after fill, and
# a hard macro carries its own fill because the shared die's filler cannot
# reach under it. The same deck and options as layout/fill.sh, and the same
# readback (flow/shuttle-stream/check_fill.py). The deck leaves a border that
# is the seal ring's on a die, so the block goes in under a wrapper whose
# boundary is that much larger and the fill comes back into the block
# (layout/block/fill.py); the filled stream is the one under check from here
# on, and the record binds both by sha256.
gds_under="$gds"
if "$block_check"; then
	klayout_bin="$(ws_nix_develop "$pdk_root/.." bash -c 'command -v klayout')"
	fill_deck="$pdk_root/$pdk_name/libs.tech/klayout/tech/scripts/fill_all.rb"
	[ -s "$fill_deck" ] || { ws_log "FATAL: no fill deck at $fill_deck"; exit 1; }
	export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
	ws_phase "fill: wrap the block for the deck"
	"$klt_py" -m layout.block.fill wrap "$gds_given" "$WS_OUT/wrap.gds" >>"$WS_OUT/console.log" 2>&1
	ws_phase "fill: the pinned GF180D dummy fill with eight worker threads"
	ws_nix_develop "$pdk_root/.." klayout -b -r "$here/invoke-fill.rb" \
		-rd "deck=$fill_deck" -rd "input=$WS_OUT/wrap.gds" -rd "output=$WS_OUT/wrap.filled.gds" \
		>>"$WS_OUT/console.log" 2>&1
	[ -s "$WS_OUT/wrap.filled.gds" ] || { ws_log "FATAL: the fill wrote no stream"; exit 1; }
	ws_phase "fill: move the fill cells into the block"
	"$klt_py" -m layout.block.fill transplant "$WS_OUT/wrap.filled.gds" "$WS_OUT/filled.gds" \
		>>"$WS_OUT/console.log" 2>&1 || { ws_log "FATAL: the fill could not be moved into the block"; exit 1; }
	[ -s "$WS_OUT/filled.gds" ] || { ws_log "FATAL: the fill wrote no stream"; exit 1; }
	sha256sum "$gds_given" "$WS_OUT/filled.gds" >"$WS_OUT/fill.sha256"
	ws_phase "fill: readback"
	"$klt_py" flow/shuttle-stream/check_fill.py \
		"$gds_given" "$WS_OUT/filled.gds" "$WS_OUT/fill-readback.json" --top "$die_top" \
		>>"$WS_OUT/console.log" 2>&1 || { ws_log "FATAL: the fill readback refused the filled stream"; exit 1; }
	gds_under="$WS_OUT/filled.gds"
fi

# The generator is the layout package; klt lvs records input paths relative
# to a repository root (set above), so it runs from OUTDIR with the source
# root on the path.
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
# Relative to OUTDIR, where the request lives and klt runs: the staged GDS,
# or the filled stream beside it.
if "$block_check"; then
	gds_in_job="filled.gds"
else
	gds_in_job="../../${gds#"$PWD"/}"
fi
gds="$gds_under"
cd "$out"
ws_phase "netlist: pins"
if "$block_check"; then
	"$klt_py" -m layout.netlist pins "$gds" --top "$die_top" --boundary-pins ${join_file:+--join "$join_file"} --out pins.json >>"$WS_OUT/console.log" 2>&1
else
	"$klt_py" -m layout.netlist pins "$gds" --out pins.json >>"$WS_OUT/console.log" 2>&1
fi
ws_phase "netlist: reference"
"$klt_py" -m layout.netlist emit "$def" --pins pins.json --out "$die_top.spice" >>"$WS_OUT/console.log" 2>&1
"$klt_py" -m layout.netlist request --pins pins.json --gds "$gds_in_job" --netlist "$die_top.spice" --out lvs.req.json >>"$WS_OUT/console.log" 2>&1

ws_phase "klt lvs (budget ${budget_lvs}s)"
set +e
budgeted "$budget_lvs" "$klt_bin" lvs lvs.req.json --format json -o lvs.json >>"$WS_OUT/console.log" 2>&1
rc_lvs=$?
set -e
log_timeout "klt lvs" "$budget_lvs" "$rc_lvs"

lvs_ready=false
if has_lvs_report lvs.json "$rc_lvs"; then lvs_ready=true; fi

if [ -z "$break_pin" ]; then
	rc_open=-1
elif "$lvs_ready"; then
	ws_phase "netlist: open control $break_pin"
	"$klt_py" -m layout.netlist emit "$def" --pins pins.json --break "$break_pin" --out "$die_top.open.spice" >>"$WS_OUT/console.log" 2>&1
	"$klt_py" -m layout.netlist request --pins pins.json --gds "$gds_in_job" --netlist "$die_top.open.spice" --out lvs-open.req.json >>"$WS_OUT/console.log" 2>&1
	ws_phase "klt lvs: open control (budget ${budget_lvs}s)"
	set +e
	budgeted "$budget_lvs" "$klt_bin" lvs lvs-open.req.json --format json -o lvs-open.json >>"$WS_OUT/console.log" 2>&1
	rc_open=$?
	set -e
	log_timeout "klt lvs: open control" "$budget_lvs" "$rc_open"
else
	rc_open=-2
	ws_phase "open control not run: the compare produced no report (exit $rc_lvs)"
fi

klayout_bin="$(ws_nix_develop "$pdk_root/.." bash -c 'command -v klayout')"
# One deck invocation: the selection's rule categories, listed by running the
# deck on an empty layout, then the deck on the die with exactly that set
# asserted. The outer timer starts before KLayout, so the deck gets the
# stage's budget, or the heavy profile's full job window when none was given.
# klt_drc leaves the deck's exit code in KLT_RC: a deck that found violations
# exits 3, which set -e must not take for the job's own failure.
klt_drc() {
	local stage="$1" decks="$2" budget="$3" timeout_s="$3" rc
	local base="drc-$stage"
	[ "$stage" != drc ] || base=drc
	if [ "$budget" = 0 ]; then
		timeout_s=7200
	fi
	ws_phase "klt drc ($stage): $deck (decks=$decks), in the flake's dev shell for its klayout"
	set +e
	ws_nix_develop "$pdk_root/.." env "$klt_bin" drc --engine klayout --deck-file "$deck" \
		--klayout-binary "$klayout_bin" --pdk "$pdk_name" --pdk-root "$pdk_root" \
		--deck-var "variant=$pdk_name" --deck-var "decks=$decks" --deck-var workers=8 \
		--list-rule-categories >"$base.categories.txt" 2>>"$WS_OUT/console.log"
	rc=$?
	set -e
	if [ "$rc" -ne 0 ] || [ ! -s "$base.categories.txt" ]; then
		ws_log "FATAL: klt drc --list-rule-categories exited $rc for decks=$decks"
		exit 1
	fi
	set +e
	# timeout(1) takes a command, not the ws_nix_develop function: the budget
	# wraps the same `nix develop` call the function makes.
	budgeted "$budget" nix develop "$pdk_root/.." --accept-flake-config --command env "$klt_bin" drc "$gds" --top "$die_top" \
		--engine klayout --deck-file "$deck" --klayout-binary "$klayout_bin" --timeout-s "$timeout_s" \
		--expect-rule-categories-file "$base.categories.txt" \
		--pdk "$pdk_name" --pdk-root "$pdk_root" --deck-var "variant=$pdk_name" \
		--deck-var "decks=$decks" --deck-var workers=8 --min-klayout-version 0.30.9 \
		--format json -o "$base.json" >>"$WS_OUT/console.log" 2>&1
	rc=$?
	set -e
	log_timeout "klt drc ($stage)" "$budget" "$rc"
	KLT_RC="$rc"
}

klt_drc drc "$decks_drc" "$budget_drc"
rc_drc="$KLT_RC"
klt_drc density "$decks_density" "$budget_density"
rc_density="$KLT_RC"
klt_drc antenna "$decks_antenna" "$budget_antenna"
rc_antenna="$KLT_RC"
if "$block_check"; then
	rc_cup=-2
else
	klt_drc cup "$decks_cup" "$budget_cup"
	rc_cup="$KLT_RC"
	[ -s drc-cup.json ] || ws_log "CUP census not run: the CUP deck produced no report (exit $rc_cup)"
fi

ws_phase "klt lvs --check on both reports"
set +e
if "$lvs_ready"; then
	"$klt_bin" lvs --check lvs.json --format json >lvs.check.json 2>>"$WS_OUT/console.log"
	rc_check=$?
else
	rc_check=-2
fi
if has_lvs_report lvs-open.json "$rc_open"; then
	"$klt_bin" lvs --check lvs-open.json --format json >lvs-open.check.json 2>>"$WS_OUT/console.log"
	rc_check_open=$?
else
	rc_check_open=-2
fi
set -e

if [ -s drc-cup.json ] && ! "$block_check"; then
	ws_phase "CUP census: the CUP deck's markers against the pad hierarchy and the pin"
	"$klt_py" -m layout.cup_census "$gds" "$io_library" --report drc-cup.json --top "$die_top" \
		--pdk-root "$pdk_root" --out cup-census.json >>"$WS_OUT/console.log" 2>&1 ||
		ws_log "layout.cup_census exited $?"
fi

ws_phase "summary: lvs exit $rc_lvs, open control exit $rc_open, decks exit $rc_drc/$rc_density/$rc_antenna/$rc_cup, check exits $rc_check/$rc_check_open"
if "$block_check"; then
	"$klt_py" "$LAYOUT_JOBS_HELPER" "$summary" "$WS_OUT" "$gds" "$def" \
		--rc "lvs=$rc_lvs,open=$rc_open,drc=$rc_drc,density=$rc_density,antenna=$rc_antenna,cup=$rc_cup,check=$rc_check,check_open=$rc_check_open" \
		--budget "lvs=$budget_lvs,drc=$budget_drc,density=$budget_density,antenna=$budget_antenna,cup=$budget_cup" \
		--break "${break_pin:-}" --unfilled "$gds_given" --fill-readback "$WS_OUT/fill-readback.json"
else
	"$klt_py" "$LAYOUT_JOBS_HELPER" "$summary" "$WS_OUT" "$gds" "$def" \
		--rc "lvs=$rc_lvs,open=$rc_open,drc=$rc_drc,density=$rc_density,antenna=$rc_antenna,cup=$rc_cup,check=$rc_check,check_open=$rc_check_open" \
		--budget "lvs=$budget_lvs,drc=$budget_drc,density=$budget_density,antenna=$budget_antenna,cup=$budget_cup" \
		--break "${break_pin:-}"
fi
exit "$rc_lvs"
