"""Check that a shipped entry point re-derives every recorded padframe-power field."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/padframe-power"
REPLAY = (FLOW / "replay.sh").read_text()
ENTRY_POINTS = ("replay.sh", "review.artifacts.json")


def digest_check(argument):
    """Return the Python body of the replay check that receives ``argument``."""
    pattern = rf"^python3 - [^\n]*{re.escape(argument)}[^\n]*<<'PY'\n(.*?)\nPY$"
    body, = re.findall(pattern, REPLAY, flags=re.M | re.S)
    return body


class PadframePowerTests(unittest.TestCase):
    def setUp(self):
        self.record = json.loads((FLOW / "evidence.json").read_text())

    def test_every_field_names_the_entry_point_that_rederives_it(self):
        coverage = self.record["coverage"]
        self.assertEqual(set(coverage["fields"]), set(self.record) - {"coverage"})
        for entry in (*coverage["fields"].values(), *coverage["controls"].values()):
            self.assertIn(entry, ENTRY_POINTS)
            self.assertTrue((FLOW / entry).is_file(), entry)
        supplement = {key for key, entry in coverage["fields"].items() if entry != "replay.sh"}
        self.assertEqual(supplement, {"named_probes"})
        self.assertEqual(coverage["controls"], {
            "open_strap": "replay.sh", "metal4_bridge": "review.artifacts.json"})

    def test_replay_pins_the_review_archive_it_names(self):
        entry, = json.loads((FLOW / "review.artifacts.json").read_text())["entries"]
        pin = re.search(r"^review_sha256=([0-9a-f]{64})$", REPLAY, flags=re.M)
        self.assertIsNotNone(pin, "replay.sh pins no review archive digest")
        self.assertEqual(pin[1], entry["sha256"])
        self.assertIn(entry["name"], REPLAY)

    def test_pinned_digest_check_rejects_a_changed_archive_or_pin(self):
        content = b"review archive"
        digest = hashlib.sha256(content).hexdigest()
        manifest = {"entries": [{"sha256": digest}]}
        check = digest_check('"$review_sha256"')
        with tempfile.TemporaryDirectory() as tmp:
            archive, manifest_path = Path(tmp) / "archive.tar.zst", Path(tmp) / "manifest.json"
            manifest_path.write_text(json.dumps(manifest))

            def run(pin, data):
                archive.write_bytes(data)
                return subprocess.run(
                    [sys.executable, "-", str(archive), str(manifest_path), pin],
                    input=check, text=True, capture_output=True,
                )

            self.assertEqual(run(digest, content).returncode, 0)
            for pin, data in (("0" * 64, content), (digest, b"changed archive")):
                with self.subTest(pin=pin[:8], data=data):
                    result = run(pin, data)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("Review archive digest mismatch", result.stderr)
