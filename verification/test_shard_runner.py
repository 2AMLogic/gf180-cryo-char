"""`run_sharded.py` must run every test module exactly once and fail when any module does.

The fake modules mark a shared directory when they run, so a module that was
skipped, run twice, or dropped after an import error shows up as a missing or
doubled mark rather than a green run.
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from verification import run_sharded

HERE = Path(__file__).resolve().parent
RUNNER = HERE / "run_sharded.py"

FAKE = """\
import os
import time
import unittest
from pathlib import Path

MARK = Path(os.environ["MARK_DIR"]) / {name!r}
{extra}

class Mark(unittest.TestCase):
    def test_mark(self):
        MARK.with_suffix(".ran").touch(exist_ok=False)
        MARK.with_suffix(".pid").write_text(str(os.getpid()))
{body}
"""
FAILING = "\n    def test_fail(self):\n        self.fail('deliberate failure')\n"
WAITS_FOR = "\nOTHER = MARK.with_name({other!r}).with_suffix('.ran')\n"
WAIT = """
    def test_waits_for_the_other_module(self):
        deadline = time.monotonic() + 3
        while not OTHER.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(OTHER.exists(), "modules did not run concurrently")
"""


def fake_module(directory, name, extra="", body=""):
    (Path(directory) / name).write_text(FAKE.format(name=name, extra=extra, body=body))


def run(directory, marks, *options):
    done = subprocess.run(
        [
            sys.executable,
            str(RUNNER),
            "--start-dir",
            str(directory),
            "--durations",
            "0",
            *options,
        ],
        env=dict(os.environ, MARK_DIR=str(marks)),
        check=False,
        capture_output=True,
        text=True,
        timeout=300,
    )
    return done.returncode, done.stdout + done.stderr


class PlanTests(unittest.TestCase):
    def test_default_worker_count_respects_cpu_affinity(self):
        with patch.object(os, "sched_getaffinity", return_value={2, 3}, create=True):
            self.assertEqual(run_sharded.available_cpus(), 2)

    def test_plan_is_the_sorted_test_files_and_nothing_else(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in (
                "test_b.py",
                "test_a.py",
                "test_c.py.bak",
                "helper.py",
                "Test_d.py",
            ):
                (Path(tmp) / name).write_text("")
            (Path(tmp) / "test_dir.py").mkdir()
            (Path(tmp) / "test_dir.py" / "test_inner.py").write_text("")
            self.assertEqual(run_sharded.modules(tmp), ["test_a.py", "test_b.py"])

    def test_plan_equals_what_the_serial_discover_command_imports_from_verification(
        self,
    ):
        code = (
            "import sys, unittest\n"
            f"sys.path.insert(0, {str(HERE)!r})\n"
            f"suite = unittest.TestLoader().discover({str(HERE)!r}, top_level_dir={str(HERE)!r}, "
            f"pattern={run_sharded.PATTERN!r})\n"
            "names = set()\n"
            "def walk(suite):\n"
            "    for item in suite:\n"
            "        if isinstance(item, unittest.TestSuite):\n"
            "            walk(item)\n"
            "        else:\n"
            "            names.add(type(item).__module__)\n"
            "walk(suite)\n"
            "print('\\n'.join(sorted(names)))\n"
        )
        done = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=300,
            check=True,
        )
        loaded = set(done.stdout.split())
        self.assertIn("test_shard_runner", loaded)
        self.assertEqual(loaded, {name[:-3] for name in run_sharded.modules(HERE)})


class ShardRunTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.marks = Path(tmp.name) / "marks"
        self.marks.mkdir()
        self.directory = Path(tmp.name) / "suite"
        self.directory.mkdir()

    def marked(self):
        return sorted(path.name for path in self.marks.glob("*.ran"))

    def test_nested_unittest_output_is_only_diagnostic(self):
        (self.directory / "helper.py").write_text(
            "import time, unittest\n"
            "class Helper(unittest.TestCase):\n"
            "    def test_one(self): time.sleep(0.01)\n"
            "    @unittest.skip('inner skip')\n"
            "    def test_two(self): pass\n"
        )
        (self.directory / "test_outer.py").write_text(
            "import subprocess, sys, unittest\n"
            "from pathlib import Path\n"
            "class Outer(unittest.TestCase):\n"
            "    def test_outer(self):\n"
            "        subprocess.run([sys.executable, '-m', 'unittest', '--durations=20', 'helper'],\n"
            "                       cwd=Path(__file__).parent, check=True)\n"
            "        self.assertFalse(Path(__file__).with_suffix('.fail').exists())\n"
        )
        code, out = run(self.directory, self.marks, "--durations", "20")
        self.assertEqual(code, 0, out)
        self.assertIn("Ran 1 tests across 1 modules", out)
        self.assertNotIn("skipped=", out)
        self.assertIn("test_outer.Outer.test_outer", out)
        self.assertNotIn("helper.Helper.test_one", out)

        (self.directory / "test_outer.fail").touch()
        code, out = run(self.directory, self.marks, "--durations", "20")
        self.assertEqual(code, 1, out)
        summary, diagnostics = out.split("test_outer.py (exit 1)")
        self.assertIn("Ran 1 tests across 1 modules", summary)
        self.assertNotIn("helper.Helper.test_one", summary)
        self.assertIn("helper.Helper.test_one", diagnostics)
        self.assertIn("OK (skipped=1)", diagnostics)

    def test_every_module_runs_once_in_its_own_process(self):
        names = [f"test_{letter}.py" for letter in "abcde"]
        for name in names:
            fake_module(self.directory, name)
        summary = self.marks / "summary.md"
        with patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(summary)):
            code, out = run(self.directory, self.marks, "--jobs", "2", "--step-summary")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.marked(), [name[:-3] + ".ran" for name in names])
        pids = [path.read_text() for path in self.marks.glob("*.pid")]
        self.assertEqual(len(set(pids)), len(names))
        self.assertIn("Ran 5 tests across 5 modules", out)
        self.assertIn("Ran 5 tests across 5 modules", summary.read_text())
        self.assertNotIn("FAIL", out)

    def test_a_failing_module_fails_the_run_and_the_other_modules_still_run(self):
        for letter in "abc":
            fake_module(self.directory, f"test_{letter}.py")
        fake_module(self.directory, "test_d.py", body=FAILING)
        code, out = run(self.directory, self.marks, "--jobs", "2")
        self.assertEqual(code, 1, out)
        self.assertIn("deliberate failure", out)
        self.assertIn("FAIL test_d.py", out)
        self.assertIn("Ran 5 tests across 4 modules", out)
        self.assertEqual(
            self.marked(), ["test_a.ran", "test_b.ran", "test_c.ran", "test_d.ran"]
        )

    def test_a_module_that_fails_to_import_is_reported_not_dropped(self):
        for letter in "ab":
            fake_module(self.directory, f"test_{letter}.py")
        (self.directory / "test_c.py").write_text(
            "import no_such_module_shard_runner\n"
        )
        code, out = run(self.directory, self.marks, "--jobs", "2")
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL test_c.py", out)
        self.assertIn("no_such_module_shard_runner", out)
        self.assertIn("Ran 3 tests across 3 modules", out)
        self.assertEqual(self.marked(), ["test_a.ran", "test_b.ran"])

    def test_jobs_bound_how_many_modules_run_at_once(self):
        for letter in "ab":
            other = f"test_{'b' if letter == 'a' else 'a'}.py"
            fake_module(
                self.directory,
                f"test_{letter}.py",
                extra=WAITS_FOR.format(other=other),
                body=WAIT,
            )
        code, out = run(self.directory, self.marks, "--jobs", "2")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.marked(), ["test_a.ran", "test_b.ran"])
        serial = Path(self.directory.parent) / "serial"
        serial.mkdir()
        code, out = run(self.directory, serial, "--jobs", "1")
        self.assertEqual(code, 1, out)
        self.assertIn("modules did not run concurrently", out)

    def test_a_missing_outer_result_fails_even_with_a_printed_summary(self):
        (self.directory / "test_exit.py").write_text(
            "import os\nprint('Ran 13 tests in 0.5s\\n\\nOK', flush=True)\nos._exit(0)\n"
        )
        code, out = run(self.directory, self.marks)
        self.assertEqual(code, 1, out)
        self.assertIn("no test count", out)
        self.assertIn("Ran 13 tests in 0.5s", out)

    def test_outer_skips_are_reported_and_durations_are_limited(self):
        fake_module(
            self.directory,
            "test_probe.py",
            body="    @unittest.skip('outer skip')\n    def test_skip(self): pass\n"
            "    def test_slow(self): time.sleep(0.02)\n",
        )
        code, out = run(self.directory, self.marks, "--durations", "1")
        self.assertEqual(code, 0, out)
        self.assertIn("Ran 3 tests across 1 modules", out)
        self.assertIn("(skipped=1)", out)
        rows = out.split("Slowest test durations\n")[1].splitlines()
        self.assertEqual(len(rows), 1)
        self.assertIn("test_probe.Mark.test_slow", rows[0])

    def test_a_shard_is_the_serial_discover_command_narrowed_to_one_module(self):
        args = ["discover", "-s", "verification", "-p", "test_a.py"]
        self.assertEqual(
            run_sharded.discover_args("verification", "test_a.py", 0), args
        )
        self.assertEqual(
            run_sharded.discover_args("verification", "test_a.py", 20),
            [*args, "--durations=20"],
        )


if __name__ == "__main__":
    unittest.main()
