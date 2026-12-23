"""The GF180 density-fill pin is defined once and every generator shares it (issue 173).

`layout/fill_pin.py` holds the source URL, the digest and `pinned_fill`; the
generators, their verifiers, the MIM build and the switch-bank builder import
them. Two scripts keep their own copy because a recorded digest of the script
itself pins them (`measurements.manifest.json`, `build-record.json`), so the
single-definition checks allow for exactly those two and no others. A copy
that creeps back would verify against a digest the pin no longer names.
"""

import hashlib
import io
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from layout import fill_pin  # noqa: E402

PIN = "layout/fill_pin.py"
PINNED = (
    "design/ro-isolation/physical.py",
    "design/ro-isolation/return-trial/bank/build/island_12t.py",
)
CODE = b"# the pinned density-fill script\n"


def spelling(literal):
    """The tracked scripts with a line matching `literal`, as `git grep -l` lists them."""
    expression = re.compile(literal, re.M)
    tracked = subprocess.check_output(["git", "ls-files", "*.py"], cwd=ROOT, text=True).split()
    return sorted(path for path in tracked if expression.search((ROOT / path).read_text()))


class DefinedOnce(unittest.TestCase):
    def test_the_pin_is_defined_once(self):
        self.assertEqual(spelling(r"^FILL_(SHA256|SOURCE|URL) *="), sorted([PIN, PINNED[1]]))

    def test_the_digest_is_compared_in_the_pin_and_the_two_pinned_scripts_only(self):
        self.assertEqual(spelling(r"!=[ \t]*FILL_SHA256\b"), sorted([PIN, *PINNED]))

    def test_no_other_script_carries_the_source_or_the_digest(self):
        self.assertEqual(spelling(re.escape(fill_pin.FILL_SOURCE)), [PIN])
        self.assertEqual(spelling(re.escape(fill_pin.FILL_SHA256)), sorted([PIN, PINNED[1]]))


class PinnedFill(unittest.TestCase):
    def test_a_local_copy_with_other_contents_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fill_partitions.py"
            path.write_bytes(b"# not the density-fill script\n")
            with self.assertRaises(ValueError):
                fill_pin.pinned_fill(path)
            self.assertEqual(path.read_bytes(), b"# not the density-fill script\n")

    def test_a_matching_local_copy_is_returned_and_left_as_it_was(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fill_partitions.py"
            path.write_bytes(CODE)
            with mock.patch.object(fill_pin, "FILL_SHA256", hashlib.sha256(CODE).hexdigest()):
                self.assertEqual(fill_pin.pinned_fill(path), CODE)
            self.assertEqual(path.read_bytes(), CODE)

    def test_without_a_local_copy_the_pinned_source_is_fetched(self):
        response = io.BytesIO(CODE)
        with mock.patch.object(fill_pin, "FILL_SHA256", hashlib.sha256(CODE).hexdigest()), \
                mock.patch.object(fill_pin, "urlopen", return_value=response) as fetch:
            self.assertEqual(fill_pin.pinned_fill(), CODE)
        self.assertEqual(fetch.call_args, mock.call(fill_pin.FILL_SOURCE, timeout=30))
        self.assertTrue(response.closed)

    def test_the_fetched_script_is_held_to_the_digest(self):
        response = io.BytesIO(b"# not the density-fill script\n")
        with mock.patch.object(fill_pin, "urlopen", return_value=response):
            with self.assertRaises(ValueError):
                fill_pin.pinned_fill()
        self.assertTrue(response.closed)


if __name__ == "__main__":
    unittest.main()
