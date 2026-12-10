"""Drive the layout/ Spot job scripts against a stub toolchain (issue #4).

The job scripts cannot run on a dispatch host: they install Nix and run
LibreLane, which belong on the Spot fleet. What is checked here is their
plumbing, with ``nix``, ``make``, the EDA binaries and ``precheck.py``
replaced by stubs: every pinned Makefile variable and precheck option reaches
the tool, the PDK revision gate stops the job, and the harvested outputs and
verdict follow the tool's exit code.
"""

import hashlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from layout import spot, spot_record, toolchain_pin

REPO = Path(__file__).resolve().parents[1]
LAYOUT = REPO / "layout"
PINS = json.loads((LAYOUT / "toolchain.json").read_text())
TEMPLATE = PINS["wafer_space"]["template"]
PDK_COMMIT = PINS["wafer_space"]["pdk"]["open_pdks_commit"]


def _load_summary():
    spec = importlib.util.spec_from_file_location(
        "layout_jobs_summary", LAYOUT / "jobs" / "summary.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SUMMARY = _load_summary()

NIX = f"""#!/usr/bin/env bash
set -euo pipefail
case "${{1:-}}" in
	--version) echo "nix (Nix) {PINS["nix"]["version"]}" ;;
	develop) shift 4; exec "$@" ;;
	*) echo "stub nix: unexpected arguments $*" >&2; exit 99 ;;
esac
"""

MAKE = """#!/usr/bin/env bash
set -euo pipefail
echo "$PWD $*" >> "$STUB_LOG"
target=""
for arg in "$@"; do case "$arg" in *=*) ;; *) target="$arg" ;; esac; done
case "$target" in
	clone-pdk)
		mkdir -p gf180mcu/gf180mcuD
		printf '# stub\\nopen_pdks %s https://stub\\n' "$STUB_PDK_COMMIT" > gf180mcu/gf180mcuD/SOURCES
		;;
	librelane-condensed)
		[ -z "${STUB_FAIL_FLOW:-}" ] || { echo "FlowError: stub failure"; exit 1; }
		mkdir -p final/gds librelane/runs/STUBTAG/final
		cp "$STUB_GDS" final/gds/chip_top.gds
		echo '{"design__instance__area__uturn": 1}' > librelane/runs/STUBTAG/final/metrics.json
		;;
	*) echo "stub make: no rule for $target" >&2; exit 2 ;;
esac
"""

PRECHECK = """#!/usr/bin/env python3
import argparse
import json
import os
import sys

parser = argparse.ArgumentParser()
for flag in ("input", "top", "dir", "slot", "id", "threads", "workers"):
    parser.add_argument("--" + flag)
parser.add_argument("--cob", action="store_true")
args = parser.parse_args()
assert os.environ["PDK_ROOT"] and os.environ["PDK"] == "gf180mcuD"
assert os.environ["PDK_ROOT"].endswith("/layout/vendor/precheck/gf180mcu"), os.environ["PDK_ROOT"]
assert os.path.isdir(args.dir), f"DESIGN_DIR does not exist: {args.dir}"
final = os.path.join(args.dir, "runs", "STUBTAG", "final")
os.makedirs(final, exist_ok=True)
with open(os.path.join(final, "metrics.json"), "w") as handle:
    json.dump(vars(args), handle)
with open(os.path.join(final, "checker.log"), "w") as handle:
    handle.write("stub step log\\n")
sys.exit(int(os.environ.get("STUB_PRECHECK_RC", "0")))
"""

# The pinned klt, stubbed: `lvs` writes a report (the open control's mismatches
# on the opened net, exit 3) after STUB_LVS_SLEEP seconds when it is set, so a
# budget can cut it short; `lvs --check` replays; `drc` lists the selection's
# categories or writes a report (clean, or the CUP deck's census markers).
KLAYOUT_FILL = """#!/usr/bin/env bash
# klayout -b -r invoke-fill.rb -rd deck=D -rd input=I -rd output=O, or -v. The
# stub logs its argv and "fills" by writing the input's digest to O.
set -euo pipefail
[ "${1:-}" != -v ] || { echo "klayout stub 0.30.12"; exit 0; }
echo "klayout $*" >>"$STUB_LOG"
while [ $# -gt 0 ]; do
	case "$1" in
	-rd)
		case "$2" in input=*) input="${2#input=}" ;; output=*) output="${2#output=}" ;; esac
		shift
		;;
	esac
	shift
done
[ -n "${STUB_FILL_SILENT:-}" ] || printf 'filled %s\\n' "$(sha256sum "$input" | cut -d' ' -f1)" >"$output"
"""
KLT = """#!/usr/bin/env bash
set -euo pipefail
interrupt_writer() {
	if [ "$out" = "${STUB_KILL_REPORT:-}" ]; then
		if [ "${STUB_REPORT_PREFIX+x}" = x ]; then
			printf '%s' "$STUB_REPORT_PREFIX" > "$out"
		fi
		kill -KILL "$$"
	fi
}
case "${1:-}" in
	--version) echo "klt 0.9.2" ;;
	version) printf '%s\\n' "$STUB_KLT_VERSION" ;;
	lvs)
		shift
		if [ "${1:-}" = "--check" ]; then
			echo '{"status": "match"}'
			exit 0
		fi
		req="$1"
		shift
		out=""
		while [ $# -gt 0 ]; do
			[ "$1" != "-o" ] || out="$2"
			shift
		done
		[ -z "${STUB_LVS_SLEEP:-}" ] || sleep "$STUB_LVS_SLEEP"
		interrupt_writer
		case "$req" in
		*open*)
			printf '%s' '{"status": "mismatch", "mismatch_count": 1, "error_count": 0,
				"category_error_counts": {"net.merged": 1}, "counts": {}, "provenance": {},
				"mismatches": [{"net": "OPEN_CTRL_CLK", "instance": "Xctrl"}]}' > "$out"
			exit 3 ;;
		*)
			printf '%s' '{"status": "match", "mismatch_count": 0, "error_count": 0,
				"category_error_counts": {}, "counts": {}, "abstracted_cells": ["stub_master"],
				"layout": {"scope": "repo"}, "provenance": {}}' > "$out" ;;
		esac
		;;
	drc)
		shift
		list=no
		out=""
		timeout_s=""
		decks=""
		expect=""
		top=""
		while [ $# -gt 0 ]; do
			case "$1" in
			--list-rule-categories) list=yes ;;
			--timeout-s) timeout_s="$2"; shift ;;
			--deck-var) case "$2" in decks=*) decks="${2#decks=}" ;; esac; shift ;;
			--expect-rule-categories-file) expect="${2%.categories.txt}"; shift ;;
			--top) top="$2"; shift ;;
			-o) out="$2"; shift ;;
			esac
			shift
		done
		if [ "$list" = yes ]; then
			case "$decks" in
			cup) printf 'CUP.2\\nCUP.3\\n' ;;
			*) printf 'A.1\\nB.2\\n' ;;
			esac
			exit 0
		fi
		echo "klt drc decks=$decks expect=$expect top=$top" >> "$STUB_LOG"
		printf '%s' "$timeout_s" > "$out.timeout-s"
		interrupt_writer
		case "$decks" in
		cup)
			printf '%s' '{"status": "violations", "violation_count": 0, "rule_counts": {},
				"violations": [], "dbu_um": 0.001, "engine": "klayout", "provenance": {},
				"coverage_assertion": {"satisfied": true},
				"native_deck": {"deck_selection": {"selected": ["cup"], "started": ["cup"],
					"omitted": ["a", "b"], "not_reached": []}},
				"coverage": {"rule_categories": ["CUP.2", "CUP.3"], "skipped": [
					{"id": "native_deck:a", "reason": "not_selected"},
					{"id": "native_deck:b", "reason": "not_selected"}]}}' > "$out"
			exit 3 ;;
		*)
			printf '%s' '{"status": "clean_partial", "violation_count": 0, "rule_counts": {},
				"engine": "klayout", "provenance": {},
				"coverage_assertion": {"satisfied": true},
				"native_deck": {"deck_selection": {"selected": ["a"], "started": ["a"],
					"omitted": ["b"], "not_reached": []}},
				"coverage": {"rule_categories": ["A.1", "B.2"], "skipped": [
					{"id": "native_deck:b", "reason": "not_selected"}]}}' > "$out" ;;
		esac
		;;
	*) echo "stub klt: unexpected arguments $*" >&2; exit 99 ;;
esac
"""

# The pinned venv's python, stubbed: layout.netlist writes stub documents and
# layout.cup_census a passing stub verdict (each has its own tests under the
# real pinned klt); anything else is the real interpreter, which is what the
# summary helper needs.
KLT_PY = """#!/usr/bin/env bash
set -euo pipefail
if [ "${1:-}" = "-m" ] && [ "${2:-}" = "layout.netlist" ]; then
	cmd="$3"
	shift 3
	out=""
	top=chip_top
	boundary=
	while [ $# -gt 0 ]; do
		case "$1" in --out) out="$2"; shift ;; --top) top="$2"; shift ;; --boundary-pins) boundary=1 ;; esac
		shift
	done
	case "$cmd" in
	pins)
		printf '{"gds_sha256": "%s", "top": "%s", "abstract_cells": ["stub_master"], "unlabelled": [], "terminals": [1, 2]%s}' \
			"$(sha256sum "$STUB_GDS" | cut -d' ' -f1)" "$top" \
			"${boundary:+, \\"boundary\\": [\\"CLK\\"]}" > "$out" ;;
	emit) printf 'Xctrl VDD VSS clk stub_master\\n' > "$out" ;;
	request) printf '{"schema_version": 3}\\n' > "$out" ;;
	*) echo "stub layout.netlist: $cmd" >&2; exit 99 ;;
	esac
	exit 0
fi
if [ "${1:-}" = "-m" ] && [ "${2:-}" = "layout.block.fill" ]; then
	# wrap and transplant: the stub passes the stream through and says which.
	printf '%s %s\n' "$3" "$(sha256sum "$4" | cut -d' ' -f1)" > "$5"
	exit 0
fi
if [ "${1:-}" = "flow/shuttle-stream/check_fill.py" ]; then
	printf '{"sha256": {"unfilled": "%s", "filled": "%s"}, "fill": {"METAL1_FILL": {"polygons": 1}}}' \
		"$(sha256sum "$2" | cut -d' ' -f1)" "$(sha256sum "$3" | cut -d' ' -f1)" > "$4"
	exit 0
fi
if [ "${1:-}" = "-m" ] && [ "${2:-}" = "layout.cup_census" ]; then
	shift 2
	out=""
	while [ $# -gt 0 ]; do
		case "$1" in --out) out="$2"; shift ;; esac
		shift
	done
	exec python3 -c 'import json, sys
verdict = {"schema": "gf180-cryo-char.layout.cup-census/1", "pass": False, "failures": [
    "the census could not run: CensusError: stub census: could not read the die"]}
if sys.argv[3] != "broken":
    pin = json.load(open("../../layout/toolchain.json"))["diecheck"]["cup_census"]
    verdict = {"schema": verdict["schema"], "pass": True, "failures": [], "pin": pin,
               "report": {"items": 0, "rule_counts": {}}}
json.dump(verdict, open(sys.argv[2], "w"))' - "$out" "${STUB_CENSUS_RC:-0}"
fi
exec python3 "$@"
"""


class SubmitterArgsTests(unittest.TestCase):
    def args(self, **job_args):
        options = {
            "tarball": Path("source.tar.gz"),
            "commit": "c" * 40,
            "group": "g",
            "script": "layout/jobs/build.sh",
            "output": "build/out",
            "timeout": 0,
            "job_args": [],
            "dry_run": True,
            "wait": 0,
        }
        return spot.submitter_args(**{**options, **job_args})

    def test_shard_arguments_travel_as_one_option_value(self):
        argv = self.args(job_args=["--probe"], timeout=1500)
        self.assertNotIn("--shard", argv)
        self.assertIn("--shard=--probe", argv)
        self.assertEqual(argv[argv.index("--timeout") + 1], "1500")
        self.assertEqual(argv[argv.index("--wait-for-capacity") + 1], "600")
        self.assertIn("--no-wait", argv)

    def test_a_precheck_option_list_is_shell_split_by_the_submitter(self):
        argv = self.args(
            job_args=["layout/precheck/in/die.gds", "--id", "DEADBEEF", "--cob"]
        )
        self.assertIn("--shard=layout/precheck/in/die.gds --id DEADBEEF --cob", argv)

    def test_spot_is_the_default_capacity_and_on_demand_is_an_opt_in(self):
        self.assertNotIn("--capacity", self.args())
        argv = self.args(on_demand=True)
        self.assertEqual(argv[argv.index("--capacity") + 1], "on-demand")


class SubmitTests(unittest.TestCase):
    """What ``submit`` hands the fleet submitter, with staging stubbed out."""

    def submit(self, *options):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            gds = work / "die.gds"
            gds.write_bytes(b"stub gds bytes\n")
            argv_out = work / "submitter-argv.json"
            submitter = work / "repo-script-submit.py"
            submitter.write_text(
                "import json, os, sys\n"
                'json.dump(sys.argv[1:], open(os.environ["STUB_ARGV_OUT"], "w"))\n'
            )
            shipped = {}
            self.paths = None

            def fake_tarball(commit, vendors, extra, dest, paths=("layout",)):
                shipped.update(extra)
                self.paths = paths
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(b"tarball\n")
                return "a" * 64

            replacements = {
                "REPO_ROOT": work,
                "WORK_DIR": work,
                "RUNS_DIR": work / "runs",
                "SUBMITTER": submitter,
                "check_pins": lambda: toolchain_pin.load(),
                "head_and_clean": lambda paths=spot.CLEAN_PATHS: "c" * 40,
                "upstream": lambda key, pins: (work / "upstream", "d" * 40),
                "stage_tarball": fake_tarball,
                "say": lambda message: None,
            }
            with (
                mock.patch.dict(os.environ, {"STUB_ARGV_OUT": str(argv_out)}),
                ExitStack() as stack,
            ):
                for name, value in replacements.items():
                    stack.enter_context(mock.patch.object(spot, name, value))
                args = spot.build_parser().parse_args(
                    [
                        "precheck",
                        "submit",
                        "--gds",
                        str(gds),
                        "--label",
                        "die",
                        "--group",
                        "g",
                        "--cob",
                        "--id",
                        "DEADBEEF",
                        "--threads",
                        "3",
                        *options,
                    ]
                )
                self.assertEqual(spot.cmd_submit("precheck", args), 0)
            staged = json.loads((work / "runs" / "g.submit.json").read_text())
            return json.loads(argv_out.read_text()), staged, shipped

    def test_the_job_gets_the_gds_then_its_declared_output_directory(self):
        """The shard arguments are layout/jobs/precheck.sh's ``GDS OUTDIR ...``:
        without OUTDIR the job exited 2 on the fleet (unknown argument)."""
        argv, staged, shipped = self.submit()
        self.assertEqual(list(shipped), ["layout/precheck/in/die.gds"])
        self.assertEqual(argv[argv.index("--script") + 1], "layout/jobs/precheck.sh")
        self.assertEqual(argv[argv.index("--output") + 1], "precheck/out")
        self.assertEqual(
            [a for a in argv if a.startswith("--shard=")],
            [
                "--shard=layout/precheck/in/die.gds precheck/out --id DEADBEEF "
                "--cob --threads 3"
            ],
        )
        self.assertEqual(argv[argv.index("--wait-for-capacity") + 1], "600")
        self.assertIn("--no-wait", argv)
        self.assertNotIn("--capacity", argv)
        self.assertEqual(staged["capacity"], "spot")
        self.assertEqual(staged["input"]["label"], "die")
        self.assertEqual(
            staged["input"]["sha256"], hashlib.sha256(b"stub gds bytes\n").hexdigest()
        )

    def test_on_demand_is_passed_to_the_submitter_and_recorded(self):
        """For a job Spot reclaimed, or one that cannot be sharded to fit
        between reclaims: the fleet's own ruling for on-demand capacity."""
        argv, staged, _ = self.submit("--on-demand")
        self.assertEqual(argv[argv.index("--capacity") + 1], "on-demand")
        self.assertEqual(staged["capacity"], "on-demand")

    def test_forwarded_options_reach_the_job_and_the_submitter(self):
        argv, _, _ = self.submit("--workers", "2", "--timeout", "1500", "--wait", "540")
        self.assertEqual(
            [a for a in argv if a.startswith("--shard=")],
            [
                "--shard=layout/precheck/in/die.gds precheck/out --id DEADBEEF "
                "--cob --threads 3 --workers 2"
            ],
        )
        self.assertEqual(argv[argv.index("--timeout") + 1], "1500")
        self.assertEqual(argv[argv.index("--wait") + 1], "540")
        self.assertNotIn("--no-wait", argv)


class DiecheckSubmitTests(unittest.TestCase):
    """``diecheck submit``: the budgets reach the job and are pinned."""

    def submit(self, *options):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            gds, routed = work / "die.gds", work / "routed.def"
            gds.write_bytes(b"stub gds bytes\n")
            routed.write_bytes(b"stub def bytes\n")
            argv_out = work / "submitter-argv.json"
            submitter = work / "repo-script-submit.py"
            submitter.write_text(
                "import json, os, sys\n"
                'json.dump(sys.argv[1:], open(os.environ["STUB_ARGV_OUT"], "w"))\n'
            )

            def fake_tarball(commit, vendors, extra, dest, paths=("layout",)):
                self.assertIn("layout", paths)
                self.assertEqual(set(extra), {
                    "layout/diecheck/in/five-macro.gds", "layout/diecheck/in/five-macro.def",
                })
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(b"tarball\n")
                return "a" * 64

            replacements = {
                "REPO_ROOT": work,
                "WORK_DIR": work,
                "RUNS_DIR": work / "runs",
                "SUBMITTER": submitter,
                "check_pins": lambda: toolchain_pin.load(),
                "head_and_clean": lambda paths: "c" * 40,
                "upstream": lambda key, pins: (work / "upstream", "d" * 40),
                "stage_tarball": fake_tarball,
                "say": lambda message: None,
            }
            with (
                mock.patch.dict(os.environ, {"STUB_ARGV_OUT": str(argv_out)}),
                ExitStack() as stack,
            ):
                for name, value in replacements.items():
                    stack.enter_context(mock.patch.object(spot, name, value))
                argv = ["diecheck", "submit", "--gds", str(gds), "--def", str(routed),
                        "--label", "five-macro", "--group", "g", *options]
                self.assertEqual(
                    spot.cmd_submit("diecheck", spot.build_parser().parse_args(argv)), 0
                )
            staged = json.loads((work / "runs" / "g.submit.json").read_text())
            return json.loads(argv_out.read_text()), staged

    def test_budgets_reach_the_job_and_are_pinned(self):
        argv, staged = self.submit("--break", "ctrl.clk", "--budget", "lvs=900,drc=3600")
        self.assertEqual(
            [a for a in argv if a.startswith("--shard=")],
            [
                "--shard=layout/diecheck/in/five-macro.gds diecheck/out "
                "layout/diecheck/in/five-macro.def --budget lvs=900 --budget drc=3600 "
                "--break ctrl.clk"
            ],
        )
        self.assertEqual(staged["input"]["budget"], {"lvs": 900, "drc": 3600})
        self.assertEqual(staged["input"]["break"], "ctrl.clk")
        self.assertEqual(argv[argv.index("--wait-for-capacity") + 1], "600")

    def test_without_a_budget_no_verdict_is_bounded(self):
        argv, staged = self.submit()
        self.assertNotIn("--budget", " ".join(a for a in argv if a.startswith("--shard=")))
        self.assertEqual(staged["input"]["budget"], {})

    def test_only_requested_verdicts_count_toward_the_cap(self):
        for spec, options in (
            ("lvs=1500,drc=4500", ()),  # 6120 s without the control
            ("lvs=900,drc=4500", ("--break", "ctrl.clk")),  # README example
            ("lvs=1000,drc=5020", ("--break", "ctrl.clk")),  # exactly 7200 s
            ("lvs=100", ("--break", "ctrl.clk", "--timeout", "320")),
            ("drc=100", ("--break", "ctrl.clk", "--timeout", "160")),
        ):
            with self.subTest(spec=spec, options=options):
                _, staged = self.submit("--budget", spec, *options)
                self.assertEqual(staged["input"]["budget"], spot.parse_budget(spec))

    def test_overcommitted_verdicts_stop_before_staging(self):
        fixture = REPO / "verification" / "fixtures" / "diecheck"
        for spec, options, required, cap in (
            ("lvs=1500,drc=4500", (), 7680, 7200),
            ("lvs=1500,drc=4500", ("--timeout", "9000"), 7680, 7200),
            ("lvs=1000,drc=5021", (), 7201, 7200),
            ("lvs=100", ("--timeout", "319"), 320, 319),
            ("drc=101", ("--timeout", "160"), 161, 160),
        ):
            with (
                self.subTest(spec=spec, options=options),
                mock.patch.object(spot, "check_pins", return_value=toolchain_pin.load()),
                mock.patch.object(spot, "head_and_clean", return_value="c" * 40),
                mock.patch.object(spot, "upstream") as upstream,
                mock.patch.object(spot, "stage_tarball") as tarball,
                mock.patch.object(spot, "submitter_command") as submitter,
                redirect_stderr(io.StringIO()) as err,
            ):
                rc = spot.main(
                    [
                        "diecheck",
                        "submit",
                        "--gds",
                        str(fixture / "chip_top.gds"),
                        "--def",
                        str(fixture / "routed.def"),
                        "--label",
                        "x",
                        "--break",
                        "ctrl.clk",
                        "--budget",
                        spec,
                        *options,
                    ]
                )
                self.assertEqual(rc, 1)
                self.assertIn(str(required), err.getvalue())
                self.assertIn(str(cap), err.getvalue())
                upstream.assert_not_called()
                tarball.assert_not_called()
                submitter.assert_not_called()

    def test_a_budget_the_job_cannot_read_stops_the_submit(self):
        for spec in ("lvs=0", "drc=-5", "lvs", "fill=10", "lvs=abc", "lvs=10,drc="):
            with (
                self.subTest(spec=spec),
                mock.patch.object(spot, "check_pins", return_value=toolchain_pin.load()),
                mock.patch.object(spot, "head_and_clean", return_value="c" * 40),
                redirect_stderr(io.StringIO()) as err,
            ):
                rc = spot.main([
                    "diecheck", "submit", "--gds", "absent.gds", "--def", "absent.def",
                    "--label", "x", "--budget", spec,
                ])
            self.assertEqual(rc, 1)
            self.assertIn("error: --budget wants lvs=SECONDS", err.getvalue())


class BlockcheckSubmitTests(unittest.TestCase):
    def test_requested_groups_travel_as_the_bytes_pinned_in_the_submit_record(self):
        import klayout.db as db

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(spot, "REPO_ROOT", Path(tmp)):
            root = Path(tmp)
            groups = root / "spec/groups.json"
            groups.parent.mkdir()
            groups.write_text('{"cell": [["a", "b"]]}\n')
            (root / "layout").mkdir()
            (root / "layout/macro.def").write_text("END DESIGN\n")
            layout = db.Layout()
            top = layout.create_cell("cryo_char_block")
            top.shapes(layout.layer(46, 0)).insert(db.Box(0, 0, 100, 100))
            layout.write(str(root / "macro.gds"))
            spot.git("init", "-q")
            spot.git("add", ".")
            spot.git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "fixture")
            staged = {"commit": spot.git("rev-parse", "HEAD")}
            args = spot.build_parser().parse_args([
                "blockcheck", "submit", "--gds", str(root / "macro.gds"), "--def", str(root / "layout/macro.def"),
                "--label", "block", "--top", "cryo_char_block", "--join", "spec/groups.json",
            ])
            extra = {}
            job = spot._stage_diecheck(args, extra, staged, "blockcheck")
            path = root / "source.tar.gz"
            spot.stage_tarball(staged["commit"], {}, extra, path)
            with tarfile.open(path) as tar:
                archived = tar.extractfile(job[job.index("--join") + 1]).read()
            self.assertEqual(archived, groups.read_bytes())
            self.assertEqual(staged["input"]["join"], {
                "name": "spec/groups.json", "sha256": hashlib.sha256(archived).hexdigest(),
            })
            groups.write_text("{}")
            with self.assertRaisesRegex(spot.DriverError, "uncommitted pin groups"):
                spot._stage_diecheck(args, {}, staged, "blockcheck")
            top.name = "other_block"
            layout.write(str(root / "macro.gds"))
            with self.assertRaisesRegex(spot.DriverError, "only GDS top cell"):
                spot._stage_diecheck(args, {}, staged, "blockcheck")

    def test_other_block_tops_are_rejected_before_submit(self):
        with mock.patch.object(spot, "cmd_submit") as submit, redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            spot.main(["blockcheck", "submit", "--gds", "other.gds", "--def", "other.def",
                       "--label", "other", "--top", "other_block"])
        submit.assert_not_called()


