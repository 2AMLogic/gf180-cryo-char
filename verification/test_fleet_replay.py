"""Exercise the measurement reducers with KLT unit receipts and synthetic transients."""

import csv
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from verification.test_ro_isolation_1p8v import CELL, ONE8, synthetic

sys.path.insert(0, str(CELL))
import batch_grid
import capture_grid


def write_unit(root, name, deck, samples, includes):
    directory = root / name
    directory.mkdir()
    wave = ("\n".join(" ".join(map(str, row)) for row in samples) + "\n").encode()
    (directory / "wave.dat").write_bytes(wave)
    digest = hashlib.sha256(deck.encode()).hexdigest()
    result = {"id": name, "deck_sha256": digest, "status": "pass",
              "outputs": ["wave.dat"], "missing_outputs": []}
    receipt = {"key": {"deck_sha256": digest, "includes": includes}, "result": result,
               "output_sha256": {"wave.dat": hashlib.sha256(wave).hexdigest()}}
    (directory / "unit.json").write_text(json.dumps(receipt))
    return result


def write_report(root, results):
    (root / "report.json").write_text(json.dumps({
        "backend": "batch", "engine": "ngspice", "status": "pass", "units": results,
    }))


class FleetReplay(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def write_isolation_unit(self, name, port, duration):
        staging = self.root / "staging"
        deck = (staging / f"{name}.cir").read_text()
        includes = {p.name: ONE8.sha256(p) for p in staging.glob("*.spice")
                    if f'.include "{p.name}"' in deck}
        return write_unit(self.root, name, deck, synthetic(20 + port, duration, 1), includes)

    def change_include(self, name, filename, replacement):
        path = self.root / name / "unit.json"
        receipt = json.loads(path.read_text())
        includes = receipt["key"]["includes"]
        if replacement is None:
            del includes[filename]
        else:
            includes[filename] = replacement
        path.write_text(json.dumps(receipt))

    def test_nominal_isolation_rejects_another_ports_waveform(self):
        points = [p for p in batch_grid.measure.points()
                  if p[1:4] == ("ff", -40, 1.4) and p[5:7] == ("isolated", 0.025)][:2]
        names = [batch_grid.unit_id(p) for p in points]
        batch_grid.render(self.root / "staging")
        write_report(self.root, [self.write_isolation_unit(name, p[0], p[-1])
                                 for name, p in zip(names, points)])
        output = self.root / "measurements.csv"
        with patch.object(batch_grid.measure, "points", return_value=points):
            batch_grid.reduce(self.root)
            with output.open() as stream:
                self.assertEqual([row["port"] for row in csv.DictReader(stream)], ["0", "2"])
            output.unlink()
            (self.root / names[0] / "wave.dat").write_bytes((self.root / names[1] / "wave.dat").read_bytes())
            with self.assertRaisesRegex(ValueError, names[0]):
                batch_grid.reduce(self.root)
        self.assertFalse(output.exists())

    def test_qualification_excludes_only_the_unit_with_invalid_evidence(self):
        units = [ONE8.unit("corner-ff", "", port, "ff", "isolated") for port in (0, 2)]
        names = [ONE8.deck_id(u) for u in units]
        ONE8.render(self.root / "staging", units)
        results = [self.write_isolation_unit(name, u[2], u[9])
                   for name, u in zip(names, units)]
        write_report(self.root, results)
        path = self.root / names[0] / "unit.json"
        with patch.object(ONE8, "units", return_value=units):
            args = SimpleNamespace(outdir=self.root, staging=self.root, samples=0)
            _, rows, failures = ONE8.collect(args)
            self.assertEqual([row["deck"] for row in rows], names)
            self.assertEqual(failures, [])
            (self.root / "rendered.json").write_text(json.dumps({"decks": {}}))
            with patch.object(ONE8, "HERE", self.root), self.assertRaisesRegex(ValueError, names[0]):
                ONE8.write(args)
            self.assertFalse((self.root / "measurements-1p8v.csv").exists())
            original = path.read_text()
            for field, key, value in (("output_sha256", "wave.dat", "0" * 64),
                                      ("result", "id", names[1]),
                                      ("key", "deck_sha256", results[1]["deck_sha256"])):
                with self.subTest(field=field):
                    receipt = json.loads(original)
                    receipt[field][key] = value
                    path.write_text(json.dumps(receipt))
                    _, rows, failures = ONE8.collect(args)
                    self.assertEqual([row["deck"] for row in rows], names[1:])
                    self.assertEqual([f["deck"] for f in failures], names[:1])

            # Even matching receipts and reports must describe the current bench.
            results[0]["deck_sha256"] = results[1]["deck_sha256"]
            write_report(self.root, results)
            receipt = json.loads(original)
            receipt["result"] = results[0]
            receipt["key"]["deck_sha256"] = results[0]["deck_sha256"]
            path.write_text(json.dumps(receipt))
            _, rows, failures = ONE8.collect(args)
            self.assertEqual([row["deck"] for row in rows], names[1:])
            self.assertEqual([f["deck"] for f in failures], names[:1])

    def test_nominal_requires_the_shifter_and_ring_before_writing(self):
        points = list(batch_grid.measure.points())[:2]  # port 0 isolated and unloaded
        names = [batch_grid.unit_id(p) for p in points]
        batch_grid.render(self.root / "staging")
        results = [self.write_isolation_unit(n, p[0], p[-1]) for n, p in zip(names, points)]
        write_report(self.root, results)
        shifter = CELL.parent / "ro-crossing" / "efuse_ls.spice"
        for name, filename, replacement in (
            (names[0], "efuse_ls.pex.spice", ONE8.sha256(shifter)),
            (names[0], "ro_7t_read.pex.spice", None),
            (names[1], "ro_7t.pex.spice", ONE8.sha256(CELL / "ro_7t_read.pex.spice")),
        ):
            with self.subTest(name=name, filename=filename):
                path = self.root / name / "unit.json"
                original = path.read_bytes()
                self.change_include(name, filename, replacement)
                with patch.object(batch_grid.measure, "points", return_value=points):
                    with self.assertRaisesRegex(ValueError, name) as error:
                        batch_grid.reduce(self.root)
                self.assertIn(filename, str(error.exception))
                self.assertFalse((self.root / "measurements.csv").exists())
                path.write_bytes(original)

    def test_qualification_keeps_controls_and_rejects_wrong_staged_circuits(self):
        units = [ONE8.unit("corner-ff", "", 0, "ff", mode)
                 for mode in ("isolated", "unloaded", "read")]
        units.append(ONE8.unit("mc-paired", 0, 3, "ff", "unloaded", mismatch=1, seed=1))
        names = [ONE8.deck_id(u) for u in units]
        staging = self.root / "staging"
        ONE8.render(staging, units)
        write_report(self.root, [self.write_isolation_unit(n, u[2], u[9])
                                 for n, u in zip(names, units)])
        args = SimpleNamespace(outdir=self.root, samples=1)
        with patch.object(ONE8, "units", return_value=units):
            _, rows, failures = ONE8.collect(args)
            self.assertEqual([row["deck"] for row in rows], names)
            self.assertEqual(failures, [])

            changes = {
                names[0]: ("efuse_ls.pex.spice", ONE8.sha256(CELL.parent / "ro-crossing/efuse_ls.spice")),
                names[2]: ("ro_7t_read.pex.spice", None),
                names[3]: ("ro_12t.paired.spice", ONE8.sha256(staging / "ro_12t.pex.spice")),
            }
            for name, (filename, replacement) in changes.items():
                self.change_include(name, filename, replacement)
            _, rows, failures = ONE8.collect(args)
            self.assertEqual([row["deck"] for row in rows], [names[1]])
            self.assertEqual([f["deck"] for f in failures], list(changes))
            for failure in failures:
                self.assertEqual(failure["status"], "unmeasured")
                self.assertIn(changes[failure["deck"]][0], failure["message"])

    def test_capture_requires_each_wafer_decks_staged_files(self):
        pins = {Path(f).name: h for f, h in capture_grid.wafer_files().items()}
        shifter = capture_grid.routed_ring.CROSSING / "efuse_ls.pex.spice"
        pins[shifter.name] = hashlib.sha256(shifter.read_bytes()).hexdigest()
        results = []
        for name, table, row in capture_grid.points("wafer-space"):
            args, deck, _ = capture_grid.bench(table, row, "wafer-space")
            includes = pins.copy()
            if row["port"] == "0":
                del includes["gf180mcu_fd_sc_mcu9t5v0.spice"]
            samples = [r[:7] for r in synthetic(40, args.duration_ns, 1)]
            results.append(write_unit(self.root, name, deck, samples, includes))
        write_report(self.root, results)
        capture_grid.reduce("wafer-space", self.root, False)
        output = self.root / "crossing.csv"
        with output.open() as stream:
            self.assertEqual([r["port"] for r in csv.DictReader(stream)], ["0", "2"])
        output.unlink()
        name = results[-1]["id"]
        path = self.root / name / "unit.json"
        original = path.read_text()
        for filename in (shifter.name, "gf180mcu_fd_sc_mcu9t5v0.spice", "sm141064_mim.ngspice"):
            for mismatch in (False, True):
                with self.subTest(filename=filename, mismatch=mismatch):
                    receipt = json.loads(original)
                    includes = receipt["key"]["includes"]
                    if mismatch:
                        includes[filename] = "0" * 64
                    else:
                        del includes[filename]
                    path.write_text(json.dumps(receipt))
                    with self.assertRaisesRegex(ValueError, name):
                        capture_grid.reduce("wafer-space", self.root, False)
                    self.assertFalse(output.exists())
