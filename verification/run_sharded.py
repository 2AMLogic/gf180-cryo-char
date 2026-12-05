"""Run every `test_*.py` module in its own `unittest discover` process, `--jobs` at a time.

`unittest` has no `-j`, so the serial `discover -s verification -p 'test_*.py'` pays
for all modules one after another. This runner gives each module a process running
unittest discovery with the same start directory and one filename pattern,
keeps `--jobs` of them alive at once, and exits non-zero if any module fails,
errors on import, or reports no test count. The module list is the directory's
`test_*.py` files, and the run is checked against it: a module that did not run,
or ran twice, fails the run. `--jobs` defaults to the available CPUs; pass a smaller
number on a shared host (`--jobs 2`). The slowest-tests list uses durations from each
outer unittest result, independent of anything the tests print.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PATTERN = "test_*.py"
LIVE = []


def available_cpus():
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0))
    return os.cpu_count() or 1


def modules(directory):
    """The sorted `test_*.py` files directly in `directory`: the shard plan."""
    return sorted(p.name for p in Path(directory).glob(PATTERN) if p.is_file())


def discover_args(directory, module, durations):
    argv = ["discover", "-s", str(directory), "-p", module]
    return [*argv, f"--durations={durations}"] if durations else argv


def run_worker(report, argv):
    """Let unittest own discovery, console diagnostics, and the process exit code."""

    class ReportingRunner(unittest.TextTestRunner):
        def run(self, suite):
            result = super().run(suite)
            notes = []
            if result.skipped:
                notes.append(f"skipped={len(result.skipped)}")
            if result.expectedFailures:
                notes.append(f"expected failures={len(result.expectedFailures)}")
            timings = (
                sorted(
                    ((elapsed, name) for name, elapsed in result.collectedDurations),
                    reverse=True,
                )[: self.durations]
                if self.durations
                else []
            )
            report.write_text(
                json.dumps(
                    {"count": result.testsRun, "notes": notes, "slowest": timings}
                ),
                encoding="utf-8",
            )
            return result

    # Launch discovery with the same import path and arguments as python -m unittest.
    if not sys.flags.safe_path:
        sys.path[0] = os.getcwd()
    sys.argv = ["unittest", *argv]
    unittest.main(module=None, testRunner=ReportingRunner)


def run_shard(directory, module, durations):
    started = time.monotonic()
    result = {"module": module, "exit": None, "count": None, "notes": [], "slowest": []}
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "result.json"
        argv = [
            sys.executable,
            __file__,
            "--worker",
            str(report),
            *discover_args(directory, module, durations),
        ]
        try:
            child = subprocess.Popen(
                argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
            )
            LIVE.append(child)
            try:
                result["output"] = child.communicate()[0]
            finally:
                LIVE.remove(child)
            result["exit"] = child.returncode
            result.update(json.loads(report.read_text(encoding="utf-8")))
        except (OSError, ValueError) as error:
            result["output"] = result.get("output", "") + f"\n{error}\n"
    result["seconds"] = time.monotonic() - started
    return result


def stop():
    """Terminate every shard still running (Ctrl-C must not leave orphans)."""
    for child in LIVE.copy():
        child.terminate()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--start-dir",
        default=str(Path(__file__).resolve().parent),
        help="directory holding the test_*.py modules (default: this file's)",
    )
    parser.add_argument(
        "--jobs",
        type=int,
        default=None,
        help="maximum concurrent module processes (default: available CPUs)",
    )
    parser.add_argument(
        "--durations",
        type=int,
        default=20,
        help="print the N slowest tests across all shards (0 hides the table)",
    )
    parser.add_argument(
        "--step-summary",
        action="store_true",
        help="also write timings to the GitHub Actions job summary when available",
    )
    args = parser.parse_args(argv)
    if args.jobs is not None and args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.durations < 0:
        parser.error("--durations cannot be negative")
    directory = Path(args.start_dir)
    plan = modules(directory)
    if not plan:
        print(f"no {PATTERN} modules in {directory}", file=sys.stderr)
        return 1
    jobs = min(args.jobs or available_cpus(), len(plan))
    print(f"{directory}: {len(plan)} modules, {jobs} jobs", flush=True)
    started = time.monotonic()
    results = []
    pool = ThreadPoolExecutor(max_workers=jobs)
    try:
        for result in pool.map(lambda m: run_shard(directory, m, args.durations), plan):
            status = (
                "ok" if result["exit"] == 0 and result["count"] is not None else "FAIL"
            )
            count = (
                f"{result['count']} tests"
                if result["count"] is not None
                else "no test count"
            )
            notes = ", ".join(result["notes"])
            print(
                f"  {status:<4} {result['module']:<32} {count:>12}  {result['seconds']:7.2f}s"
                + (f" ({notes})" if notes else ""),
                flush=True,
            )
            results.append(result)
    except BaseException:
        stop()
        raise
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    wall = time.monotonic() - started

    ran = sorted(r["module"] for r in results)
    complete = ran == plan
    failed = [r for r in results if r["exit"] != 0 or r["count"] is None]
    tests = sum(r["count"] or 0 for r in results)
    slowest_module = max(results, key=lambda r: r["seconds"])
    timings = [
        (
            f"Ran {tests} tests across {len(results)} modules in {wall:.3f}s "
            f"({jobs} jobs; slowest module {slowest_module['module']} {slowest_module['seconds']:.1f}s)"
        )
    ]
    if not complete:
        print(f"shard plan violated: ran {ran}, planned {plan}", file=sys.stderr)
    if args.durations:
        rows = sorted((row for r in results for row in r["slowest"]), reverse=True)[
            : args.durations
        ]
        if rows:
            timings.append("Slowest test durations")
            timings.extend(f"{seconds:.3f}s    {name}" for seconds, name in rows)
    print("\n".join(timings))
    if args.step_summary and (summary_path := os.getenv("GITHUB_STEP_SUMMARY")):
        with Path(summary_path).open("a", encoding="utf-8") as summary:
            summary.write("\n" + "\n".join(f"    {line}" for line in timings) + "\n")
    for result in failed:
        print(
            f"\n{'=' * 70}\n{result['module']} (exit {result['exit']})\n{'=' * 70}\n{result['output']}"
        )
    if not complete or failed:
        print(
            f"FAILED ({len(failed)} of {len(plan)} modules)"
            + ("" if complete else "; plan violated")
        )
        return 1
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        run_worker(Path(sys.argv[2]), sys.argv[3:])
    else:
        sys.exit(main())
