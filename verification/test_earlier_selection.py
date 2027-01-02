"""The integration boundary of #191. The committed carrier trials in
`flow/shuttle-stream` were placed and routed on the selection path before it was
rebuilt: the bus interface restored codes 418 and 427-429, the switch banks and
the routing changed with them, and the MOS-capacitor master grew to twenty cells.
The trials stay records of that earlier selection until #90 regenerates them, so
a replay of a saved record reads the kept copies under `earlier-selection/`, and
those copies differ from the current tree exactly there."""

import gzip
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from layout.selection import bus_interface

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/shuttle-stream"
sys.path[:0] = [str(FLOW), str(ROOT / "verification")]
import earlier_selection  # noqa: E402
import klayout.db as db  # noqa: E402
import test_compact_carrier  # noqa: E402
from assemble import stream  # noqa: E402
from place_specimens import pins_to_route, source_points  # noqa: E402
from probe_carrier import probe  # noqa: E402
from specimen_banks import mask_path, write_views  # noqa: E402
from verification.held_layouts import held, needs_bytes  # noqa: E402

RESTORED = {"418", "427", "428", "429"}
MOSCAP = "design/moscap/moscap_bank.gds"
ROUTING = "layout/selection/routing.gds"


def digest(path):
    data = path.read_bytes()
    return hashlib.sha256(gzip.decompress(data) if path.suffix == ".gz" else data).hexdigest()


class EarlierSelection(unittest.TestCase):
    def test_the_kept_copies_carry_the_digests_the_trial_records_cite(self):
        populated = json.loads((FLOW / "populated-selection.json").read_text())
        self.assertEqual(digest(earlier_selection.path(ROUTING)), populated["selection_gds_sha256"])
        for name, entry in earlier_selection.FILES.items():
            with self.subTest(name=name):
                self.assertEqual(digest(earlier_selection.path(name)), entry["sha256"])
                self.assertNotEqual(digest(ROOT / name), entry["sha256"])

    def test_a_copy_that_is_not_the_trials_file_is_refused(self):
        entry = earlier_selection.FILES[MOSCAP]
        with unittest.mock.patch.dict(earlier_selection.FILES, {MOSCAP: {**entry, "sha256": "0" * 64}}), \
                self.assertRaisesRegex(ValueError, "not the file the committed carrier trials consumed"):
            earlier_selection.path(MOSCAP)

    def test_the_kept_interface_differs_from_the_current_one_in_the_restored_codes_alone(self):
        kept, current = earlier_selection.interface(), bus_interface.load()
        self.assertEqual({c for c in current["codes"] if current["codes"][c] != kept["codes"][c]}, RESTORED)
        self.assertEqual({k for k in current if k != "codes" and current[k] != kept[k]}, set())
        for code in RESTORED:
            with self.subTest(code=code):
                self.assertEqual((kept["codes"][code]["status"], current["codes"][code]["status"]), ("cut", "built"))
                self.assertNotIn("pins", kept["codes"][code])

    def test_the_device_carrier_views_replay_on_the_kept_masters_and_differ_in_the_moscap_bank_alone(self):
        placement = json.loads((FLOW / "device-carrier/placement.json").read_text())
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            trial = write_views(here / "trial.gds", here / "trial-lef", masks=earlier_selection.mask_path)
            current = write_views(here / "current.gds", here / "current-lef", masks=mask_path)
            self.assertEqual(digest(here / "trial.gds"), placement["specimen_views_sha256"])
        self.assertEqual({name for name in trial if trial[name] != current[name]}, {"dut_moscap_bank", "dut_array_nnative"})
        self.assertEqual(
            {k for k in trial["dut_array_nnative"] if trial["dut_array_nnative"][k] != current["dut_array_nnative"][k]},
            {"source", "source_sha256"},
        )
        self.assertEqual(sum(len(v["pins"]) for v in trial.values()), 1287)
        self.assertEqual(sum(len(v["pins"]) for v in current.values()), 1298)
        bank, before = current["dut_moscap_bank"], trial["dut_moscap_bank"]
        self.assertEqual((len(before["pins"]), len(bank["pins"])), (34, 45))
        self.assertEqual((bank["width_nm"], bank["height_nm"]), (306240, 433200))
        self.assertEqual({p for p in bank["pins"] if p[-3:] in RESTORED},
                         {"F1_418", "F2_418", "F1_427", "F2_427", "F3_427", "F1_428", "F2_428", "F3_428",
                          "F1_429", "F2_429", "F3_429"})

    def test_the_published_die_record_places_neither_rebuilt_block(self):
        for name in ("layout/die.json", "flow/shuttle-stream/reference.json"):
            with self.subTest(name=name):
                text = (ROOT / name).read_text()
                self.assertNotIn("moscap", text)
                self.assertNotIn("selection_top", text)