class FillSubmitTests(unittest.TestCase):
    """``fill submit``: the unfilled stream travels under ``layout/fill/in/``,
    pinned by sha256, with the job's GDS OUTDIR arguments (issue #93)."""

    def submit(self, label="five-macro-repaired"):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            gds = work / "chip_top.gds"
            gds.write_bytes(b"stub gds bytes\n")
            argv_out = work / "submitter-argv.json"
            submitter = work / "repo-script-submit.py"
            submitter.write_text(
                "import json, os, sys\n"
                'json.dump(sys.argv[1:], open(os.environ["STUB_ARGV_OUT"], "w"))\n'
            )
            shipped = {}

            def fake_tarball(commit, vendors, extra, dest, paths=("layout",)):
                self.assertEqual(set(extra), {"layout/fill/in/five-macro-repaired.gds"})
                shipped.update(extra)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(b"tarball\n")
                return "a" * 64

            replacements = {
                "REPO_ROOT": work,
                "WORK_DIR": work,
                "RUNS_DIR": work / "runs",
                "SUBMITTER": submitter,
                "check_pins": lambda: toolchain_pin.load(),
                "head_and_clean": lambda paths=spot.CLEAN_PATHS: "c" * 40,
                "upstream": lambda key, pins: (work / "upstream", "d" * 40),
                "stage_tarball": fake_tarball,
                "say": lambda message: None,
            }
            with (
                mock.patch.dict(os.environ, {"STUB_ARGV_OUT": str(argv_out)}),
                ExitStack() as stack,
                redirect_stderr(io.StringIO()),
            ):
                for name, value in replacements.items():
                    stack.enter_context(mock.patch.object(spot, name, value))
                code = spot.main(["fill", "submit", "--gds", str(gds), "--label", label, "--group", "g"])
            staged = (
                json.loads((work / "runs" / "g.submit.json").read_text())
                if (work / "runs" / "g.submit.json").is_file()
                else None
            )
            argv = json.loads(argv_out.read_text()) if argv_out.is_file() else None
            return code, argv, staged, shipped

    def test_the_job_gets_the_gds_then_its_declared_output_directory(self):
        code, argv, staged, shipped = self.submit()
        self.assertEqual(code, 0)
        self.assertEqual(list(shipped), ["layout/fill/in/five-macro-repaired.gds"])
        self.assertEqual(argv[argv.index("--script") + 1], "layout/jobs/fill.sh")
        self.assertEqual(argv[argv.index("--output") + 1], "fill/out")
        self.assertEqual(argv[argv.index("--issue") + 1], "93")
        self.assertEqual(
            [a for a in argv if a.startswith("--shard=")],
            ["--shard=layout/fill/in/five-macro-repaired.gds fill/out"],
        )
        self.assertEqual(argv[argv.index("--wait-for-capacity") + 1], "600")
        self.assertEqual(
            staged["input"],
            {
                "label": "five-macro-repaired",
                "name": "five-macro-repaired.gds",
                "sha256": hashlib.sha256(b"stub gds bytes\n").hexdigest(),
                "bytes": len(b"stub gds bytes\n"),
            },
        )

    def test_a_label_no_record_could_carry_stops_before_staging(self):
        for label in ("Five_Macro", "../five", "x" * 41):
            with self.subTest(label=label):
                code, argv, staged, shipped = self.submit(label)
                self.assertEqual((code, argv, staged, shipped), (1, None, None, {}))


