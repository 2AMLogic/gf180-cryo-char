"""Unit tests for the shared ngspice replay helper."""

import math
import os
import subprocess
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest import mock

from sim import ngspice_replay

SIMULATOR = Path("/test-bin/ngspice")


class RequireNgspiceTests(unittest.TestCase):
    def test_accepts_allowed_major_versions(self):
        for banner, allowed in (
            ("** ngspice-46 : Circuit level simulation program\n", (46,)),
            ("** ngspice-46 : Circuit level simulation program\n", (46, 47)),
            ("** ngspice-47 : Circuit level simulation program\n", (46, 47)),
            ("** ngspice-47 : Circuit level simulation program\n", (47,)),
            ("ngspice-45.2\n", (45,)),
        ):
            with (
                self.subTest(banner=banner.strip(), allowed=allowed),
                mock.patch(
                    "sim.ngspice_replay.subprocess.check_output", return_value=banner
                ) as patched,
            ):
                actual = ngspice_replay.require_ngspice(SIMULATOR, allowed)
                self.assertEqual(actual, SIMULATOR)
                patched.assert_called_once_with([SIMULATOR, "--version"], text=True)

    def test_rejects_disallowed_or_unparseable_versions(self):
        for banner, allowed in (
            ("** ngspice-47 : Circuit level simulation program\n", (46,)),
            ("** ngspice-46 : Circuit level simulation program\n", (47,)),
            ("** ngspice-42 : Circuit level simulation program\n", (46, 47)),
            ("** ngspice-460 : Circuit level simulation program\n", (46,)),
            ("unknown simulator banner\n", (46, 47)),
            ("** ngspice-46 : Circuit level simulation program\n", ()),
        ):
            with (
                self.subTest(banner=banner.strip(), allowed=allowed),
                mock.patch(
                    "sim.ngspice_replay.subprocess.check_output", return_value=banner
                ),
                self.assertRaises(ValueError),
            ):
                ngspice_replay.require_ngspice(SIMULATOR, allowed)