def run(script, *args, earlier=True, reads=None):
    """Run a committed entry point as the README does, with or without the switch.

    With `reads`, the entry point runs through `stream_reads.py`, which lists
    every stream it reads in that file."""
    env = {**os.environ, "PYTHONPATH": f"{ROOT}{os.pathsep}{FLOW}"}
    env.pop(earlier_selection.ENV, None)
    if earlier:
        env[earlier_selection.ENV] = "1"
    command = [sys.executable, str(FLOW / script), *map(str, args)]
    if reads is not None:
        command = [sys.executable, str(ROOT / "verification/stream_reads.py"), str(reads), *command[1:]]
    return subprocess.run(command, capture_output=True, text=True, env=env, cwd=ROOT)


class EntryPoints(unittest.TestCase):
    """The README's replay commands read the kept inputs, and reproduce the records."""

    @classmethod
    def setUpClass(cls):
        # The compact-carrier fixture, without that class's own tests.
        test_compact_carrier.CompactCarrierGeometry.setUpClass.__func__(cls)

    core_preview = test_compact_carrier.CompactCarrierGeometry.core_preview
    powered = test_compact_carrier.CompactCarrierGeometry.powered

    def test_lef_staging_takes_the_bank_the_saved_block_holds(self):
        sys.path.insert(0, str(FLOW / "selection-carrier"))
        import stage_lefs

        kept = earlier_selection.path("layout/selection/banks/sw_bank_26.lef").read_bytes()
        with needs_bytes():  # staging itself refuses without a broker
            stage_lefs.check_bank(kept)
        with self.assertRaisesRegex(ValueError, "not the saved block's bank"):
            stage_lefs.check_bank((ROOT / "layout/selection/banks/sw_bank_26.lef").read_bytes())

    def test_the_kept_bank_abstract_is_the_width_of_the_saved_bank(self):
        text = earlier_selection.path("layout/selection/banks/sw_bank_26.lef").read_text()
        self.assertIn("SIZE 187.0000 BY 101.0000", text)
        layout = db.Layout()
        layout.read(str(held("selection").path))
        self.assertEqual(layout.cell("sw_bank_26").bbox().width() * layout.dbu, 187.0)

    def test_the_specimen_view_command_reproduces_the_trials_views(self):
        placement = json.loads((FLOW / "device-carrier/placement.json").read_text())
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            for earlier, contacts, expected in (
                (True, 1287, placement["specimen_views_sha256"]),
                (False, 1298, None),
            ):
                with self.subTest(earlier=earlier):
                    done = run("specimen_banks.py", here / "v.gds", here / "lef", here / "c.json", earlier=earlier)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    record = json.loads((here / "c.json").read_text())
                    self.assertEqual(sum(len(v["pins"]) for v in record.values()), contacts)
                    if expected:
                        self.assertEqual(digest(here / "v.gds"), expected)
                    else:
                        self.assertNotEqual(digest(here / "v.gds"), placement["specimen_views_sha256"])

    def test_the_exit_layer_placements_reproduce_the_recorded_views(self):
        record = json.loads((FLOW / "device-carrier/isofet-exits-order.json").read_text())
        for name, row in record["layers"].items():
            layers = row["exits"]
            with self.subTest(layers=name), tempfile.TemporaryDirectory() as tmp:
                here = Path(tmp)
                done = run("exit_layers.py", "place", "--layers", *layers, "--output", here / "p.def",
                           "--views", here / "v.gds", "--lef", here / "lef")
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(digest(here / "v.gds"), row["specimen_views_sha256"])
                self.assertEqual(json.loads(done.stdout)["specimen_views_sha256"], row["specimen_views_sha256"])

    def test_the_probe_replays_the_compact_preview_on_the_kept_interface(self):
        layout, routed = self.core_preview()
        gds = self.work / "kept-preview.gds"
        from layout.gds import write_gds

        write_gds(layout, gds)
        report = self.work / "kept-report.json"
        reads = self.work / "kept-reads.json"
        done = run("probe_carrier.py", gds, routed, self.work, report, "--placement-preview", reads=reads)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(report.read_text())
        self.assertEqual(json.loads(reads.read_text()), [str(gds)])
        self.assertEqual((result["digital_nets"], result["isolated_capacitor_plates"]), (90, 8))
        refused = run("probe_carrier.py", gds, routed, self.work, self.work / "r.json",
                      "--placement-preview", earlier=False)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("has 0 components", refused.stderr)
        with unittest.mock.patch.dict(os.environ, {earlier_selection.ENV: "1"}):
            self.assertEqual(probe(gds, routed, self.work, preview=True)["digital_nets"], 90)

    def test_placement_finds_the_pins_the_kept_interface_builds(self):
        base = stream(self.powered)
        targets = source_points(base)
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            done = run("specimen_banks.py", here / "v.gds", here / "lef", here / "c.json")
            self.assertEqual(done.returncode, 0, done.stderr)
            records = json.loads((here / "c.json").read_text())
        with unittest.mock.patch.dict(os.environ, {earlier_selection.ENV: "1"}):
            nets, missing = pins_to_route(records, targets)
        self.assertEqual(missing, [])
        with unittest.mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(earlier_selection.ENV, None)
            with self.assertRaisesRegex(ValueError, "Unexpected differences|missing"):
                pins_to_route(records, targets)


if __name__ == "__main__":
    unittest.main()
