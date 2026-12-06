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
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from layout.selection import bus_interface

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/shuttle-stream"
sys.path.insert(0, str(FLOW))
import earlier_selection  # noqa: E402
from specimen_banks import write_views  # noqa: E402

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
            current = write_views(here / "current.gds", here / "current-lef")
            self.assertEqual(digest(here / "trial.gds"), placement["specimen_views_sha256"])
        self.assertEqual({name for name in trial if trial[name] != current[name]}, {"dut_moscap_bank"})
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


if __name__ == "__main__":
    unittest.main()
