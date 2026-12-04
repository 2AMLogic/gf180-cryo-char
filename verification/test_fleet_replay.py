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


def write_unit(root, name, deck, samples, includes=None):
    directory = root / name
    directory.mkdir()
    wave = ("\n".join(" ".join(map(str, row)) for row in samples) + "\n").encode()
    (directory / "wave.dat").write_bytes(wave)
    digest = hashlib.sha256(deck.encode()).hexdigest()
    result = {"id": name, "deck_sha256": digest, "status": "pass",
              "outputs": ["wave.dat"], "missing_outputs": []}
    receipt = {"key": {"deck_sha256": digest, "includes": includes or {}}, "result": result,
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

    def test_nominal_isolation_rejects_another_ports_waveform(self):
        points = [p for p in batch_grid.measure.points()
                  if p[1:4] == ("ff", -40, 1.4) and p[5:7] == ("isolated", 0.025)][:2]
        names = [batch_grid.unit_id(p) for p in points]
        results = [
            write_unit(self.root, name, batch_grid.measure.bench_deck(p, batch_grid.PDK, local=False),
                       synthetic(20 + p[0], p[-1], 1))
            for name, p in zip(names, points)
        ]
        write_report(self.root, results)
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
        results = [write_unit(self.root, name, ONE8.deck(u), synthetic(20 + u[2], u[9], 1))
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
