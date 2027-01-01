"""Read the four physical capacitor hierarchies and exercise a broken Kelvin contact."""

import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import klayout.db as db

from layout.gds import write_gds
from layout.selection import route

FLOW = route.ROOT / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
import earlier_selection
from held_layouts import held
GDS = held("selection").path
RECORD = FLOW / "populated-selection.json"


class PopulatedSelection(unittest.TestCase):
    def replay(self, route_gds, out):
        return subprocess.run(
            [
                sys.executable,
                str(FLOW / "populate_selection.py"),
                str(route_gds),
                str(GDS),
                str(out / "new.gds"),
                str(out / "report.json"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_serialized_hierarchies_reproduce_every_contact(self):
        expected = json.loads(RECORD.read_text())
        with (gzip.open if GDS.suffix == ".gz" else open)(GDS, "rb") as f:
            self.assertEqual(
                hashlib.file_digest(f, "sha256").hexdigest(),
                expected["populated_gds_sha256"],
            )
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            selection = out / "routing.gds"
            selection.write_bytes(gzip.decompress(earlier_selection.path("layout/selection/routing.gds").read_bytes()))
            result = self.replay(selection, out)
            self.assertEqual(result.returncode, 0, result.stderr)
            replayed = json.loads((out / "report.json").read_text())
            # The committed output carries the four original physical masters.
            # Only the digest of their containing file changes on this replay.
            expected["capacitor_source_gds_sha256"] = route.sha(GDS)
            self.assertEqual(replayed, expected)
            self.assertEqual(
                sum(len(pins) for pins in replayed["plate_contact_area_nm2"].values()),
                16,
            )

    def test_open_at_the_sense_contact_is_detected_with_abstract_still_present(self):
        layout = db.Layout()
        layout.read(str(route.GDS))
        # Cut the parent wire in the channel just east of the S1 contact.
        # The abstract pin and the physical electrode both remain pristine.
        macro = "mim_452_kelvin"
        inst = next(
            i
            for i in layout.top_cell().each_inst()
            if i.cell.name == macro + "_abstract"
        )
        pin = json.loads(route.MIM_ABSTRACT.read_text())["macros"][macro]["pins"]["S1"]
        box = db.Box(*pin["rect_nm"]).transformed(inst.trans)
        cut = db.Box(box.right + 100, box.bottom - 100, box.right + 300, box.top + 100)
        shapes = layout.top_cell().shapes(layout.layer(*route.METAL5))
        remaining = db.Region(shapes) - db.Region(cut)
        shapes.clear()
        shapes.insert(remaining)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            edited = out / "opened.gds"
            write_gds(layout, edited)
            result = self.replay(edited, out)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("F1_452 misses the physical plate at S1", result.stderr)
            self.assertFalse((out / "new.gds").exists())


if __name__ == "__main__":
    unittest.main()