class RerouteSubmitTests(unittest.TestCase):
    """What ``reroute submit`` stages: the route's own trees and inputs."""

    def submit(self, *options):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for rel in ("rtl/cryo_char_ctrl.gl.v", "flow/request-par.json"):
                (work / rel).parent.mkdir(parents=True, exist_ok=True)
                (work / rel).write_bytes(rel.encode() + b"\n")
            argv_out = work / "submitter-argv.json"
            submitter = work / "repo-script-submit.py"
            submitter.write_text(
                "import json, os, sys\n"
                'json.dump(sys.argv[1:], open(os.environ["STUB_ARGV_OUT"], "w"))\n'
            )
            shipped, seen = {}, {}

            def fake_tarball(commit, vendors, extra, dest, paths=("layout",)):
                shipped.update(extra)
                seen["paths"] = paths
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(b"tarball\n")
                return "a" * 64

            replacements = {
                "REPO_ROOT": work,
                "WORK_DIR": work,
                "RUNS_DIR": work / "runs",
                "SUBMITTER": submitter,
                "check_pins": lambda: toolchain_pin.load(),
                "head_and_clean": lambda paths: "c" * 40,
                "upstream": lambda key, pins: (work / "upstream", "d" * 40),
                "stage_tarball": fake_tarball,
                "git_bytes": lambda *args, cwd=None: b"stub mim lef\n",
                "say": lambda message: None,
            }
            with (
                mock.patch.dict(os.environ, {"STUB_ARGV_OUT": str(argv_out)}),
                ExitStack() as stack,
            ):
                for name, value in replacements.items():
                    stack.enter_context(mock.patch.object(spot, name, value))
                args = spot.build_parser().parse_args(
                    ["reroute", "submit", "--group", "g", *options]
                )
                self.assertEqual(spot.cmd_submit("reroute", args), 0)
            staged = json.loads((work / "runs" / "g.submit.json").read_text())
            return json.loads(argv_out.read_text()), staged, shipped, seen

    def test_submit_archives_the_route_trees_and_pins_the_netlist(self):
        """The job replays flow/ and rtl/ as committed, reads the MIM abstract
        the floorplan record names, and is tagged with the re-route's issue."""
        argv, staged, shipped, seen = self.submit()
        self.assertEqual(seen["paths"], ("flow", "layout", "rtl", "signoff"))
        self.assertEqual(list(shipped), ["layout/reroute/in/mim_kelvin.lef"])
        self.assertEqual(argv[argv.index("--script") + 1], "layout/jobs/reroute.sh")
        self.assertEqual(argv[argv.index("--output") + 1], "reroute/out")
        self.assertEqual([a for a in argv if a.startswith("--shard=")], ["--shard=reroute/out"])
        self.assertEqual(argv[argv.index("--issue") + 1], "123")
        self.assertEqual(argv[argv.index("--wait-for-capacity") + 1], "600")
        self.assertEqual(
            staged["input"]["netlist"],
            {"name": "cryo_char_ctrl.gl.v", "sha256": hashlib.sha256(b"rtl/cryo_char_ctrl.gl.v\n").hexdigest(), "bytes": len("rtl/cryo_char_ctrl.gl.v\n")},
        )
        self.assertEqual(staged["input"]["mim_lef"]["sha256"], hashlib.sha256(b"stub mim lef\n").hexdigest())

    def test_a_tree_with_uncommitted_flow_changes_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            subprocess.run(["git", "init", "-q", str(work)], check=True)
            subprocess.run(["git", "-C", str(work), "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "i"], check=True)
            (work / "flow").mkdir()
            (work / "flow" / "x").write_text("wip\n")
            with mock.patch.object(spot, "REPO_ROOT", work):
                with self.assertRaisesRegex(spot.DriverError, "flow or layout or rtl or signoff has uncommitted"):
                    spot.head_and_clean(spot.STAGES["reroute"]["clean"])
                self.assertEqual(len(spot.head_and_clean()), 40)

    def test_record_refuses_a_route_made_by_another_openroad_or_netlist(self):
        """The summary's ``pass`` is not taken on faith: the shipped route
        record must bind the staged netlist, and the OpenROAD that routed
        must be the pin, or ``record`` refuses."""
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            readout = out / "artifacts/flow/readout"
            readout.mkdir(parents=True)
            netlist = hashlib.sha256(b"netlist\n").hexdigest()
            contents = {
                "flow/readout/route.json": None,
                "flow/readout/pnr.report.json": b"pnr\n",
                "flow/readout/cryo_char_ctrl.gds": b"gds\n",
                "flow/readout/cryo_char_ctrl.def": b"def\n",
                "flow/readout/cryo_char_ctrl.asbuilt.v": b"v\n",
            }
            route = {"sha256": {
                "rtl/cryo_char_ctrl.gl.v": netlist,
                "flow/request-par.json": "b" * 64,
                **{p: hashlib.sha256(c).hexdigest() for p, c in contents.items() if c},
            }}
            (readout / "route.json").write_text(json.dumps(route))
            for rel, content in contents.items():
                (out / "artifacts" / rel).write_bytes(content or (readout / "route.json").read_bytes())
            artifacts = [
                {"path": rel, "sha256": spot.records.sha256_file(out / "artifacts" / rel), "bytes": 0}
                for rel in contents
            ]
            summary = {"artifacts": artifacts, "route": {"openroad_matches_pin": True},
                       "controller_integration": {"openroad_binary": "26Q4"}, "exit_codes": {}, "pass": True}
            (out / "reroute.json").write_text(json.dumps(summary))
            staged = {"input": {"netlist": {"sha256": netlist}, "request": {"sha256": "b" * 64}}}
            args = spot.build_parser().parse_args(["reroute", "record", "s00"])
            done = {"state": "done", "ok": True}
            fields = spot_record._reroute_fields(out, staged, done, out, args)
            self.assertEqual(fields["status"], "pass")
            wrong = dict(staged, input={"netlist": {"sha256": "f" * 64}, "request": {"sha256": "b" * 64}})
            with self.assertRaisesRegex(spot.DriverError, "another netlist or OpenROAD"):
                spot_record._reroute_fields(out, wrong, done, out, args)
            summary["route"] = {"openroad_matches_pin": False}
            (out / "reroute.json").write_text(json.dumps(summary))
            with self.assertRaisesRegex(spot.DriverError, "another netlist or OpenROAD"):
                spot_record._reroute_fields(out, staged, done, out, args)


def klt_help_listing(*present: str) -> str:
    """``klt --help``'s subcommand block, listing only ``present``."""
    return "positional arguments:\n" + "".join(
        f"    {command}\n" for command in present
    )


class PadPlanRecordTests(unittest.TestCase):
    def test_only_the_submitted_patch_can_pass_a_successful_frame_build(self):
        patch = b"frame patch"
        correct = hashlib.sha256(patch).hexdigest()
        for plan, observed in (("north-analog", None), ("north-analog", "f" * 64),
                               ("north-analog", correct), ("unknown", correct)):
            with self.subTest(plan=plan, observed=observed), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                shard = root / "group" / "s00"
                out = shard / "files/build/out"
                out.mkdir(parents=True)
                (out / "chip_top.gds").write_bytes(b"sample")
                (out / "build.json").write_text(json.dumps(
                    {"pass": True, "north_analog_patch_sha256": observed}))
                (shard / "status.json").write_text('{"state":"done"}')
                (shard / "run.json").write_text(json.dumps(
                    {"exit_code": 0, "outputs": {"found": ["build/out"]}}))
                staged = {"stage": "build", "group": "group", "commit": "c" * 40,
                          "pins": {}, "tarball_sha256": "a" * 64, "pad_plan": plan}
                (root / "group.submit.json").write_text(json.dumps(staged))
                records_dir = root / "records"
                args = spot.build_parser().parse_args(["build", "record", str(shard), "--no-artifact"])
                with (mock.patch.object(spot, "RUNS_DIR", root),
                      mock.patch.dict(spot.STAGES["build"], records=records_dir),
                      mock.patch.object(spot_record, "die_check", return_value={"die_matches_pin": True}),
                      mock.patch.object(spot_record.subprocess, "check_output", return_value=patch) as content,
                      mock.patch.object(spot, "say")):
                    result = spot_record.cmd_record(args)
                if plan == "north-analog":
                    content.assert_called_once_with(
                        ["git", "cat-file", "blob", staged["commit"] + ":layout/padframe/north-analog.patch"],
                        cwd=spot.REPO_ROOT)
                else:
                    content.assert_not_called()
                expected = plan == "north-analog" and observed == correct
                self.assertEqual(result, 0 if expected else 1)
                record = json.loads(next(records_dir.glob("*/record.json")).read_text())
                self.assertEqual(record["checks"]["pad_plan_matches_pin"], expected)

    def test_a_frame_build_submitted_from_another_checkout_keeps_its_pad_plan(self):
        """No ``<group>.submit.json`` on this host (issue #263): the pad plan
        is recovered from the ``build.json`` the shard brought back, so a
        north-analog build keeps its label and is still held to the patch at
        its submitted commit, and a template build records as before."""
        patch = b"frame patch"
        correct = hashlib.sha256(patch).hexdigest()
        commit = "c" * 40
        for case, observed, matches in (
            ("the job installed the pinned patch", correct, True),
            ("the job installed another patch", "f" * 64, False),
            ("a template build", None, None),
        ):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                shard = root / "group" / "s00"
                out = shard / "files/build/out"
                out.mkdir(parents=True)
                (out / "chip_top.gds").write_bytes(b"sample")
                summary = {"pass": True}
                if observed is not None:
                    summary["north_analog_patch_sha256"] = observed
                (out / "build.json").write_text(json.dumps(summary))
                (shard / "status.json").write_text('{"state":"done"}')
                (shard / "run.json").write_text(json.dumps(
                    {"commit": commit, "input_sha256": {"source_tarball": "a" * 64},
                     "exit_code": 0, "outputs": {"found": ["build/out"]}}))
                records_dir = root / "records"
                args = spot.build_parser().parse_args(["build", "record", str(shard), "--no-artifact"])
                with (mock.patch.object(spot, "RUNS_DIR", root),
                      mock.patch.object(spot_record, "pins_at", return_value={}),
                      mock.patch.dict(spot.STAGES["build"], records=records_dir),
                      mock.patch.object(spot_record, "die_check", return_value={"die_matches_pin": True}),
                      mock.patch.object(spot.subprocess, "check_output", return_value=patch) as content,
                      mock.patch.object(spot, "say")):
                    result = spot_record.cmd_record(args)
                record = json.loads(next(records_dir.glob("*/record.json")).read_text())
                recovered = json.loads((root / "group.submit.json").read_text())
                if observed is None:
                    content.assert_not_called()
                    self.assertTrue(record["record_id"].endswith("-template"), record["record_id"])
                    self.assertNotIn("pad_plan", recovered)
                    self.assertNotIn("pad_plan", record)
                    self.assertNotIn("pad_plan_matches_pin", record["checks"])
                    self.assertEqual((record["status"], result), ("pass", 0))
                    continue
                content.assert_called_once_with(
                    ["git", "cat-file", "blob", commit + ":layout/padframe/north-analog.patch"],
                    cwd=spot.REPO_ROOT)
                self.assertTrue(record["record_id"].endswith("-north-analog"), record["record_id"])
                self.assertEqual(recovered["pad_plan"], "north-analog")
                self.assertEqual((record["pad_plan"], record["pad_plan_patch_sha256"]),
                                 ("north-analog", observed))
                self.assertEqual(record["checks"]["pad_plan_matches_pin"], matches)
                self.assertEqual((record["status"], result),
                                 ("pass", 0) if matches else ("fail", 1))


class RedactionTests(unittest.TestCase):
    """``spot_record.Redaction`` replaces the cloud identifiers a shard brings
    back with numbered placeholders (#321, option (a)): the account number, EC2
    instance ids and AMI ids. An id is known by its shape; the account number
    is learned only where a text names it as one, and nothing else is touched:
    a cell name's timestamp suffix, a bare count or the digits inside a digest
    are evidence, however many digits they hold."""

    ACCOUNT = "123456789012"
    OTHER_ACCOUNT = "998877665544"
    STAMP = "210612345678"
    INSTANCE = "i-0123456789abcdef0"
    IMAGE = "ami-0123456789abcdef0"

    def test_an_account_is_learned_where_a_text_names_it_as_one(self):
        for text in (
            f"arn:aws:iam::{self.ACCOUNT}:role/x",
            f"arn:aws-us-gov:s3:::k-{self.ACCOUNT}",
            f"bucket=2am-batch-jobs-{self.ACCOUNT} prefix=jobs",
            f'{{"Bucket": "k-{self.ACCOUNT}"}}',
            f"uploaded s3://klt-jobs-{self.ACCOUNT}/jobs/a/b",
            f'"account_id": "{self.ACCOUNT}"',
            f"AWS_ACCOUNT_ID={self.ACCOUNT}",
            f"<Account>{self.ACCOUNT}</Account>",
        ):
            with self.subTest(text=text):
                redaction = spot_record.Redaction()
                redaction.learn(text)
                self.assertEqual(redaction.text(text), text.replace(self.ACCOUNT, "AWS_ACCOUNT_1"))

    def test_identifiers_take_placeholders_numbered_by_first_appearance(self):
        redaction = spot_record.Redaction()
        text = (
            f"instance=i-01234567 ami={self.IMAGE} bucket=b-{self.ACCOUNT}\n"
            f"instance={self.INSTANCE} {self.INSTANCE} arn:aws:iam::{self.ACCOUNT}:role/x\n"
            f"deadline-{self.ACCOUNT}-{self.OTHER_ACCOUNT}-end s3://k-{self.OTHER_ACCOUNT}/a/b"
        )
        redaction.learn(text)
        self.assertEqual(
            redaction.text(text),
            "instance=EC2_INSTANCE_1 ami=EC2_IMAGE_1 bucket=b-AWS_ACCOUNT_1\n"
            "instance=EC2_INSTANCE_2 EC2_INSTANCE_2 arn:aws:iam::AWS_ACCOUNT_1:role/x\n"
            "deadline-AWS_ACCOUNT_1-AWS_ACCOUNT_2-end s3://k-AWS_ACCOUNT_2/a/b",
        )

    def test_a_learned_account_is_replaced_wherever_it_stands_as_a_whole_number(self):
        redaction = spot_record.Redaction()
        redaction.learn(f"bucket=2am-batch-jobs-{self.ACCOUNT} arn:aws:iam::{self.OTHER_ACCOUNT}:role/x")
        self.assertEqual(
            redaction.text(
                f"role-{self.ACCOUNT}-runner size={self.ACCOUNT} {self.ACCOUNT} k{self.ACCOUNT}\n"
                f"last {self.ACCOUNT}1 and x{self.ACCOUNT}1 are not whole numbers\n"
                f"stamp=20261129120000 ran 1796445061123 ms"
            ),
            "role-AWS_ACCOUNT_1-runner size=AWS_ACCOUNT_1 AWS_ACCOUNT_1 kAWS_ACCOUNT_1\n"
            f"last {self.ACCOUNT}1 and x{self.ACCOUNT}1 are not whole numbers\n"
            "stamp=20261129120000 ran 1796445061123 ms",
        )

    def test_no_account_is_learned_from_a_number_nothing_names_as_one(self):
        for text in (
            f"account_balance={self.ACCOUNT} size={self.ACCOUNT} role-{self.ACCOUNT}-runner",
            f'{{"note": "k-{self.ACCOUNT}"}}',
            f"arn:aws:iam:::role/x store cafe-{self.ACCOUNT}",
            f"bucket=k-{self.ACCOUNT}456",
        ):
            with self.subTest(text=text):
                redaction = spot_record.Redaction()
                redaction.learn(text)
                self.assertEqual(redaction.text(text), text)

    def test_no_run_of_32_hexadecimal_characters_is_ever_altered(self):
        redaction = spot_record.Redaction()
        redaction.learn(f"bucket=2am-batch-jobs-{self.ACCOUNT}")
        for text in (
            "4860b0ca" + self.ACCOUNT + "a25288ec9fed27368c4b5de6cdd18cdbf09a7067b7c7",
            self.ACCOUNT + "b" * 20,
            "c" * 20 + self.ACCOUNT,
            (self.ACCOUNT + "D" * 20).upper(),
        ):
            with self.subTest(text=text):
                self.assertEqual(redaction.text(text), text)
        self.assertEqual(redaction.text(f"k{self.ACCOUNT}"), "kAWS_ACCOUNT_1")

    def test_no_other_twelve_digit_number_is_taken_for_the_account(self):
        digest = "4860b0ca" + self.ACCOUNT + "a25288ec9fed27368c4b"
        redaction = spot_record.Redaction()
        redaction.learn(f"arn:aws:iam::{self.OTHER_ACCOUNT}:role/x")
        for text in (
            f"installed north analog pad plan {digest}",
            f"size={self.ACCOUNT}",
            f"1.{self.ACCOUNT}",
            f'RoleArn arn:aws:iam:::role/x Reading "nmos_6p0_CDNS_{self.ACCOUNT}".',
            "/nix/store/kan4b2s450daf0674v3f1gvskws44dky-user-environment",
            "request 123e4567-e89b-12d3-a456-426614174000",
        ):
            with self.subTest(text=text):
                self.assertEqual(redaction.text(text), text)

    def test_an_id_is_a_whole_lowercase_hex_run_of_eight_to_seventeen(self):
        self.assertEqual(
            spot_record.Redaction().text("i-01234567 ami-01234567"), "EC2_INSTANCE_1 EC2_IMAGE_1"
        )
        for text in (
            f"x{self.INSTANCE}",
            f"mi-{self.INSTANCE[2:]}",
            f"i-{self.INSTANCE[2:]}0123",
            "i-ABCDEF0123456789",
            f"ami-{self.IMAGE[4:]}abcd",
        ):
            with self.subTest(text=text):
                self.assertEqual(spot_record.Redaction().text(text), text)

    def test_redacting_a_redacted_text_changes_nothing(self):
        redaction = spot_record.Redaction()
        text = f"bucket=b-{self.ACCOUNT} instance={self.INSTANCE}"
        redaction.learn(text)
        once = redaction.text(text)
        self.assertEqual(once, "bucket=b-AWS_ACCOUNT_1 instance=EC2_INSTANCE_1")
        redaction.learn(once)
        self.assertEqual(redaction.text(once), once)

    def test_every_string_in_a_structure_is_learned_and_replaced_and_nothing_else_is(self):
        value = {
            "image_id": self.IMAGE,
            "nested": [self.INSTANCE, 7, None, {"deep": f"bucket=jobs-{self.ACCOUNT}"}],
            "sha256": "4860b0ca" + self.ACCOUNT + "a25288ec9fed27368c4b",
        }
        redaction = spot_record.Redaction()
        redaction.learn(value)
        self.assertEqual(
            redaction.value(value),
            {
                "image_id": "EC2_IMAGE_1",
                "nested": ["EC2_INSTANCE_1", 7, None, {"deep": "bucket=jobs-AWS_ACCOUNT_1"}],
                "sha256": "4860b0ca" + self.ACCOUNT + "a25288ec9fed27368c4b",
            },
        )
        self.assertEqual(value["image_id"], self.IMAGE)


class RecordRedactionTests(unittest.TestCase):
    """``record`` on a shard that came back naming its account, instance and
    image: none of them reaches the bundle, in ``record.json``, ``record.md``
    or the copied evidence, wherever in it the account number stands; the
    manifest hashes the redacted bytes; and the shard's own files, every other
    twelve-digit number and every digest stay as they are."""

    ACCOUNT = "123456789012"
    STAMP = "210612345678"
    INSTANCE = "i-0123456789abcdef0"
    RELAUNCH = "i-0fedcba987654321"
    IMAGE = "ami-0123456789abcdef0"
    OTHER_IMAGE = "ami-00000000000000000"
    DIGEST = "4860b0ca" + STAMP + "a25288ec9fed27368c4b5de6cdd18cdbf09a7067b7c7"
    HARNESS = (
        "[harness 2026-11-29T02:53:26Z] instance={instance} type=m7i.4xlarge ami={image} lifecycle=spot\n"
        "[harness 2026-11-29T02:53:26Z] job=cryo4-build-1-s00 bucket=2am-batch-jobs-{account} prefix=jobs\n"
        "[harness 2026-11-29T02:53:26Z] relaunched after a reclaim: instance={relaunch}\n"
        "[layout-job 2026-11-29T00:00:02Z] installed north analog pad plan {digest}\n"
        "[layout-job 2026-11-29T00:00:02Z] assumed arn:aws:iam::{account}:role/eda-runner\n"
    )
    REDACTED_HARNESS = (
        "[harness 2026-11-29T02:53:26Z] instance=EC2_INSTANCE_2 type=m7i.4xlarge ami=EC2_IMAGE_1 lifecycle=spot\n"
        "[harness 2026-11-29T02:53:26Z] job=cryo4-build-1-s00 bucket=2am-batch-jobs-AWS_ACCOUNT_1 prefix=jobs\n"
        "[harness 2026-11-29T02:53:26Z] relaunched after a reclaim: instance=EC2_INSTANCE_1\n"
        "[layout-job 2026-11-29T00:00:02Z] installed north analog pad plan 4860b0ca210612345678a25288ec9fed27368c4b5de6cdd18cdbf09a7067b7c7\n"
        "[layout-job 2026-11-29T00:00:02Z] assumed arn:aws:iam::AWS_ACCOUNT_1:role/eda-runner\n"
    )
    CONSOLE = (
        f'Reading "nmos_6p0_CDNS_{STAMP}".\r\n'
        f'Reading "pmos_6p0_CDNS_{STAMP}".\r\n'
    )
    PLACEHOLDERS = frozenset({"AWS_ACCOUNT_1", "EC2_IMAGE_1", "EC2_IMAGE_2", "EC2_INSTANCE_1", "EC2_INSTANCE_2"})
    FILES = ("build.json", "console.log", "harness.log", "metrics.json", "record.json", "record.md",
             "run.json", "status.json")

    def _shard(self, root: Path) -> Path:
        shard = root / "group" / "s00"
        out = shard / "files/build/out"
        out.mkdir(parents=True)
        (out / "chip_top.gds").write_bytes(b"sample")
        (out / "build.json").write_text(json.dumps({"pass": True, "image": {"base_ami": self.OTHER_IMAGE}}))
        (out / "console.log").write_bytes(self.CONSOLE.encode())
        (out / "metrics.json").write_bytes(f'{{"bytes": {self.STAMP}}}\r\n'.encode())
        (shard / "run.json").write_text(json.dumps(
            {"exit_code": 0, "outputs": {"found": ["build/out"]},
             "image_id": self.IMAGE, "instance_type": "m7i.4xlarge",
             "role": f"cryo4-{self.ACCOUNT}-runner"}))
        (shard / "status.json").write_text(json.dumps(
            {"state": "done", "instance_id": self.RELAUNCH, "ami_id": self.IMAGE,
             "job_id": "cryo4-build-1-s00"}))
        (shard / "harness.log").write_text(self.HARNESS.format(
            instance=self.INSTANCE, image=self.IMAGE, account=self.ACCOUNT,
            relaunch=self.RELAUNCH, digest=self.DIGEST))
        (root / "group.submit.json").write_text(json.dumps(
            {"stage": "build", "group": "group", "commit": self.DIGEST[:40],
             "pins": {}, "tarball_sha256": "a" * 64}))
        return shard

    def _record(self, root: Path, shard: Path) -> tuple[int, Path, dict]:
        records_dir = root / "records"
        args = spot.build_parser().parse_args(["build", "record", str(shard), "--no-artifact"])
        with (mock.patch.object(spot, "RUNS_DIR", root),
              mock.patch.dict(spot.STAGES["build"], records=records_dir),
              mock.patch.object(spot_record, "die_check", return_value={"die_matches_pin": True}),
              mock.patch.object(spot, "say")):
            result = spot_record.cmd_record(args)
        path, = records_dir.glob("*/record.json")
        return result, path.parent, json.loads(path.read_text())

    def test_no_identifier_reaches_the_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result, bundle, record = self._record(root, self._shard(root))
            self.assertEqual((record["status"], result), ("pass", 0))
            files = sorted(p for p in bundle.rglob("*") if p.is_file())
            self.assertEqual([p.name for p in files], list(self.FILES))
            for path in files:
                text = path.read_text()
                for identifier in (self.INSTANCE, self.RELAUNCH, self.IMAGE, self.OTHER_IMAGE):
                    self.assertNotIn(identifier, text, f"{identifier} is in {path.name}")
                for standing in (f"batch-jobs-{self.ACCOUNT}", f"::{self.ACCOUNT}:",
                                 f"cryo4-{self.ACCOUNT}-runner"):
                    self.assertNotIn(standing, text, f"the account is in {path.name}")
                self.assertEqual(spot_record.Redaction().text(text), text, f"left to redact in {path.name}")
            self.assertEqual(record["job"]["image_id"], "EC2_IMAGE_1")
            self.assertIn("**image_id**: EC2_IMAGE_1", (bundle / "record.md").read_text())
            self.assertEqual(
                json.loads((bundle / "run.json").read_text()),
                {"exit_code": 0, "outputs": {"found": ["build/out"]},
                 "image_id": "EC2_IMAGE_1", "instance_type": "m7i.4xlarge",
                 "role": "cryo4-AWS_ACCOUNT_1-runner"})
            self.assertEqual(
                json.loads((bundle / "status.json").read_text()),
                {"state": "done", "instance_id": "EC2_INSTANCE_1", "ami_id": "EC2_IMAGE_1",
                 "job_id": "cryo4-build-1-s00"})
            self.assertEqual((bundle / "harness.log").read_text(), self.REDACTED_HARNESS)
            self.assertEqual(
                json.loads((bundle / "build.json").read_text())["image"]["base_ami"], "EC2_IMAGE_2")

    def test_the_manifest_hashes_the_redacted_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, bundle, record = self._record(Path(tmp), self._shard(Path(tmp)))
            self.assertEqual(spot.records.check_intact(bundle), [])
            manifest = {entry["path"]: entry for entry in record["evidence"]}
            self.assertEqual(sorted(manifest), [n for n in self.FILES if not n.startswith("record.")])
            for name, entry in manifest.items():
                data = (bundle / name).read_bytes()
                self.assertEqual((entry["sha256"], entry["bytes"]),
                                 (hashlib.sha256(data).hexdigest(), len(data)), name)
    def test_one_placeholder_per_value_across_the_whole_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, bundle, _ = self._record(Path(tmp), self._shard(Path(tmp)))
            placeholders = set()
            for path in sorted(bundle.iterdir()):
                placeholders.update(re.findall(r"(?:AWS_ACCOUNT|EC2_INSTANCE|EC2_IMAGE)_\d+", path.read_text()))
            self.assertEqual(placeholders, self.PLACEHOLDERS)

    def test_the_shard_its_other_numbers_and_its_digests_stay_as_they_are(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shard = self._shard(root)
            before = {p: p.read_bytes() for p in shard.rglob("*") if p.is_file()}
            _, bundle, record = self._record(root, shard)
            self.assertEqual({p: p.read_bytes() for p in shard.rglob("*") if p.is_file()}, before)
            for name in ("console.log", "metrics.json"):
                self.assertEqual((bundle / name).read_bytes(), before[shard / "files/build/out" / name], name)
            self.assertIn(self.DIGEST, (bundle / "harness.log").read_text())
            self.assertEqual(
                (record["repo_commit"], record["job"]["instance_type"], record["source_tarball_sha256"]),
                (self.DIGEST[:40], "m7i.4xlarge", "a" * 64))

    def test_copy_evidence_rewrites_text_and_leaves_what_is_not_text_alone(self):
        binary = b"\xff\xfe\x00" + self.INSTANCE.encode()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "harness.log").write_bytes(
                f"instance={self.INSTANCE} bucket=2am-batch-jobs-{self.ACCOUNT}\n".encode())
            (root / "src" / "image.bin").write_bytes(binary)
            (root / "src" / "plain.txt").write_bytes(b"nothing to replace\r\n")
            (root / "src" / "flow").mkdir()
            (root / "src" / "flow" / "image.json").write_text(
                json.dumps({"id": self.IMAGE, "role": f"cryo4-{self.ACCOUNT}-runner"}))
            bundle = root / "bundle"
            bundle.mkdir()
            spot_record.copy_evidence(
                bundle, {name: root / "src" / name for name in ("harness.log", "image.bin", "plain.txt", "flow")},
                spot_record.Redaction())
            self.assertEqual(
                (bundle / "harness.log").read_bytes(),
                b"instance=EC2_INSTANCE_1 bucket=2am-batch-jobs-AWS_ACCOUNT_1\n")
            self.assertEqual((bundle / "image.bin").read_bytes(), binary)
            self.assertEqual((bundle / "plain.txt").read_bytes(), b"nothing to replace\r\n")
            self.assertEqual(
                (bundle / "flow" / "image.json").read_text(),
                '{"id": "EC2_IMAGE_1", "role": "cryo4-AWS_ACCOUNT_1-runner"}')
            self.assertEqual(
                (root / "src" / "flow" / "image.json").read_text(),
                json.dumps({"id": self.IMAGE, "role": f"cryo4-{self.ACCOUNT}-runner"}))


class DiecheckVerdictTests(unittest.TestCase):
    """A verdict that outlived its budget is a recorded timeout; a report
    missing for any other reason is still an error; a job that reached its
    summary is a ``fail``, never an ``error``, whatever the harness state."""

    LVS = {"status": "match", "mismatch_count": 0, "error_count": 0,
           "category_error_counts": {}, "counts": {}, "provenance": {}}
    # What klt writes for a selection that found nothing: clean_partial, its
    # categories asserted, the decks it leaves out listed and nothing else skipped.
    DRC = {
        "status": "clean_partial", "violation_count": 0, "rule_counts": {}, "provenance": {},
        "engine": "klayout", "coverage_assertion": {"satisfied": True},
        "native_deck": {"deck_selection": {"selected": ["a"], "started": ["a"], "omitted": ["b"], "not_reached": []}},
        "coverage": {"rule_categories": ["A.1", "B.2"], "skipped": [{"id": 'native_deck:b', "reason": "not_selected"}]},
    }
    CUP = {**DRC, "status": "violations", "violations": []}
    CENSUS = {"pass": True, "failures": [], "pin": PINS["diecheck"]["cup_census"],
              "report": {"items": 0, "rule_counts": {}}}
    OPEN = {"status": "mismatch", "mismatch_count": 1, "category_error_counts": {},
            "mismatches": [{"net": "OPEN_CTRL_CLK", "instance": "Xctrl"}]}
    NO_BUDGET = {"lvs": 900, "drc": 3600, "density": 0, "antenna": 0, "cup": 0}

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.out = self.root / "out"
        self.out.mkdir()
        self.gds, self.routed = self.root / "die.gds", self.root / "routed.def"
        self.gds.write_bytes(b"gds\n")
        self.routed.write_bytes(b"def\n")
        (self.out / "pins.json").write_text(
            json.dumps({"gds_sha256": "g" * 64, "abstract_cells": [], "unlabelled": [],
                        "terminals": []})
        )

    def write(self, name, document):
        (self.out / name).write_text(json.dumps(document))

    def decks(self, census=None):
        """The four deck reports and the census a clean die check writes: the
        precheck's three selections clean, the CUP deck's markers censused."""
        self.write("drc.json", self.DRC)
        self.write("drc-density.json", self.DRC)
        self.write("drc-antenna.json", self.DRC)
        self.write("drc-cup.json", self.CUP)
        self.write("cup-census.json", self.CENSUS if census is None else census)

    def compare(self):
        self.write("lvs.json", self.LVS)
        self.write("lvs-open.json", self.OPEN)

    def verdicts(self, **calls):
        """``summary.py diecheck`` on what is in ``out``: ``rc_*`` are the
        job's exit codes, ``budget_*`` its wall budgets (0: none)."""
        calls = {"rc_lvs": 0, "rc_open": 3, "rc_drc": 0, "rc_density": 0, "rc_antenna": 0,
                 "rc_cup": 3, "rc_check": 0, "rc_check_open": 0, "break_pin": "ctrl.clk",
                 "budget_lvs": 900, "budget_drc": 3600, "budget_density": 0,
                 "budget_antenna": 0, "budget_cup": 0, **calls}
        rc = {name[3:]: value for name, value in calls.items() if name.startswith("rc_")}
        budgets = {name[7:]: value for name, value in calls.items() if name.startswith("budget_")}
        return SUMMARY.diecheck_verdicts(self.out, self.gds, self.routed, rc, budgets, calls["break_pin"])

    def test_a_compare_that_outlived_its_budget_is_a_timeout_and_cannot_pass(self):
        self.decks()
        verdicts = self.verdicts(rc_lvs=124, rc_open=-2, rc_check=-2, rc_check_open=-2)
        self.assertFalse(verdicts["pass"])
        self.assertEqual(verdicts["lvs"], {"status": "timeout", "exit_code": 124,
                                            "budget_s": 900})
        self.assertEqual(verdicts["open_control"]["exit_code"], -2)
        self.assertEqual(verdicts["open_control"]["skipped"],
                         "the compare produced no report")
        self.assertEqual(verdicts["drc"]["status"], "clean")
        self.assertEqual(verdicts["options"]["budget"], self.NO_BUDGET)
        self.assertIsNone(verdicts["check"]["layout_scope"])

    def test_a_report_missing_without_a_timeout_is_an_error(self):
        with self.assertRaises(FileNotFoundError):
            self.verdicts(rc_lvs=1, rc_open=-2)

    def test_a_missing_report_after_unbudgeted_exit_137_is_an_error(self):
        self.decks()
        with self.assertRaises(FileNotFoundError):
            self.verdicts(rc_lvs=137, rc_open=-2, budget_lvs=0)
        self.write("lvs.json", self.LVS)
        with self.assertRaises(FileNotFoundError):
            self.verdicts(rc_open=137, budget_lvs=0)
        (self.out / "drc.json").unlink()
        with self.assertRaises(FileNotFoundError):
            self.verdicts(rc_open=-1, rc_drc=137, budget_drc=0)

    def test_a_clean_run_passes_with_its_control_and_its_census(self):
        self.compare()
        self.decks()
        verdicts = self.verdicts()
        self.assertTrue(verdicts["pass"], verdicts)
        self.assertEqual(verdicts["drc"]["status"], "clean")
        self.assertEqual(
            [(stage["stage"], stage["decks"], stage["status"], stage["clean"], stage["exit_code"]) for stage in verdicts["drc"]["stages"]],
            [("drc", "all,-antenna,-density,-cup", "clean_partial", True, 0), ("density", "density", "clean_partial", True, 0),
             ("antenna", "antenna", "clean_partial", True, 0), ("cup", "cup", "violations", False, 3)],
        )
        self.assertEqual((verdicts["drc"]["status"], verdicts["drc"]["categories"]), ("clean", 6))
        self.assertEqual(
            [{k: stage[k] for k in ("asserted", "categories", "selected_decks", "omitted_decks")} for stage in verdicts["drc"]["stages"]],
            [{"asserted": True, "categories": 2, "selected_decks": 1, "omitted_decks": 1}] * 4,
        )
        self.assertEqual(verdicts["options"]["drc"]["decks"], PINS["diecheck"]["decks"])
        self.assertTrue(verdicts["drc"]["cup_census"]["pass"])
        self.assertEqual(
            self.fields({"state": "done", "ok": True})["status"], "pass"
        )

    def test_a_selection_whose_categories_were_not_asserted_is_not_clean(self):
        """klt exits 0 with clean_partial for a narrowed selection; the die
        check counts it only when the categories were asserted over a fully
        measured selection and nothing else was skipped."""
        self.compare()
        self.decks()
        for what, break_report in (
            ("no assertion", lambda r: r.pop("coverage_assertion")),
            ("an unsatisfied assertion", lambda r: r["coverage_assertion"].update(satisfied=False)),
            ("a deck that never started", lambda r: r["native_deck"]["deck_selection"].update(not_reached=["a"])),
            ("an unmeasured selection", lambda r: r["native_deck"]["deck_selection"].update(omitted=None)),
            ("a rule skipped for another reason", lambda r: r["coverage"]["skipped"].append({"id": "x", "reason": "absent_input_layer"})),
            ("a deck omitted that the report does not list", lambda r: r["coverage"].update(skipped=[])),
        ):
            with self.subTest(what=what):
                report = json.loads(json.dumps(self.DRC))
                break_report(report)
                self.write("drc-density.json", report)
                verdicts = self.verdicts()
                self.assertFalse(verdicts["pass"], what)
                self.assertFalse(verdicts["drc"]["stages"][1]["clean"], what)
                self.assertEqual((verdicts["drc"]["status"], verdicts["drc"]["violation_count"]), ("clean_partial", 0))

    def test_a_selection_that_timed_out_cannot_be_clean(self):
        """The verdict is the precheck's three selections: a deck that did not
        finish leaves the DRC verdict a timeout, whatever the others found."""
        self.compare()
        self.decks()
        (self.out / "drc-density.json").unlink()
        verdicts = self.verdicts(rc_density=124)
        self.assertFalse(verdicts["pass"])
        self.assertEqual(verdicts["drc"]["status"], "timeout")
        self.assertIsNone(verdicts["drc"]["violation_count"])
        self.assertEqual(verdicts["drc"]["stages"][1], {
            "stage": "density", "decks": "density", "report": "drc-density.json",
            "status": "timeout", "exit_code": 124, "budget_s": 0, "clean": False,
        })

    def test_a_violation_in_any_selection_fails_the_verdict(self):
        self.compare()
        self.decks()
        self.write("drc-antenna.json", {**self.DRC, "status": "violations", "violation_count": 12,
                                        "rule_counts": {"ANT.16_ii_ANT.4": 12}})
        verdicts = self.verdicts(rc_antenna=3)
        self.assertFalse(verdicts["pass"])
        self.assertEqual((verdicts["drc"]["status"], verdicts["drc"]["exit_code"]), ("violations", 3))
        self.assertEqual((verdicts["drc"]["violation_count"], verdicts["drc"]["rule_counts"]), (12, {"ANT.16_ii_ANT.4": 12}))
        self.assertEqual(verdicts["drc"]["stages"][-1]["violation_count"], 0)
        self.assertEqual(verdicts["drc"]["status"], "violations")

    def test_a_census_that_did_not_hold_fails_the_check(self):
        self.compare()
        self.decks({"pass": False, "failures": ["the census found flat_sha256 f, and pins p"],
                    "pin": PINS["diecheck"]["cup_census"],
                    "report": {"items": 0, "rule_counts": {}}})
        verdicts = self.verdicts()
        self.assertFalse(verdicts["pass"])
        self.assertEqual(verdicts["drc"]["status"], "clean")
        self.assertFalse(verdicts["drc"]["cup_census"]["pass"])

    def test_a_missing_census_is_a_failed_one_never_a_missing_verdict(self):
        self.compare()
        self.decks()
        (self.out / "cup-census.json").unlink()
        verdicts = self.verdicts()
        self.assertFalse(verdicts["pass"])
        self.assertEqual(verdicts["drc"]["cup_census"], {
            "pass": False, "failures": ["cup-census.json is missing: the census did not run"]})

    def test_a_census_that_could_not_run_is_recorded_as_failed(self):
        self.compare()
        self.decks({"pass": False, "failures": ["the census could not run: CensusError: no file at x"]})
        self.assertFalse(self.verdicts()["pass"])

    def test_a_cup_deck_without_a_report_leaves_the_census_failed(self):
        self.compare()
        self.decks()
        (self.out / "drc-cup.json").unlink()
        verdicts = self.verdicts(rc_cup=124, budget_cup=400)
        self.assertFalse(verdicts["pass"])
        self.assertEqual(verdicts["drc"]["stages"][-1]["status"], "timeout")
        self.assertEqual(verdicts["drc"]["status"], "clean")
        self.assertEqual(verdicts["drc"]["cup_census"]["failures"],
                         ["the CUP deck produced no report (exit 124, budget 400s)"])

    def test_the_summary_refuses_a_census_that_describes_another_report(self):
        self.compare()
        self.decks({**self.CENSUS, "report": {"items": 696, "rule_counts": {"CUP.3": 696}}})
        with self.assertRaisesRegex(ValueError, "disagrees with drc-cup.json"):
            self.verdicts()

    def test_unfinished_json_is_an_error_without_a_budgeted_sigkill(self):
        (self.out / "lvs.json").write_text("{")
        for rc, budget in ((1, 9), (124, 9), (137, 0)):
            with self.subTest(rc=rc, budget=budget), self.assertRaises(json.JSONDecodeError):
                self.verdicts(rc_lvs=rc, budget_lvs=budget)

    def fields(self, result, **calls):
        self.write("diecheck.json", self.verdicts(**calls))
        staged = {"pins": PINS, "input": {
            "gds": {"sha256": SUMMARY.digest(self.gds)},
            "def": {"sha256": SUMMARY.digest(self.routed)},
            "break": "ctrl.clk", "budget": {"lvs": 900, "drc": 3600},
        }}
        return spot_record._diecheck_fields(self.out, staged, result, self.root, mock.Mock())

    def test_record_checks_report_provenance_even_when_lvs_timed_out(self):
        timeout = dict(rc_lvs=124, rc_open=-2, rc_check=-2, rc_check_open=-2)
        provenance = {"klt_git_commit": PINS["klt_last_verified_commit"]}
        self.decks()
        self.write("drc.json", {**self.DRC, "provenance": provenance})
        self.assertEqual(self.fields({"ok": False}, **timeout)["status"], "fail")
        self.write("drc.json", {**self.DRC, "provenance": {"klt_git_commit": "0" * 40}})
        with self.assertRaisesRegex(spot.DriverError, "drc report used klt"):
            self.fields({"ok": False}, **timeout)
        self.write("drc.json", self.DRC)
        self.write("drc-antenna.json", {**self.DRC, "provenance": {"klt_git_commit": "0" * 40}})
        with self.assertRaisesRegex(spot.DriverError, "antenna report used klt"):
            self.fields({"ok": False}, **timeout)

    def test_a_timed_out_compare_is_a_fail_record_that_keeps_the_drc_verdict(self):
        self.decks()
        # The harness maps exit 124 to state "timeout"; that is what it writes.
        fields = self.fields({"state": "timeout", "ok": False}, rc_lvs=124, rc_open=-2,
                             rc_check=-2, rc_check_open=-2)
        self.assertEqual(fields["status"], "fail")
        self.assertEqual(fields["lvs"]["status"], "timeout")
        self.assertEqual(fields["open_control"]["exit_code"], -2)
        self.assertEqual((fields["drc"]["status"], fields["drc"]["exit_code"], fields["drc"]["violation_count"]),
                         ("clean", 0, 0))
        self.assertEqual([stage["budget_s"] for stage in fields["drc"]["stages"]], [3600, 0, 0, 0])
        self.assertEqual(fields["options"]["budget"], self.NO_BUDGET)

    def test_record_refuses_a_census_that_passed_under_another_pin(self):
        self.compare()
        self.decks()
        staged = {"pins": {**PINS, "diecheck": {"decks": PINS["diecheck"]["decks"], "cup_census": {
            **PINS["diecheck"]["cup_census"], "flat_sha256": "f" * 64}}},
            "input": {"gds": {"sha256": SUMMARY.digest(self.gds)},
                      "def": {"sha256": SUMMARY.digest(self.routed)},
                      "break": "ctrl.clk", "budget": {}}}
        self.write("diecheck.json", self.verdicts())
        with self.assertRaisesRegex(spot.DriverError, "CUP census passed under a pin"):
            spot_record._diecheck_fields(self.out, staged, {"state": "done", "ok": True}, self.root, mock.Mock())
        self.write("drc-cup.json", {**self.CUP, "violations": [{"rule": "CUP.3"}]})
        with self.assertRaisesRegex(spot.DriverError, "disagrees with the CUP deck report"):
            spot_record._diecheck_fields(self.out, staged | {"pins": PINS}, {"state": "done", "ok": True}, self.root, mock.Mock())

    def test_a_job_killed_at_the_cap_leaves_no_summary_and_is_an_error(self):
        fields = spot_record._diecheck_fields(
            self.out, {"input": {}}, {"state": "timeout", "ok": False}, self.root,
            mock.Mock(),
        )
        self.assertEqual(fields, {"status": "error"})

    def test_a_mismatched_compare_is_a_fail_whatever_the_harness_state(self):
        self.decks()
        self.compare()
        self.write("lvs.json", {**self.LVS, "status": "mismatch", "mismatch_count": 1})
        fields = self.fields({"state": "failed", "ok": False}, rc_lvs=3)
        self.assertEqual(fields["status"], "fail")
        self.assertEqual(fields["lvs"]["status"], "mismatch")
        self.assertEqual(fields["open_control"]["status"], "mismatch")

    def test_a_report_lost_after_the_summary_is_an_error_record(self):
        """The summary refuses to describe a report that was never written,
        so this is the one way a report is missing without a timeout: it was
        there when diecheck.json was written and is gone from the shard."""
        self.compare()
        self.decks()
        self.write("diecheck.json", self.verdicts())
        (self.out / "lvs.json").unlink()
        staged = {"pins": PINS, "input": {
            "gds": {"sha256": SUMMARY.digest(self.gds)},
            "def": {"sha256": SUMMARY.digest(self.routed)},
            "break": "ctrl.clk", "budget": {"lvs": 900, "drc": 3600},
        }}
        fields = spot_record._diecheck_fields(
            self.out, staged, {"state": "done", "ok": True}, self.root, mock.Mock()
        )
        self.assertEqual(fields["status"], "error")
        self.assertEqual(set(fields) - {"status"}, {"lvs", "open_control", "drc"})


class CheckPinsTests(unittest.TestCase):
    """``submit``'s pin check: one read of ``toolchain.json``, and a missing
    ``klt`` command stops the submit before anything is staged."""

    def test_check_pins_reads_the_pin_file_once(self):
        pins = toolchain_pin.load()
        help_text = klt_help_listing(*pins["klt_required_commands"])
        with (
            mock.patch.object(toolchain_pin, "load", wraps=toolchain_pin.load) as load,
            mock.patch.object(toolchain_pin, "klt_help", return_value=help_text),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(spot.check_pins(), pins)
        self.assertEqual(load.call_count, 1)

    def test_submit_stops_with_exit_1_when_a_pinned_command_is_missing(self):
        missing, *rest = PINS["klt_required_commands"]
        err = io.StringIO()
        with (
            mock.patch.object(
                toolchain_pin, "klt_help", return_value=klt_help_listing(*rest)
            ),
            mock.patch.object(
                spot, "head_and_clean", side_effect=AssertionError("past the pins")
            ) as next_step,
            redirect_stderr(err),
        ):
            rc = spot.main(["build", "submit", "--dry-run"])
        self.assertEqual(rc, 1)
        next_step.assert_not_called()
        self.assertIn(f"error: klt '{missing}' is required by", err.getvalue())
        self.assertIn("uv tool install " + PINS["klt_install"], err.getvalue())
        self.assertIn(
            "error: toolchain check failed (see the errors above); nothing was submitted",
            err.getvalue(),
        )


PRECHECK_RUNS_ON_LINUX_ONLY = unittest.skipUnless(
    sys.platform == "linux",
    "layout/jobs/precheck.sh is a Spot-fleet job script, Linux-only by design "
    "(nproc, /proc/meminfo, GNU find and cp); the fleet runs Linux",
)


class JobScriptTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        stubs = self.root / "stub-bin"
        stubs.mkdir()
        (stubs / "nix").write_text(NIX)
        (stubs / "make").write_text(MAKE)
        for tool in ("klayout", "magic", "yosys", "openroad"):
            (stubs / tool).write_text(f"#!/bin/sh\necho '{tool} stub 1.0'\n")
        for stub in stubs.iterdir():
            stub.chmod(stub.stat().st_mode | 0o755)
        jobs = self.root / "layout" / "jobs"
        jobs.mkdir(parents=True)
        for script in (LAYOUT / "jobs").iterdir():
            if script.is_file():
                (jobs / script.name).write_bytes(script.read_bytes())
        (self.root / "layout" / "toolchain.json").write_bytes(
            (LAYOUT / "toolchain.json").read_bytes()
        )
        (self.root / "layout" / "vendor" / "template").mkdir(parents=True)
        precheck = self.root / "layout" / "vendor" / "precheck"
        precheck.mkdir()
        (precheck / "precheck.py").write_text(PRECHECK)
        self.stub_gds = self.root / "stub.gds"
        self.stub_gds.write_bytes(b"stub gds bytes\n")
        self.log = self.root / "stub.log"
        self.env = {
            **os.environ,
            "PATH": f"{stubs}:{os.environ['PATH']}",
            "STUB_LOG": str(self.log),
            "STUB_GDS": str(self.stub_gds),
            "STUB_PDK_COMMIT": PDK_COMMIT,
            "STUB_KLT_VERSION": json.dumps({"git_commit": PINS["klt_last_verified_commit"], "dirty": False}),
        }

    def run_job(self, script, *args, **env):
        return subprocess.run(
            ["bash", f"layout/jobs/{script}", *args],
            cwd=self.root,
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=300,
        )

    def out(self, *parts):
        return json.loads((self.root.joinpath(*parts)).read_text())

    def test_build_passes_every_pin_to_make_and_records_the_gds(self):
        result = self.run_job("build.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        out = self.root / "build" / "out"
        self.assertEqual(
            (out / "chip_top.gds").read_bytes(), self.stub_gds.read_bytes()
        )
        build = self.out("build", "out", "build.json")
        self.assertTrue(build["pass"])
        self.assertEqual(build["target"], "librelane-condensed")
        self.assertEqual(
            build["make"],
            {
                "SLOT": TEMPLATE["slot"],
                "SCL": TEMPLATE["scl"],
                "PAD": TEMPLATE["pad"],
                "SRAM": TEMPLATE["sram"],
            },
        )
        self.assertEqual(
            build["gds"],
            {
                "name": "chip_top.gds",
                "bytes": self.stub_gds.stat().st_size,
                "sha256": hashlib.sha256(self.stub_gds.read_bytes()).hexdigest(),
            },
        )
        self.assertEqual(build["tools"]["nix"], "nix (Nix) " + PINS["nix"]["version"])
        self.assertEqual(
            build["pdk"]["open_pdks_commit_observed"],
            [f"open_pdks {PDK_COMMIT} https://stub"],
        )
        self.assertEqual(
            self.out("build", "out", "metrics.json"),
            {"design__instance__area__uturn": 1},
        )
        invokes = [line.split(" ", 1)[1] for line in self.log.read_text().splitlines()]
        self.assertEqual(
            invokes,
            [
                "clone-pdk SLOT=1x1 SCL=gf180mcu_fd_sc_mcu7t5v0 PAD=gf180mcu_fd_io SRAM=gf180mcu_fd_ip_sram",
                "librelane-condensed SLOT=1x1 SCL=gf180mcu_fd_sc_mcu7t5v0 PAD=gf180mcu_fd_io SRAM=gf180mcu_fd_ip_sram",
            ],
        )

    def test_probe_stops_before_the_flow(self):
        result = self.run_job("build.sh", "--probe")
        self.assertEqual(result.returncode, 0, result.stderr)
        build = self.out("build", "out", "build.json")
        self.assertEqual((build["pass"], build["probe"]), (False, True))
        self.assertNotIn("librelane-condensed", self.log.read_text())

    def phase_names(self, *parts):
        """Every phase phases.txt names but the closing `done` line, which the
        job writes after the record."""
        text = self.root.joinpath(*parts, "phases.txt").read_text()
        names = [line.split(" ", 2)[2].strip() for line in text.splitlines()]
        return [name for name in names if not name.startswith("done")]

    def test_build_wall_seconds_cover_the_flow_itself(self):
        """The last phase has no successor when build.json is written, and it
        is the flow: the phase that takes the hour on the fleet."""
        self.run_job("build.sh")
        wall = self.out("build", "out", "build.json")["wall_seconds"]
        self.assertEqual(set(wall), set(self.phase_names("build", "out")))
        self.assertTrue(all(seconds >= 0 for seconds in wall.values()), wall)

    def test_a_failed_flow_is_a_failed_shard_without_a_gds(self):
        result = self.run_job("build.sh", STUB_FAIL_FLOW="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "build" / "out" / "chip_top.gds").exists())
        self.assertIn(
            "FlowError: stub failure",
            (self.root / "build" / "out" / "console.log").read_text(),
        )
        self.assertIn("FAILED", result.stderr)

    def test_a_pdk_at_another_revision_stops_the_job(self):
        result = self.run_job("build.sh", STUB_PDK_COMMIT="0" * 40)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not pin open_pdks", result.stderr)
        self.assertNotIn("librelane-condensed", self.log.read_text())

    @PRECHECK_RUNS_ON_LINUX_ONLY
    def test_precheck_records_the_options_and_the_verdict(self):
        result = self.run_job(
            "precheck.sh",
            "stub.gds",
            "precheck/out",
            "--cob",
            "--id",
            "DEADBEEF",
            "--threads",
            "3",
            "--workers",
            "2",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        out = self.root / "precheck" / "out"
        verdict = self.out("precheck", "out", "precheck.json")
        self.assertTrue(verdict["pass"])
        self.assertEqual(
            verdict["options"],
            {
                "top": PINS["die"]["top"],
                "slot": PINS["die"]["slot"],
                "id": "DEADBEEF",
                "cob": True,
                "threads": 3,
                "workers": "2",
            },
        )
        seen = self.out("precheck", "out", "flow", "final", "metrics.json")
        self.assertEqual(
            (seen["cob"], seen["id"], seen["threads"], seen["workers"]),
            (True, "DEADBEEF", "3", "2"),
        )
        self.assertEqual(seen["top"], PINS["die"]["top"])
        self.assertEqual(
            verdict["input"],
            {
                "name": "stub.gds",
                "bytes": self.stub_gds.stat().st_size,
                "sha256": hashlib.sha256(self.stub_gds.read_bytes()).hexdigest(),
            },
        )
        self.assertTrue((out / "flow" / "final" / "checker.log").is_file())

    @PRECHECK_RUNS_ON_LINUX_ONLY
    def test_precheck_default_workers_are_bounded_and_the_id_defaults(self):
        self.run_job("precheck.sh", "stub.gds", "precheck/out")
        options = self.out("precheck", "out", "precheck.json")["options"]
        self.assertEqual(
            (options["cob"], options["id"], options["threads"]), (False, "FFFFFFFF", 2)
        )
        self.assertTrue(1 <= int(options["workers"]) <= 8, options["workers"])

    @PRECHECK_RUNS_ON_LINUX_ONLY
    def test_precheck_wall_seconds_cover_the_flow_itself(self):
        self.run_job("precheck.sh", "stub.gds", "precheck/out")
        wall = self.out("precheck", "out", "precheck.json")["wall_seconds"]
        self.assertEqual(set(wall), set(self.phase_names("precheck", "out")))
        self.assertTrue(all(seconds >= 0 for seconds in wall.values()), wall)

    @PRECHECK_RUNS_ON_LINUX_ONLY
    def test_a_failing_precheck_is_a_failing_verdict_with_its_evidence(self):
        result = self.run_job(
            "precheck.sh", "stub.gds", "precheck/out", STUB_PRECHECK_RC="1"
        )
        self.assertEqual(result.returncode, 1)
        verdict = self.out("precheck", "out", "precheck.json")
        self.assertEqual((verdict["pass"], verdict["exit_code"]), (False, 1))
        self.assertTrue(
            (
                self.root / "precheck" / "out" / "flow" / "final" / "metrics.json"
            ).is_file()
        )

    def test_nix_env_tools_records_stub_toolchain(self):
        result = self.run_job("nix-env.sh", "tools")
        self.assertEqual(result.returncode, 0, result.stderr)
        tools = json.loads(result.stdout)
        self.assertEqual(tools["nix"], "nix (Nix) " + PINS["nix"]["version"])
        self.assertEqual(tools["klayout"], "klayout stub 1.0")
        self.assertTrue(tools["paths"]["klayout"].endswith("/stub-bin/klayout"))

    def test_setup_ignores_subdirectories_under_layout_jobs(self):
        layout_copy = self.root / "layout-with-cache"
        (layout_copy / "jobs" / "__pycache__").mkdir(parents=True)
        for script in (LAYOUT / "jobs").iterdir():
            if script.is_file():
                (layout_copy / "jobs" / script.name).write_bytes(script.read_bytes())
        (layout_copy / "toolchain.json").write_bytes(
            (LAYOUT / "toolchain.json").read_bytes()
        )
        probe = JobScriptTests("test_nix_env_tools_records_stub_toolchain")
        with mock.patch(f"{__name__}.LAYOUT", layout_copy):
            try:
                probe.setUp()
            finally:
                probe.doCleanups()

    def fill(self, *env, config="KLAYOUT_FILLER_OPTIONS:\n  Metal2_ignore_active: true\n", **run_env):
        """A template holding the filler option and the stub deck, and a
        klayout that writes the output the job asks for."""
        klayout = self.root / "stub-bin" / "klayout"
        klayout.write_text(KLAYOUT_FILL)
        template = self.root / "layout" / "vendor" / "template"
        (template / "librelane").mkdir(parents=True)
        (template / "librelane" / "config.yaml").write_text(config)
        scripts = (
            template / "gf180mcu" / PINS["wafer_space"]["pdk"]["name"]
            / "libs.tech" / "klayout" / "tech" / "scripts"
        )
        scripts.mkdir(parents=True)
        for name in ("fill_all.rb", "fill_comp.rb", "fill_poly2.rb", "fill_metal.rb"):
            (scripts / name).write_text(f"# stub {name}\n")
        self.scripts = scripts
        return self.run_job("fill.sh", "stub.gds", "fill/out", *env, **run_env)

    def test_the_fill_runs_the_pinned_deck_in_the_dev_shell_and_names_both_streams(
        self,
    ):
        """The job fills the GDS it was given with the pinned deck in the
        flake's dev shell, and names the stream it was given and the one it
        wrote by sha256."""
        result = self.fill()
        self.assertEqual(result.returncode, 0, result.stderr)
        out = self.root / "fill" / "out"
        given = self.stub_gds.read_bytes()
        filled = f"filled {hashlib.sha256(given).hexdigest()}\n"
        self.assertEqual((out / "chip_top.gds").read_text(), filled)
        self.assertEqual(
            (out / "output.sha256").read_text().split(),
            [hashlib.sha256(filled.encode()).hexdigest(), str(out / "chip_top.gds")],
        )
        self.assertEqual(
            (out / "input.sha256").read_text().split(),
            [hashlib.sha256(given).hexdigest(), str(self.stub_gds.resolve())],
        )
        self.assertEqual(
            (out / "fill-scripts.sha256").read_text().split()[::2],
            [
                hashlib.sha256(f"# stub {name}\n".encode()).hexdigest()
                for name in ("fill_all.rb", "fill_comp.rb", "fill_poly2.rb", "fill_metal.rb")
            ],
        )
        tools = json.loads((out / "tools.json").read_text())
        self.assertEqual(tools["klayout"], "klayout stub 0.30.12")
        self.assertIn(
            f"klayout -b -r {self.root}/layout/jobs/invoke-fill.rb "
            f"-rd deck={self.scripts}/fill_all.rb -rd input={self.stub_gds.resolve()} "
            f"-rd output={out}/chip_top.gds",
            self.log.read_text(),
        )
        phases = [
            line.split(" ", 2)[2] for line in (out / "phases.txt").read_text().splitlines()
        ]
        self.assertEqual(phases[0], f"install nix {PINS['nix']['version']}")
        self.assertEqual(
            phases[-1],
            "done: chip_top.gds " + hashlib.sha256(filled.encode()).hexdigest(),
        )

    def test_a_fill_that_writes_no_stream_is_a_failed_shard(self):
        result = self.fill(STUB_FILL_SILENT="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("FATAL: the fill finished without producing", result.stderr)
        self.assertFalse((self.root / "fill" / "out" / "output.sha256").exists())

    def test_the_fill_needs_the_template_s_own_metal2_setting(self):
        result = self.fill(
            config="KLAYOUT_FILLER_OPTIONS:\n  Metal2_ignore_active: false\n"
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn(
            "KLAYOUT_FILLER_OPTIONS no longer sets Metal2_ignore_active: true",
            result.stderr,
        )
        self.assertNotIn("klayout -b", self.log.read_text() if self.log.is_file() else "")

    def diecheck_stubs(self):
        """A routed DEF, a venv that already holds the stub klt, and the deck
        the bootstrap's PDK would have fetched."""
        routed = self.root / "stub.def"
        routed.write_bytes(b"stub def bytes\n")
        klt = self.root / "klt-home" / "bin"
        klt.mkdir(parents=True)
        for name, text in (("klt", KLT), ("python", KLT_PY)):
            (klt / name).write_text(text)
            (klt / name).chmod(0o755)
        deck = (
            self.root / "layout" / "vendor" / "precheck" / "gf180mcu"
            / PINS["wafer_space"]["pdk"]["name"] / "libs.tech" / "klayout" / "tech"
            / "drc" / "gf180mcu.drc"
        )
        deck.parent.mkdir(parents=True)
        deck.write_text("# stub deck\n")
        pad = PINS["wafer_space"]["template"]["pad"]
        library = deck.parents[4] / "libs.ref" / pad / "gds" / f"{pad}.gds"
        library.parent.mkdir(parents=True)
        library.write_bytes(b"stub pad library\n")
        return routed

    def diecheck(self, *options, **env):
        routed = self.diecheck_stubs()
        result = self.run_job(
            "diecheck.sh",
            "stub.gds",
            "diecheck/out",
            str(routed),
            "--break",
            "ctrl.clk",
            *options,
            WS_KLT_HOME=str(self.root / "klt-home"),
            **env,
        )
        out = self.root / "diecheck" / "out"
        phases = [
            line.split(" ", 2)[2]
            for line in (out / "phases.txt").read_text().splitlines()
        ]
        return result, self.out("diecheck", "out", "diecheck.json"), out, phases

    def test_a_diecheck_verdict_that_outlives_its_budget_is_a_timeout_and_the_rest_runs(
        self,
    ):
        """Reaching the outer cap before the summary can leave the job without
        diecheck.json. A bounded compare lets the deck run and the job record
        the timeout, the skipped control and replay, and the deck's verdict."""
        result, verdict, out, phases = self.diecheck("--budget", "lvs=2", STUB_LVS_SLEEP="60")
        self.assertEqual(result.returncode, 124, result.stderr)
        self.assertFalse(verdict["pass"])
        self.assertEqual(
            verdict["lvs"], {"status": "timeout", "exit_code": 124, "budget_s": 2}
        )
        self.assertEqual(verdict["open_control"]["exit_code"], -2)
        self.assertIsNone(verdict["open_control"]["status"])
        self.assertEqual(verdict["drc"]["status"], "clean")
        self.assertEqual(verdict["check"]["exit_code"], -2)
        self.assertEqual(
            verdict["options"]["budget"],
            {"lvs": 2, "drc": 0, "density": 0, "antenna": 0, "cup": 0},
        )
        self.assertEqual((out / "drc.json.timeout-s").read_text(), "7200")
        for name in ("lvs.json", "chip_top.open.spice", "lvs-open.json", "lvs.check.json"):
            self.assertFalse((out / name).exists(), name)
        for name in (
            "drc.json", "drc-density.json", "drc-antenna.json", "drc-cup.json", "cup-census.json",
            "pins.json", "chip_top.spice", "lvs.req.json",
        ):
            self.assertTrue((out / name).is_file(), name)
        timed_out = phases.index("klt lvs: timeout after 2s")
        self.assertLess(
            phases.index(f"installed klt git commit {PINS['klt_last_verified_commit']}"),
            phases.index("klt lvs (budget 2s)"),
        )
        self.assertLess(
            timed_out, phases.index("open control not run: the compare produced no report (exit 124)")
        )
        self.assertLess(timed_out, phases.index(self.deck_phase("drc")))

    def deck_phase(self, stage):
        """The phase line that names one deck invocation."""
        deck = (
            self.root / "layout" / "vendor" / "precheck" / "gf180mcu" / PINS["wafer_space"]["pdk"]["name"]
            / "libs.tech" / "klayout" / "tech" / "drc" / "gf180mcu.drc"
        )
        return f"klt drc ({stage}): {deck} (decks={PINS['diecheck']['decks'][stage]}), in the flake's dev shell for its klayout"

    def block_check(self, **env):
        """The die check's stubs, a klayout that fills, the stub fill deck and
        a stub pin-group file: what ``--top`` needs beyond the die check."""
        routed = self.diecheck_stubs()
        klayout = self.root / "stub-bin" / "klayout"
        klayout.write_text(KLAYOUT_FILL)
        scripts = (
            self.root / "layout" / "vendor" / "precheck" / "gf180mcu" / "gf180mcuD"
            / "libs.tech" / "klayout" / "tech" / "scripts"
        )
        scripts.mkdir(parents=True)
        (scripts / "fill_all.rb").write_text("# stub fill deck\n")
        groups = self.root / "groups.json"
        groups.write_text('{"_comment": "stub", "stub_master": [["a", "b"]]}\n')
        result = self.run_job(
            "diecheck.sh", "stub.gds", "diecheck/out", str(routed),
            "--break", "ctrl.clk", "--top", "cryo_char_block", "--join", str(groups),
            WS_KLT_HOME=str(self.root / "klt-home"), **env,
        )
        return result, self.root / "diecheck" / "out", scripts

    def test_record_recovers_original_block_and_publishes_only_the_checked_bytes(self):
        result, out, _ = self.block_check()
        self.assertEqual(result.returncode, 0, result.stderr)
        shard = self.root / "s00"
        (shard / "files").mkdir(parents=True)
        (shard / "files/diecheck").symlink_to(out.parent)
        (shard / "run.json").write_text(json.dumps({"commit": "stub", "input_sha256": {"source_tarball": "tar"}}))
        with mock.patch.object(spot_record, "pins_at", return_value=PINS):
            staged = spot_record.recovered_submit_record("test", "blockcheck", shard)
        checked = self.out("diecheck", "out", "blockcheck.json")["input"]
        self.assertEqual(staged["input"]["label"], self.stub_gds.stem)
        self.assertEqual(staged["input"]["gds"], checked["unfilled"])

        entry = {"sha256": checked["gds"]["sha256"], "size": checked["gds"]["bytes"]}
        record = spot_record._FIELDS["blockcheck"]
        with mock.patch.object(spot_record, "artifact_put", return_value=entry) as put:
            fields = record(out, staged, {"ok": True}, self.root, None)
            self.assertEqual(fields["status"], "pass")
            self.assertEqual(fields["gds"]["artifact"], entry)
            no_art_args = spot.build_parser().parse_args(["blockcheck", "record", str(shard), "--no-artifact"])
            fields_no_art = record(out, staged, {"ok": True}, self.root, no_art_args)
            self.assertEqual(fields_no_art["status"], "pass")
            self.assertNotIn("artifact", fields_no_art["gds"])
            self.assertEqual(fields_no_art["gds"]["sha256"], checked["gds"]["sha256"])
            put.return_value = {**entry, "sha256": "0" * 64}
            with self.assertRaisesRegex(spot.DriverError, "artifact entry"):
                record(out, staged, {"ok": True}, self.root, None)
            put.reset_mock()
            (out / "filled.gds").write_bytes(b"x" * entry["size"])
            with self.assertRaisesRegex(spot.DriverError, "collected filled.gds"):
                record(out, staged, {"ok": True}, self.root, None)
            put.assert_not_called()

    def test_a_block_check_fills_first_runs_three_decks_and_no_census(self):
        """``--top`` turns the die check into a block check (issue #405): the
        stream is filled before the decks run, the reference takes the block's
        name, the CUP deck and census do not run, and the summary is
        blockcheck.json binding the filled and the given stream."""
        result, out, scripts = self.block_check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((out / "diecheck.json").exists())
        verdict = self.out("diecheck", "out", "blockcheck.json")
        self.assertTrue(verdict["pass"], verdict)
        self.assertEqual([s["stage"] for s in verdict["drc"]["stages"]], ["drc", "density", "antenna"])
        self.assertIsNone(verdict["drc"]["cup_census"]["pass"])
        self.assertEqual(verdict["pins"]["top"], "cryo_char_block")
        self.assertEqual(verdict["pins"]["boundary"], 1)
        given = hashlib.sha256(self.stub_gds.read_bytes()).hexdigest()
        self.assertEqual(verdict["input"]["unfilled"]["sha256"], given)
        self.assertEqual(
            verdict["input"]["gds"]["sha256"],
            hashlib.sha256((out / "filled.gds").read_bytes()).hexdigest(),
        )
        self.assertEqual(verdict["input"]["fill"]["sha256"]["unfilled"], given)
        self.assertEqual((out / "fill.sha256").read_text().split()[0], given)
        for name in ("cryo_char_block.spice", "cryo_char_block.open.spice", "lvs.json",
                     "lvs-open.json", "drc.json", "drc-density.json", "drc-antenna.json",
                     "filled.gds", "fill-readback.json"):
            self.assertTrue((out / name).is_file(), name)
        for name in ("chip_top.spice", "drc-cup.json", "cup-census.json"):
            self.assertFalse((out / name).exists(), name)
        self.assertIn(
            f"klayout -b -r {self.root}/layout/jobs/invoke-fill.rb -rd deck={scripts}/fill_all.rb "
            f"-rd input={out}/wrap.gds -rd output={out}/wrap.filled.gds",
            self.log.read_text(),
        )

    def test_a_block_check_whose_fill_writes_no_stream_is_a_failed_shard(self):
        result, out, _ = self.block_check(STUB_FILL_SILENT="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("the fill wrote no stream", result.stderr)
        self.assertFalse((out / "blockcheck.json").exists())

    def test_a_diecheck_without_a_budget_passes_with_its_control(self):
        result, verdict, out, phases = self.diecheck()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(verdict["pass"], verdict)
        self.assertEqual(
            verdict["options"]["budget"], {"lvs": 0, "drc": 0, "density": 0, "antenna": 0, "cup": 0}
        )
        self.assertEqual((out / "drc.json.timeout-s").read_text(), "7200")
        self.assertEqual(
            [verdict[k]["status"] for k in ("lvs", "open_control", "drc", "check")],
            ["match", "mismatch", "clean", "match"],
        )
        self.assertEqual(verdict["open_control"]["opened_net_entries"][0]["net"], "OPEN_CTRL_CLK")
        for name in (
            "lvs.json", "lvs-open.json", "lvs.check.json", "lvs-open.check.json",
            "drc.json", "drc-density.json", "drc-antenna.json", "drc-cup.json", "cup-census.json",
            "pins.json", "chip_top.spice", "chip_top.open.spice",
        ):
            self.assertTrue((out / name).is_file(), name)

    def test_each_pinned_deck_selection_runs_once_and_asserts_its_categories(self):
        """The precheck's three selections carry the verdict and the CUP deck
        runs as the census: one klt drc per selection, in the pin's order, each
        with its own listed categories asserted."""
        result, verdict, out, phases = self.diecheck()
        self.assertEqual(result.returncode, 0, result.stderr)
        stages = ("drc", "density", "antenna", "cup")
        self.assertEqual(
            [p for p in phases if p.startswith("klt drc (")], [self.deck_phase(s) for s in stages]
        )
        self.assertEqual(
            [(s["stage"], s["decks"], s["report"], s["status"], s["clean"], s["exit_code"]) for s in verdict["drc"]["stages"]],
            [("drc", "all,-antenna,-density,-cup", "drc.json", "clean_partial", True, 0),
             ("density", "density", "drc-density.json", "clean_partial", True, 0),
             ("antenna", "antenna", "drc-antenna.json", "clean_partial", True, 0),
             ("cup", "cup", "drc-cup.json", "violations", False, 3)],
        )
        self.assertEqual((verdict["drc"]["status"], verdict["drc"]["categories"]), ("clean", 6))
        self.assertEqual((out / "drc.categories.txt").read_text(), "A.1\nB.2\n")
        self.assertEqual((out / "drc-density.categories.txt").read_text(), "A.1\nB.2\n")
        self.assertEqual((out / "drc-antenna.categories.txt").read_text(), "A.1\nB.2\n")
        self.assertEqual((out / "drc-cup.categories.txt").read_text(), "CUP.2\nCUP.3\n")
        self.assertEqual((verdict["drc"]["status"], verdict["drc"]["violation_count"]), ("clean", 0))
        census = verdict["drc"]["cup_census"]
        self.assertTrue(census["pass"], census)
        self.assertEqual(census["pin"], PINS["diecheck"]["cup_census"])
        self.assertEqual(
            [line.split(" ", 2)[2] for line in self.log.read_text().splitlines() if line.startswith("klt drc ")],
            [f"decks={PINS['diecheck']['decks'][stage]} expect={name} top={PINS['die']['top']}"
             for stage, name in zip(stages, ("drc", "drc-density", "drc-antenna", "drc-cup"))],
        )
        self.assertLess(
            phases.index(self.deck_phase("cup")),
            phases.index("CUP census: the CUP deck's markers against the pad hierarchy and the pin"),
        )

    def test_a_census_that_cannot_run_fails_the_check_and_keeps_every_verdict(self):
        """A census that cannot read the die is a failed census, never a lost
        summary: the job still writes diecheck.json with every verdict."""
        result, verdict, out, _ = self.diecheck(STUB_CENSUS_RC="broken")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(verdict["pass"])
        self.assertEqual(
            [verdict[k]["status"] for k in ("lvs", "open_control", "drc", "check")],
            ["match", "mismatch", "clean", "match"],
        )
        census = verdict["drc"]["cup_census"]
        self.assertFalse(census["pass"])
        self.assertEqual(len(census["failures"]), 1)
        self.assertEqual(census["failures"],
                         ["the census could not run: CensusError: stub census: could not read the die"])

    def test_the_job_stops_before_lvs_without_the_pad_library(self):
        routed = self.diecheck_stubs()
        library = (
            self.root / "layout" / "vendor" / "precheck" / "gf180mcu" / PINS["wafer_space"]["pdk"]["name"]
            / "libs.ref" / PINS["wafer_space"]["template"]["pad"] / "gds"
            / f"{PINS['wafer_space']['template']['pad']}.gds"
        )
        library.unlink()
        result = self.run_job(
            "diecheck.sh", "stub.gds", "diecheck/out", str(routed),
            WS_KLT_HOME=str(self.root / "klt-home"),
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("FATAL: no pad library GDS at", result.stderr)
        self.assertIn(library.name, result.stderr)
        self.assertFalse((self.root / "diecheck/out/lvs.json").exists())

    def test_the_job_stops_before_the_bootstrap_without_the_deck_pins(self):
        """A pin file from before the census holds no diecheck block: the job
        says so before it installs anything, not after an hour of compares."""
        pins = json.loads((self.root / "layout" / "toolchain.json").read_text())
        del pins["diecheck"]
        (self.root / "layout" / "toolchain.json").write_text(json.dumps(pins, indent=2))
        routed = self.diecheck_stubs()
        result = self.run_job(
            "diecheck.sh", "stub.gds", "diecheck/out", str(routed),
            WS_KLT_HOME=str(self.root / "klt-home"),
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("diecheck", result.stderr)
        self.assertFalse((self.root / "diecheck" / "out" / "phases.txt").exists())

    def test_diecheck_passes_each_deck_budget_to_klayout(self):
        result, _, out, _ = self.diecheck(
            "--budget", "drc=4500", "--budget", "density=10", "--budget", "antenna=20", "--budget", "cup=30",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for name, seconds in (
            ("drc.json", "4500"), ("drc-density.json", "10"),
            ("drc-antenna.json", "20"), ("drc-cup.json", "30"),
        ):
            self.assertEqual((out / f"{name}.timeout-s").read_text(), seconds, name)

    def test_diecheck_refuses_a_different_installed_commit_before_lvs(self):
        routed = self.diecheck_stubs()
        result = self.run_job(
            "diecheck.sh", "stub.gds", "diecheck/out", str(routed),
            WS_KLT_HOME=str(self.root / "klt-home"),
            STUB_KLT_VERSION=json.dumps({"git_commit": "0" * 40, "dirty": False}),
        )
        self.assertNotEqual(result.returncode, 0, result.stderr)
        self.assertIn("0" * 40, result.stderr)
        self.assertIn(PINS["klt_last_verified_commit"], result.stderr)
        self.assertFalse((self.root / "diecheck/out/lvs.json").exists())

    def test_diecheck_requires_an_explicitly_clean_pinned_build_before_lvs(self):
        routed = self.diecheck_stubs()
        pin = PINS["klt_last_verified_commit"]
        out = self.root / "diecheck/out"
        for fields in ({"dirty": True}, {}, {"dirty": None}, {"dirty": 0}, {"dirty": "false"}):
            with self.subTest(fields=fields):
                result = self.run_job(
                    "diecheck.sh", "stub.gds", str(out), str(routed),
                    WS_KLT_HOME=str(self.root / "klt-home"),
                    STUB_KLT_VERSION=json.dumps({"git_commit": pin, **fields}),
                )
                self.assertNotEqual(result.returncode, 0, result.stderr)
                self.assertIn(pin, result.stderr)
                self.assertIn("dirty=false", result.stderr)
                self.assertNotIn("klt lvs", (out / "phases.txt").read_text())
                self.assertFalse((out / "lvs.json").exists())

    def assert_forced_timeout(self, report, prefix, key, phase, statuses, replays):
        result, job, out, phases = self.diecheck(
            "--budget", "lvs=9", "--budget", "drc=12",
            STUB_KILL_REPORT=report, STUB_REPORT_PREFIX=prefix,
        )
        self.assertEqual(result.returncode, 137 if key == "lvs" else 0, result.stderr)
        seconds = 12 if key == "drc" else 9
        self.assertIn(f"{phase}: timeout after {seconds}s", phases)
        self.assertFalse(job["pass"])
        self.assertTrue(job["drc"]["cup_census"]["pass"])
        staged = {"input": {**job["input"], "label": "die", "break": "ctrl.clk",
                            "budget": {"lvs": 9, "drc": 12}}}
        self.assertEqual((out / report).read_text(), prefix)
        # Collect the job's actual output through the record command.
        shard = self.root / "shard"
        (shard / "files").mkdir(parents=True)
        (shard / "files" / "diecheck").symlink_to(out.parent)
        (shard / "run.json").write_text(json.dumps({
            "exit_code": result.returncode, "outputs": {"found": ["diecheck/out"]},
        }))
        (shard / "status.json").write_text(json.dumps({"state": "done"}))
        staged.update(stage="diecheck", group="test", commit="a" * 40, pins=PINS,
                      tarball_sha256="b" * 64)
        (self.root / "test.submit.json").write_text(json.dumps(staged))
        bundles = self.root / "records"
        with (mock.patch.object(spot, "RUNS_DIR", self.root),
              mock.patch.dict(spot.STAGES["diecheck"], records=bundles)):
            rc = spot.main(["diecheck", "record", str(shard), "--group", "test"])
        self.assertEqual(rc, 1)
        record_path, = bundles.glob("*/record.json")
        fields = json.loads(record_path.read_text())
        self.assertEqual(fields["status"], "fail")
        self.assertEqual([fields[k]["status"] for k in ("lvs", "open_control", "drc")], statuses)
        verdict = fields["drc"]["stages"][0] if key == "drc" else fields[key]
        self.assertEqual((verdict["budget_s"], verdict["exit_code"]), (seconds, 137))
        self.assertEqual((fields["check"]["exit_code"], fields["check"]["open_exit_code"]), replays)
        if key == "lvs":
            self.assertEqual(fields["open_control"]["skipped"], "the compare produced no report")
        # The staged budget must corroborate the summary before a broken report is tolerated.
        staged["input"]["budget"].pop("drc" if key == "drc" else "lvs")
        with self.assertRaisesRegex(spot.DriverError, "not valid JSON"):
            spot_record._diecheck_fields(out, staged, {"ok": False}, self.root, None)
        (out / report).unlink()
        self.assertEqual(
            spot_record._diecheck_fields(out, staged, {"ok": False}, self.root, None)["status"], "error"
        )

    def test_forced_kill_of_primary_lvs_keeps_drc(self):
        self.assert_forced_timeout(
            "lvs.json", "{", "lvs", "klt lvs", ["timeout", None, "clean"], (-2, -2)
        )

    def test_forced_kill_of_open_control_keeps_primary_lvs_and_drc(self):
        self.assert_forced_timeout(
            "lvs-open.json", '{"status":',
            "open_control",
            "klt lvs: open control",
            ["match", "timeout", "clean"],
            (0, -2),
        )

    def test_forced_kill_of_drc_keeps_both_lvs_reports(self):
        self.assert_forced_timeout(
            "drc.json", "", "drc", "klt drc (drc)", ["match", "mismatch", "timeout"], (0, 0)
        )

    def test_forced_kill_after_primary_report_keeps_control_and_replays(self):
        result, job, out, _ = self.diecheck(
            "--budget", "lvs=9", STUB_KILL_REPORT="lvs.json",
            STUB_REPORT_PREFIX=json.dumps(DiecheckVerdictTests.LVS),
        )
        self.assertEqual(result.returncode, 137, result.stderr)
        staged = {"pins": PINS, "input": {**job["input"], "break": "ctrl.clk", "budget": {"lvs": 9}}}
        fields = spot_record._diecheck_fields(out, staged, {"ok": False}, self.root, None)
        self.assertEqual(fields["status"], "fail")
        self.assertEqual([fields[k]["status"] for k in ("lvs", "open_control", "drc")],
                         ["match", "mismatch", "clean"])
        self.assertEqual((fields["check"]["exit_code"], fields["check"]["open_exit_code"]), (0, 0))

    def test_forced_kill_before_opening_a_report_is_also_a_timeout(self):
        result, job, out, _ = self.diecheck("--budget", "lvs=9", STUB_KILL_REPORT="lvs.json")
        self.assertEqual(result.returncode, 137, result.stderr)
        self.assertFalse((out / "lvs.json").exists())
        staged = {"pins": PINS, "input": {**job["input"], "break": "ctrl.clk", "budget": {"lvs": 9}}}
        fields = spot_record._diecheck_fields(out, staged, {"ok": False}, self.root, None)
        self.assertEqual(fields["status"], "fail")
        self.assertEqual(fields["lvs"], {"status": "timeout", "exit_code": 137, "budget_s": 9})

    def test_a_budget_the_job_cannot_read_is_a_usage_error(self):
        self.diecheck_stubs()
        for spec in ("lvs=0", "lvs=x", "fill=10", "lvs=", "drc=-1"):
            with self.subTest(spec=spec):
                result = self.run_job(
                    "diecheck.sh", "stub.gds", "diecheck/out", "stub.def",
                    "--budget", spec, WS_KLT_HOME=str(self.root / "klt-home"),
                )
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("FATAL: --budget", result.stderr)

    def test_jobs_delegate_to_shared_helper_without_inline_python_heredocs(self):
        for name in ("nix-env.sh", "build.sh", "precheck.sh", "diecheck.sh", "reroute.sh"):
            text = (LAYOUT / "jobs" / name).read_text()
            self.assertNotIn("<<'PY'", text, name)
            self.assertNotIn("<<PY", text, name)
        helper = self.root / "layout" / "jobs" / "summary.py"
        self.assertTrue(helper.is_file())
        result = subprocess.run(
            ["python3", str(helper), "pin", "wafer_space.template.target"],
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "librelane-condensed")


if __name__ == "__main__":
    unittest.main()
