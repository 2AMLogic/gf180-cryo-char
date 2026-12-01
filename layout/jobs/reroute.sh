#!/usr/bin/env bash
#
# Spot job: re-route the GF180D readout controller and replay its
# verification (issue #123).
#
# usage, from the source root:
#   layout/jobs/reroute.sh OUTDIR
#
# OUTDIR (reroute/out) is the declared output. The job routes the committed
# mapped controller with the pinned nine-clock klt and the image's own
# OpenROAD, then runs every check flow/readout/README.md records against the
# fresh macro, each from the tool its record names:
#
#   reproduce.py --record        route.json, pnr.report.json, the 1 nm GDS,
#                                the DEF and the as-built netlist
#   openroad write_abstract_lef  cryo_char_ctrl.lef
#   klt drc                      drc-curated.json (the released deck) and
#                                drc-klayout.json (the PDK's native deck)
#   check_lvs.py                 lvs.report.json and the two fault controls
#   check_supply.py              erc.report.json and the open-contact control
#   extract_readout.py           cryo_char_ctrl.spef and extraction.json, from
#                                the pinned extractor
#   time_readout.py              timing.report.json, timing-stress.report.json
#   verify.py                    the five-macro floorplan evidence
#   reproduce.py --reroute       a second, independent route compared with the
#                                bytes --record just wrote: the replay CI
#                                cannot run, since it needs the image's OpenROAD
#
# Two PDKs are read. The route pin (open_pdks at reroute.route_pdk_open_pdks_commit,
# which Ciel delivers in the dev shell) serves everything under flow/readout;
# the shuttle pin the bootstrap fetches serves the five-macro floorplan beside
# it. OpenROAD is the image's own, never the dev shell's LibreLane build: the
# route's toolchain of record is the heavy image (layout/toolchain.json).
#
# The job's exit code is the route's: a route that does not complete leaves no
# macro to verify, and the summary says so. Every later verdict is read from
# its report by the summary, and layout/reroute/run.sh record refuses a job
# any of them failed. The regenerated files come back under OUTDIR/artifacts/
# at their repository paths.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=nix-env.sh
. "$here/nix-env.sh"

