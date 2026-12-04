"""Run the Evidence workflow's PR change classifier against real Git histories."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/evidence.yml"


class EvidenceGateTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.runner_temp = Path(scratch.name)
        self.repo = self.runner_temp / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Evidence fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.base = self.commit("rtl/device.v")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def commit(self, *paths):
        for name in paths:
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name + "\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "Fixture change")
        return self.git("rev-parse", "HEAD")

    def is_housekeeping(self, base, head):
        steps = yaml.safe_load(WORKFLOW.read_text())["jobs"]["check"]["steps"]
        gate = next((step for step in steps if step.get("id") == "changes"), None)
        if gate is None:
            return False  # Before the classifier, every PR ran full Evidence.
        output = self.runner_temp / "output"
        output.write_text("")
        result = subprocess.run(
            ["bash", "-e", "-c", gate["run"]],
            cwd=self.repo,
            env={
                **os.environ,
                "BASE_SHA": base,
                "HEAD_SHA": head,
                "RUNNER_TEMP": str(self.runner_temp),
                "GITHUB_OUTPUT": str(output),
            },
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return "housekeeping=true" in output.read_text().splitlines()

    def test_housekeeping_paths_on_a_pr_with_a_diverged_base(self):
        # A base-only code change must not count against the PR.
        base_tip = self.commit("rtl/base-only.v")
        self.git("checkout", "-q", "-b", "fixture-pr", self.base)
        head = self.commit(
            "WORK_LOG.md", "WORK_PLAN.md", "work_log/nested/log.md",
            ".loom/entry", ".claude/entry", ".agents/two\nlines",
        )
        self.assertTrue(self.is_housekeeping(base_tip, head))

    def test_other_paths_require_full_evidence(self):
        for paths in (
            ("WORK_LOG.md.bak",), ("README.md",), ("WORK_LOG.md\nREADME.md",),
            ("WORK_LOG.md", "rtl/mixed.v"),
        ):
            with self.subTest(paths=paths):
                base = self.git("rev-parse", "HEAD")
                self.assertFalse(self.is_housekeeping(base, self.commit(*paths)))

    def test_rename_from_code_into_housekeeping_requires_full_evidence(self):
        (self.repo / ".loom").mkdir()
        self.git("mv", "rtl/device.v", ".loom/device.v")
        self.assertFalse(self.is_housekeeping(self.base, self.commit()))

    def test_empty_missing_or_unreadable_comparison_requires_full_evidence(self):
        head = self.commit("WORK_LOG.md")
        for base, tip in (
            (head, head), ("", head), (self.base, ""),
            ("f" * 40, head), (self.base, "f" * 40),
        ):
            with self.subTest(base=base, tip=tip):
                self.assertFalse(self.is_housekeeping(base, tip))
