"""Run every `test_*.py` module in its own `unittest discover` process, `--jobs` at a time.

`unittest` has no `-j`, so the serial `discover -s verification -p 'test_*.py'` pays
for all modules one after another. This runner gives each module a process running
the identical discover invocation (same start directory, same import semantics),
keeps `--jobs` of them alive at once, and exits non-zero if any module fails,
errors on import, or reports no test count. The module list is the directory's
`test_*.py` files, and the run is checked against it: a module that did not run,
or ran twice, fails the run. `--jobs` defaults to the available CPUs; pass a smaller
number on a shared host (`--jobs 2`). Each shard also prints unittest's own
`--durations` table, merged here into one slowest-tests list.
"""

import argparse
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PATTERN = "test_*.py"
RAN = re.compile(r"^Ran (\d+) tests? in ", re.MULTILINE)
DURATION = re.compile(r"^(\d+\.\d+)s\s+(\S+ \(\S+\))\s*$", re.MULTILINE)
LIVE = []


def available_cpus():
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0))
    return os.cpu_count() or 1


def modules(directory):
    """The sorted `test_*.py` files directly in `directory`: the shard plan."""
    return sorted(p.name for p in Path(directory).glob(PATTERN) if p.is_file())


def shard_argv(directory, module, durations=None):
    argv = [
        sys.executable,
        "-m",
        "unittest",
        "discover",
        "-s",
        str(directory),
        "-p",
        module,
    ]
    return argv if not durations else [*argv, f"--durations={durations}"]


def ran_count(output):
    """The `Ran N tests` count a shard reported, or None when it reported none."""
    found = RAN.search(output)
    return None if found is None else int(found[1])


def slowest(output):
    """The `(seconds, test id)` rows of a shard's `--durations` table."""
    return [(float(s), name) for s, name in DURATION.findall(output)]


def run_shard(directory, module, durations):
    started = time.monotonic()
    try:
        child = subprocess.Popen(
            shard_argv(directory, module, durations),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
    except OSError as error:
        return {
            "module": module,
            "exit": None,
            "count": None,
            "seconds": 0.0,
            "output": f"{error}\n",
            "slowest": [],
        }
    LIVE.append(child)
    try:
        output = child.communicate()[0]
    finally:
        LIVE.remove(child)
    return {
        "module": module,
        "exit": child.returncode,
        "count": ran_count(output),
        "seconds": time.monotonic() - started,
        "output": output,
        "slowest": slowest(output),
    }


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
            notes = re.search(r"^OK (\(.+\))$", result["output"], re.MULTILINE)
            print(
                f"  {status:<4} {result['module']:<32} {count:>12}  {result['seconds']:7.2f}s"
                + (f" {notes[1]}" if notes else ""),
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
    sys.exit(main())