if [ $# -ne 1 ]; then
	ws_log "usage: $0 OUTDIR"
	exit 2
fi
out="$1"
ws_job_init "$out"

# klt records an input's path relative to a repository root when it finds
# one (layout/README.md, "Checking a committed report"); the job tree is a
# git archive, so it gets an empty repository, discarded with it.
command -v git >/dev/null 2>&1 && git init -q . && ws_log "git root for klt path scopes: $PWD"

ws_phase "record the image's OpenROAD"
openroad -version 2>&1 | head -n 1 >"$WS_OUT/openroad-version.txt"
ws_log "$(cat "$WS_OUT/openroad-version.txt") at $(command -v openroad)"

ws_phase "bootstrap: nix, the shuttle PDK, the tool record"
ws_bootstrap layout/vendor/template
template="$PWD/layout/vendor/template"
shuttle_pdk="$PWD/layout/vendor/template/gf180mcu"

route_commit="$(ws_pin reroute.route_pdk_open_pdks_commit)"
route_pdk="$PWD/layout/vendor/route-pdk"
ws_phase "fetch the route PDK (open_pdks $route_commit) with Ciel"
mkdir -p "$route_pdk"
ws_nix_develop "$template" ciel enable "$route_commit" --pdk-root "$route_pdk" --pdk gf180mcuD --include-libraries all >>"$WS_OUT/console.log" 2>&1
ws_pdk_check "$route_pdk" gf180mcuD "$route_commit" >>"$WS_OUT/console.log" 2>&1
export PDK_ROOT="$route_pdk"

ws_phase "install the pinned klt revisions"
pin_home="${TMPDIR:-/var/tmp}/reroute-pins"
klayout_pin="$(ws_pin reroute.klayout_package)"
klt_install() {
	# A VCS install needs git on PATH; the dev shell's PATH is the fallback.
	python3 -m venv "$pin_home/$1"
	"$pin_home/$1/bin/pip" install -q "$2" "klayout==$klayout_pin" >>"$WS_OUT/console.log" 2>&1 \
		|| ws_nix_develop "$template" "$pin_home/$1/bin/pip" install -q "$2" "klayout==$klayout_pin" >>"$WS_OUT/console.log" 2>&1
}
klt_install route "klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@$(ws_pin reroute.klt_route_commit)"
klt_install signoff "$(cat signoff/klt-pin.txt)"
klt_install extract "klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@$(ws_pin reroute.klt_extract_commit)"
klt_route="$pin_home/route/bin/klt"
klt_route_py="$pin_home/route/bin/python"
klt="$pin_home/signoff/bin/klt"
klt_py="$pin_home/signoff/bin/python"
klt_extract="$pin_home/extract/bin/klt"
ws_phase "klt route $($klt_route --version | head -n 1), signoff $($klt --version | head -n 1), extract $($klt_extract --version | head -n 1)"
if [ "$($klt_route --version | head -n 1)" != "klt $(ws_pin reroute.klt_route_version)" ]; then
	ws_log "FATAL: the route klt is not $(ws_pin reroute.klt_route_version), the nine-clock revision the record names"
	exit 1
fi

ws_phase "route: reproduce.py --record"
set +e
KLT="$klt_route" "$klt_route_py" flow/reproduce.py --record >>"$WS_OUT/console.log" 2>&1
rc_route=$?
set -e
rc_drc_curated=-1 rc_drc_klayout=-1 rc_lvs=-1 rc_erc=-1 rc_extract=-1 rc_sta=-1 rc_controller=-1 rc_replay=-1
macro=flow/readout/cryo_char_ctrl

if [ "$rc_route" -eq 0 ]; then
	ws_phase "abstract LEF from the routed DEF"
	lib="$route_pdk/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0"
	lef_work="$(mktemp -d "${TMPDIR:-/var/tmp}/lef.XXXXXX")"
	cp "$lib/techlef/gf180mcu_fd_sc_mcu7t5v0__nom.tlef" "$lef_work/tech.lef"
	cp "$lib/lef/gf180mcu_fd_sc_mcu7t5v0.lef" "$lef_work/cells.lef"
	cp "$macro.def" "$lef_work/ctrl.def"
	printf 'read_lef tech.lef\nread_lef cells.lef\nread_def ctrl.def\nwrite_abstract_lef ctrl.lef\n' >"$lef_work/run.tcl"
	(cd "$lef_work" && openroad -no_init -exit run.tcl) >>"$WS_OUT/console.log" 2>&1
	cp "$lef_work/ctrl.lef" "$macro.lef"

	ws_phase "klt drc: the released deck"
	set +e
	"$klt" drc "$macro.gds" --pdk gf180mcuD --deck gf180mcu --top cryo_char_ctrl --engine curated --format json -o flow/readout/drc-curated.json >>"$WS_OUT/console.log" 2>&1
	rc_drc_curated=$?
	set -e
	ws_phase "klt drc: the native deck, in the dev shell for its klayout"
	set +e
	klayout_bin="$(ws_nix_develop "$shuttle_pdk/.." bash -c "command -v klayout")"
	ws_nix_develop "$shuttle_pdk/.." env "PDK_ROOT=$route_pdk" "$klt" drc "$macro.gds" --pdk gf180mcuD --top cryo_char_ctrl --engine klayout --klayout-binary "$klayout_bin" --format json -o flow/readout/drc-klayout.json >>"$WS_OUT/console.log" 2>&1
	rc_drc_klayout=$?
	set -e

	ws_phase "klt lvs and the two fault controls"
	set +e
	KLT="$klt" "$klt_py" flow/check_lvs.py --record --negative-controls >>"$WS_OUT/console.log" 2>&1
	rc_lvs=$?
	set -e

	ws_phase "klt erc and the open-contact control"
	set +e
	KLT="$klt" "$klt_py" flow/check_supply.py --record --negative-control >>"$WS_OUT/console.log" 2>&1
	rc_erc=$?
	set -e

	ws_phase "klt extract: the pinned extractor"
	set +e
	KLT="$klt_extract" "$klt_py" flow/extract_readout.py >>"$WS_OUT/console.log" 2>&1
	rc_extract=$?
	set -e

	ws_phase "klt sta: the measured and the stressed case"
	set +e
	KLT="$klt" "$klt_py" flow/time_readout.py >>"$WS_OUT/console.log" 2>&1
	rc_sta=$?
	set -e

	ws_phase "controller integration: the five-macro floorplan"
	set +e
	OPENROAD="$(command -v openroad)" "$klt_py" flow/controller-integration/verify.py --route-pdk "$route_pdk/gf180mcuD" --shuttle-pdk "$shuttle_pdk/gf180mcuD" --mim-lef layout/reroute/in/mim_kelvin.lef --output flow/controller-integration/evidence.json >>"$WS_OUT/console.log" 2>&1
	rc_controller=$?
	set -e

	ws_phase "replay: reproduce.py --reroute against the bytes just recorded"
	set +e
	KLT="$klt_route" "$klt_route_py" flow/reproduce.py --reroute >>"$WS_OUT/console.log" 2>&1
	rc_replay=$?
	set -e
else
	ws_log "the route did not complete (exit $rc_route); no macro to verify"
fi

ws_phase "collect the artifacts"
mkdir -p "$WS_OUT/artifacts/flow/readout" "$WS_OUT/artifacts/flow/controller-integration"
for name in route.json pnr.report.json cryo_char_ctrl.gds cryo_char_ctrl.def cryo_char_ctrl.lef cryo_char_ctrl.spef cryo_char_ctrl.asbuilt.v drc-curated.json drc-klayout.json lvs.report.json erc.report.json extraction.json timing.report.json timing-stress.report.json; do
	[ -f "flow/readout/$name" ] && cp "flow/readout/$name" "$WS_OUT/artifacts/flow/readout/$name"
done
[ -f flow/controller-integration/evidence.json ] && cp flow/controller-integration/evidence.json "$WS_OUT/artifacts/flow/controller-integration/"
true

ws_phase "summary: route $rc_route, drc $rc_drc_curated/$rc_drc_klayout, lvs $rc_lvs, erc $rc_erc, extract $rc_extract, sta $rc_sta, controller $rc_controller, replay $rc_replay"
python3 "$LAYOUT_JOBS_HELPER" reroute "$WS_OUT" "$rc_route" "$rc_drc_curated" "$rc_drc_klayout" "$rc_lvs" "$rc_erc" "$rc_extract" "$rc_sta" "$rc_controller" "$rc_replay"
exit "$rc_route"