class RunBatchTests(unittest.TestCase):
    def test_launches_relative_simulator_from_scratch_directory(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            simulator = Path("bin/ngspice46")
            simulator.parent.mkdir()
            simulator.write_text(
                '#!/bin/sh\nif [ "$1" = --version ]; then echo ngspice-46; '
                'else cat "$3"; fi\n'
            )
            simulator.chmod(0o755)
            for directory, executable in (
                (".", "./bin/ngspice46"),
                ("bin", "./ngspice46"),
            ):
                with self.subTest(executable=executable), chdir(directory):
                    verified = ngspice_replay.require_ngspice(executable, (46,))
                    self.assertEqual(verified, Path(executable).absolute())
                    self.assertEqual(
                        ngspice_replay.run_batch(verified, "* pad\n"), "* pad\n"
                    )

    def test_uses_verified_executable_with_relative_path_entry_and_fallback(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            for directory, major in (("bin", 46), ("fallback", 47)):
                executable = Path(directory) / "test-ngspice"
                executable.parent.mkdir()
                executable.write_text(
                    f'#!/bin/sh\nif [ "$1" = --version ]; then echo ngspice-{major}; '
                    f"else echo batch-{major}; fi\n"
                )
                executable.chmod(0o755)

            with mock.patch.dict(os.environ, PATH=f"./bin:{Path.cwd() / 'fallback'}"):
                verified = ngspice_replay.require_ngspice("test-ngspice", (46,))
                self.assertEqual(verified, Path.cwd() / "bin" / "test-ngspice")
                self.assertEqual(
                    ngspice_replay.run_batch(verified, "* deck\n"), "batch-46\n"
                )

    def test_passes_no_init_batch_flags_writes_files_and_symlinks_pdk(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdk = Path(tmp) / "gf180mcuD"
            pdk.mkdir()
            seen = {}

            def fake_run(cmd, *, cwd, capture_output, text, check):
                work = Path(cwd)
                seen["cmd"] = cmd
                seen["capture_output"] = capture_output
                seen["text"] = text
                seen["check"] = check
                seen["deck"] = (work / "job.cir").read_text()
                seen["extra"] = (work / "dut.cir").read_text()
                seen["pdk_target"] = (work / "pdk").resolve()
                return subprocess.CompletedProcess(
                    cmd, 0, stdout="ir = 1.5e-12\n", stderr=""
                )

            with mock.patch("sim.ngspice_replay.subprocess.run", side_effect=fake_run):
                out = ngspice_replay.run_batch(
                    SIMULATOR,
                    "* control\n.end\n",
                    filename="job.cir",
                    extra_files={"dut.cir": "* dut\n.end\n"},
                    pdk=pdk,
                )

            self.assertEqual(out, "ir = 1.5e-12\n")
            self.assertEqual(seen["cmd"], [SIMULATOR, "-n", "-b", "job.cir"])
            self.assertTrue(seen["capture_output"])
            self.assertTrue(seen["text"])
            self.assertFalse(seen["check"])
            self.assertEqual(seen["deck"], "* control\n.end\n")
            self.assertEqual(seen["extra"], "* dut\n.end\n")
            self.assertEqual(seen["pdk_target"], pdk.resolve())

    def test_reuses_explicit_cwd_and_existing_pdk_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdk = root / "gf180mcuD"
            pdk.mkdir()
            work = root / "work"
            work.mkdir()

            def fake_run(cmd, *, cwd, capture_output, text, check):
                self.assertEqual(Path(cwd), work)
                return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")

            with mock.patch("sim.ngspice_replay.subprocess.run", side_effect=fake_run):
                ngspice_replay.run_batch(SIMULATOR, "* first\n", pdk=pdk, cwd=work)
                ngspice_replay.run_batch(SIMULATOR, "* second\n", pdk=pdk, cwd=work)

            self.assertEqual((work / "probe.cir").read_text(), "* second\n")
            self.assertEqual((work / "pdk").resolve(), pdk.resolve())

    def test_relative_pdk_is_resolved_from_launch_directory(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            pdk = Path("models")
            pdk.mkdir()
            work = Path("scratch")
            work.mkdir()
            with mock.patch("sim.ngspice_replay.subprocess.run") as run:
                run.return_value = subprocess.CompletedProcess(
                    [], 0, stdout="", stderr=""
                )
                ngspice_replay.run_batch(SIMULATOR, "* deck\n", pdk=pdk, cwd=work)
            self.assertTrue((work / "pdk").samefile(pdk))

    def test_conflicting_pdk_stops_batch_before_replacing_deck(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            first, second = work / "first", work / "second"
            first.mkdir()
            second.mkdir()
            with mock.patch("sim.ngspice_replay.subprocess.run") as run:
                run.return_value = subprocess.CompletedProcess(
                    [], 0, stdout="", stderr=""
                )
                ngspice_replay.run_batch(SIMULATOR, "* first\n", pdk=first, cwd=work)
                with self.assertRaisesRegex(ValueError, "pdk"):
                    ngspice_replay.run_batch(
                        SIMULATOR, "* second\n", pdk=second, cwd=work
                    )
                run.assert_called_once()
            self.assertTrue((work / "pdk").samefile(first))
            self.assertEqual((work / "probe.cir").read_text(), "* first\n")

    def test_omits_pdk_symlink_when_not_requested(self):
        def fake_run(cmd, *, cwd, capture_output, text, check):
            self.assertFalse((Path(cwd) / "pdk").exists())
            return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")

        with mock.patch("sim.ngspice_replay.subprocess.run", side_effect=fake_run):
            self.assertEqual(ngspice_replay.run_batch(SIMULATOR, "* deck\n"), "ok\n")

    def test_raises_on_nonzero_exit_or_error_or_fatal_lines(self):
        cases = [
            (1, "ir = 1.0\n", ""),
            (0, "Error: unknown parameter (e9)\n", ""),
            (0, "   FATAL: matrix singular\n", ""),
            (0, "ir = 1.0", "error: syntax problem\n"),
            (0, "ok\n", "  Fatal error in circuit\n"),
        ]
        for returncode, stdout, stderr in cases:
            result = subprocess.CompletedProcess(
                [SIMULATOR, "-n", "-b", "probe.cir"],
                returncode,
                stdout=stdout,
                stderr=stderr,
            )
            with (
                self.subTest(returncode=returncode, stdout=stdout, stderr=stderr),
                mock.patch("sim.ngspice_replay.subprocess.run", return_value=result),
                self.assertRaises(RuntimeError),
            ):
                ngspice_replay.run_batch(SIMULATOR, "* deck\n")

    def test_allows_midline_error_words_on_zero_exit(self):
        result = subprocess.CompletedProcess(
            [SIMULATOR, "-n", "-b", "probe.cir"],
            0,
            stdout="Note: no fatal issues\nmax error = 0\nir = 2.0e-12\n",
            stderr="Warning: IKR disabled\n",
        )
        with mock.patch("sim.ngspice_replay.subprocess.run", return_value=result):
            out = ngspice_replay.run_batch(SIMULATOR, "* deck\n")
        self.assertIn("ir = 2.0e-12", out)


class ParseReadingsTests(unittest.TestCase):
    def test_parses_single_float_and_raw_spelling(self):
        out = (
            "xir = 9.9\n"
            "@d.xpad.d2[id] = 6.14072530248135e-78\n"
            "i(vsense) = 0.000000000000e+00  \n"
        )
        self.assertTrue(
            math.isclose(
                ngspice_replay.parse_readings(out, "@d.xpad.d2[id]"),
                6.14072530248135e-78,
                rel_tol=0,
                abs_tol=0,
            )
        )
        self.assertEqual(
            ngspice_replay.parse_readings(out, "i(vsense)", raw=True),
            "0.000000000000e+00",
        )

    def test_parses_multiple_readings_float_and_raw(self):
        out = "i(vsense) = 1.000000000000e-15\ni(vsense) = -2.500000000000e-15\n"
        self.assertEqual(
            ngspice_replay.parse_readings(out, "i(vsense)", count=2),
            [1e-15, -2.5e-15],
        )
        self.assertEqual(
            ngspice_replay.parse_readings(out, "i(vsense)", count=2, raw=True),
            ["1.000000000000e-15", "-2.500000000000e-15"],
        )

    def test_rejects_missing_duplicate_nonfinite_and_invalid_count(self):
        for output, name, kwargs in (
            ("other = 1.0\n", "ir", {}),
            ("ir = 1.0\nir = 2.0\n", "ir", {}),
            ("ir = 1.0\n", "ir", {"count": 2}),
            ("ir = 1e500\n", "ir", {}),
            ("ir = -1e500\n", "ir", {"raw": True}),
            ("ir = nan\n", "ir", {}),
            ("ir = NaN\n", "ir", {"raw": True}),
            ("ir = inf\n", "ir", {}),
            ("ir = -inf\n", "ir", {"raw": True}),
            ("ir = --\n", "ir", {}),
            ("ir = 1.0\n", "ir", {"count": 0}),
        ):
            with (
                self.subTest(output=output.strip(), name=name, kwargs=kwargs),
                self.assertRaises(ValueError),
            ):
                ngspice_replay.parse_readings(output, name, **kwargs)


class WriteOrCompareCsvTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.fieldnames = ["process", "temp_c", "val_a", "val_b"]
        self.rows = [
            {
                "process": "typical",
                "temp_c": 25,
                "val_a": "0.000000000000e+00",
                "val_b": 1.25e-12,
            },
            {
                "process": "ff",
                "temp_c": 125,
                "val_a": "-3.500000000000e-14",
                "val_b": 4.5e-12,
            },
        ]
        self.ref = self.root / "ref.csv"
        ngspice_replay.write_or_compare_csv(
            self.rows,
            fieldnames=self.fieldnames,
            reference_path=self.ref,
            output_path=self.ref,
            exact_keys=("process", "temp_c"),
            rel_tol=1e-5,
            abs_tol=1e-19,
        )

    def test_write_mode_uses_lf_and_preserves_raw_spelling(self):
        raw = self.ref.read_bytes()
        self.assertNotIn(b"\r\n", raw)
        self.assertEqual(
            raw.decode(),
            "process,temp_c,val_a,val_b\n"
            "typical,25,0.000000000000e+00,1.25e-12\n"
            "ff,125,-3.500000000000e-14,4.5e-12\n",
        )

    def test_compare_mode_passes_within_tolerances(self):
        close_rows = [
            {
                "process": "typical",
                "temp_c": 25,
                "val_a": 5e-20,
                "val_b": 1.250005e-12,
            },
            {
                "process": "ff",
                "temp_c": 125,
                "val_a": "-3.50001e-14",
                "val_b": 4.50001e-12,
            },
        ]
        count = ngspice_replay.write_or_compare_csv(
            close_rows,
            fieldnames=self.fieldnames,
            reference_path=self.ref,
            output_path=None,
            exact_keys=("process", "temp_c"),
            rel_tol=1e-5,
            abs_tol=1e-19,
        )
        self.assertEqual(count, 2)

    def test_compare_mode_rejects_grid_exact_numeric_header_and_nonfinite_drift(self):
        bad_cases = [
            ("short grid", self.rows[:1], self.fieldnames),
            (
                "exact column",
                [{**self.rows[0], "temp_c": 26}, self.rows[1]],
                self.fieldnames,
            ),
            (
                "numeric drift",
                [{**self.rows[0], "val_b": 1.26e-12}, self.rows[1]],
                self.fieldnames,
            ),
            (
                "non-finite",
                [{**self.rows[0], "val_b": float("nan")}, self.rows[1]],
                self.fieldnames,
            ),
            ("header mismatch", self.rows, ["process", "temp_c", "val_b", "val_a"]),
        ]
        for label, candidate, fieldnames in bad_cases:
            with self.subTest(label=label), self.assertRaises(ValueError):
                ngspice_replay.write_or_compare_csv(
                    candidate,
                    fieldnames=fieldnames,
                    reference_path=self.ref,
                    output_path=None,
                    exact_keys=("process", "temp_c"),
                    rel_tol=1e-5,
                    abs_tol=1e-19,
                )


class SwitchReferenceTests(unittest.TestCase):
    def test_loads_and_replicates_switch_reference_cards(self):
        source = Path(__file__).resolve().parents[1] / "spec/switch-reference.spice"
        header, base, devices = ngspice_replay.load_switch_reference(source)
        self.assertNotIn(".control", header)
        self.assertEqual(len(devices), 2)
        self.assertTrue(devices[0].startswith("Xn "))
        self.assertTrue(devices[1].startswith("Xp "))
        self.assertNotIn("Xn ", base)
        self.assertNotIn("Xp ", base)

        deck = ngspice_replay.build_switch_deck(
            base,
            devices,
            corner="ff",
            temp=125,
            far=0,
            vsense="DC 3.3 AC 0.01",
            mismatch=1,
            branches=2,
        )
        self.assertIn(".ngspice ff", deck)
        self.assertIn(".temp 125", deck)
        self.assertIn("Vfar far 0 0", deck)
        self.assertIn("Vsense measured 0 DC 3.3 AC 0.01", deck)
        self.assertIn("sw_stat_global=0 sw_stat_mismatch=1", deck)
        self.assertIn("Xn0 ", deck)
        self.assertIn("Xp0 ", deck)
        self.assertIn("Xn1 ", deck)
        self.assertIn("Xp1 ", deck)
        self.assertNotIn("Xn2 ", deck)

        empty_deck = ngspice_replay.build_switch_deck(
            base, devices, corner="ss", temp=-40, far=3.3, branches=0
        )
        self.assertNotIn("Xn0 ", empty_deck)
        self.assertNotIn("Xp0 ", empty_deck)

    def test_rejects_unexpected_device_card_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.spice"
            bad.write_text("title\nXn far 0 measured 0 nfet_03v3\n.control\nop\n")
            with self.assertRaises(ValueError):
                ngspice_replay.load_switch_reference(bad)
