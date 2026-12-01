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
CONNECT = (FLOW / "connect.py").read_text()
FINGERS = (FLOW / "check_fingers.py").read_text()
OPEN = (FLOW / "check_open.py").read_text()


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

    def test_supplement_record_check_verifies_probes_and_controls(self):
        check = digest_check('"$work/review/records"')
        nominal = {"probed_labels": self.record["named_probes"], "rail_short": False,
                   "pad_rail_connectivity": {"supply_components": ["VDD", "VSS"]}}
        short = {"rail_short": True, "pad_rail_connectivity": {"supply_components": ["VDD"]}}
        faults = (
            ("physical", "probed_labels",
             {**nominal, "probed_labels": nominal["probed_labels"] + 1},
             "The review supplement's probe count differs from evidence.json"),
            ("physical", "rail_short", {**nominal, "rail_short": True},
             "The review supplement does not report two separate supply components"),
            ("physical", "supply_components",
             {**nominal, "pad_rail_connectivity": {"supply_components": ["VDD"]}},
             "The review supplement does not report two separate supply components"),
            ("short", "rail_short", {**short, "rail_short": False},
             "The review supplement's Metal4 bridge control does not report a rail short"),
            ("short", "supply_components",
             {**short, "pad_rail_connectivity": {"supply_components": ["VDD", "VSS"]}},
             "The review supplement's Metal4 bridge control does not report a rail short"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            records = Path(tmp) / "records"
            records.mkdir()

            def run(records_by_name):
                for name, data in records_by_name.items():
                    (records / f"{name}.json").write_text(json.dumps(data))
                return subprocess.run(
                    [sys.executable, "-", str(records), str(FLOW / "evidence.json")],
                    input=check, text=True, capture_output=True,
                )

            self.assertEqual(run({"physical": nominal, "short": short}).returncode, 0)
            for name, field, faulty, message in faults:
                with self.subTest(fault=f"{name}.{field}"):
                    result = run({"physical": nominal, "short": short} | {name: faulty})
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(message, result.stderr)

    def test_straps_and_stacks_land_precheck_legal_geometry(self):
        """The DEF edits that removed the #93 findings stay in the connect step (issue #93)."""
        # The reader gives special-net wires no end extension: carry each strap to its via's far pad edge.
        self.assertIn("PAD_REACH = 900", CONNECT)
        self.assertRegex(CONNECT, r"NEW Metal2 8000 \+ SHAPE STRIPE \( \{x\} \{y\} \) \( \{x \+ dx\} \{y \+ dy\} \)")
        # A 2x2 landing pad is 0.45 um wide and needs 0.28 um to a Metal4 stripe, from both polarities.
        self.assertIn("STRIPE_CLEARANCE = PAD_REACH + 2 * 280", CONNECT)
        self.assertIn('mesh_stripes["VDD"] + mesh_stripes["VSS"]', CONNECT)
        self.assertIn('cuts = [(2, 4), (3, 2), (4, 2)]', CONNECT)
        self.assertIn('"Via{n}_2CUT_V"', CONNECT)
        # Every one of the 47 VDD and 47 VSS tie-bank stacks gets a 0.28 um wire on Metal2 and on Metal3.
        self.assertIn("STUB_HALF_LENGTH = 600", CONNECT)
        self.assertIn('assert len(tie_stacks[net]) == 47', CONNECT)
        self.assertRegex(CONNECT, r"NEW Metal2 560 \+ SHAPE STRIPE \( \{x\} \{y - STUB_HALF_LENGTH\} \)")
        self.assertRegex(CONNECT, r"NEW Metal3 560 \+ SHAPE STRIPE \( \{x - STUB_HALF_LENGTH\} \{y\} \)")
        # The per-finger cut plan is recorded and is what both checkers count.
        self.assertIn('"ring_layer": ring_layer, "cuts": cuts}', CONNECT)
        self.assertIn('expected = sorted(map(tuple, finger["cuts"]))', FINGERS)
        self.assertIn('for _, count in finger["cuts"]', OPEN)
