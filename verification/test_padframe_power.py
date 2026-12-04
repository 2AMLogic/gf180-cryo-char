"""Check that a shipped entry point re-derives every recorded padframe-power field."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from layout.pad_straps import PAD_REACH, ring_landing, via_name

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flow/padframe-power"
REPLAY = (FLOW / "replay.sh").read_text()
ENTRY_POINTS = ("replay.sh", "review.artifacts.json")
CONNECT = (FLOW / "connect.py").read_text()
FINGERS = (FLOW / "check_fingers.py").read_text()
OPEN = (FLOW / "check_open.py").read_text()
sys.path.insert(0, str(FLOW))
import cut_plan  # noqa: E402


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
        self.assertEqual(PAD_REACH, 900)
        self.assertRegex(CONNECT, r"NEW Metal2 8000 \+ SHAPE STRIPE \( \{x\} \{y\} \) \( \{x \+ dx\} \{y \+ dy\} \)")
        # A 2x2 landing pad is 0.45 um wide and needs 0.28 um to a Metal4 stripe, from both polarities.
        self.assertIn('mesh_stripes["VDD"] + mesh_stripes["VSS"]', CONNECT)
        self.assertEqual(ring_landing(20000, [(9500, 19500)], 5500), (20960, 4))
        # The compact 0.90 µm gap needs a 5 nm slide even for the narrow stack.
        edges = [(3907640, 3917640), (3919440, 3929440)]
        self.assertEqual(ring_landing(3918470, edges, 3100), (3918480, 2))
        self.assertEqual(via_name(4, 2), "Via4_2CUT_V")
        with self.assertRaisesRegex(ValueError, "No legal"):
            ring_landing(3918470, edges, 0)
        # Every one of the 47 VDD and 47 VSS tie-bank stacks gets a 0.28 um wire on Metal2 and on Metal3.
        self.assertIn("STUB_HALF_LENGTH = 600", CONNECT)
        self.assertIn('assert len(tie_stacks[net]) == 47', CONNECT)
        self.assertRegex(CONNECT, r"NEW Metal2 560 \+ SHAPE STRIPE \( \{x\} \{y - STUB_HALF_LENGTH\} \)")
        self.assertRegex(CONNECT, r"NEW Metal3 560 \+ SHAPE STRIPE \( \{x - STUB_HALF_LENGTH\} \{y\} \)")
        # The per-finger cut plan is recorded and is what both checkers count.
        self.assertIn('"ring_layer": ring_layer, "cuts": cuts}', CONNECT)
        self.assertIn('expected = sorted(map(tuple, finger["cuts"]))', FINGERS)
        self.assertIn('for _, count in finger["cuts"]', OPEN)

    def plan(self, fallback=2):
        """Return 108 fingers over 18 pads shaped like the recorded plan: 96 Metal4 ring, 12 Metal5 ring."""
        fingers = [{"pad_m2": [i, 0], "ring_layer": "Metal4" if i < 96 else "Metal5",
                    "cuts": [[n, 4] for n in range(2, 4 if i < 96 else 5)]} for i in range(108)]
        for finger in fingers[96:96 + fallback]:
            finger["cuts"] = [[2, 4], [3, 2], [4, 2]]
        return {f"pad{k}": {"fingers": fingers[k * 6:k * 6 + 6]} for k in range(18)}

    def test_cut_plan_pins_the_904_cut_population_independently(self):
        cut_plan.check(self.plan())
        for broken in (self.plan(fallback=12), self.plan(fallback=0)):
            with self.subTest(fallback=sum(f["cuts"] == cut_plan.FALLBACK for p in broken.values() for f in p["fingers"])):
                with self.assertRaises(AssertionError):
                    cut_plan.check(broken)
        shifted = self.plan()
        shifted["pad0"]["fingers"][0]["cuts"] = [[2, 4]]
        with self.assertRaises(AssertionError):
            cut_plan.check(shifted)
        self.assertIn("cut_plan.check(trace)", CONNECT)
        self.assertIn("cut_plan.check(pads)", FINGERS)


class DeckRulePortTests(unittest.TestCase):
    """check_deck.py flags the pre-repair geometry and passes the repaired one (issue #93)."""

    def counts(self, metal2, via2, metal3=()):
        import klayout.db as db
        import check_deck
        layout = db.Layout()
        layout.dbu = 0.0005
        top = layout.create_cell("top")
        for name, boxes in (("Metal2", metal2), ("Via2", via2), ("Metal3", metal3)):
            idx = layout.layer(name)
            for box in boxes:
                top.shapes(idx).insert(db.Box(*box))
        for name in ("Metal4", "Metal5", "Via3", "Via4"):
            layout.layer(name)
        return check_deck.rules(layout, check_deck.collect(layout, top))

    def test_strap_ending_at_the_via_centre_is_a_v2_3b_finding_and_the_reach_repair_is_not(self):
        # 0.26 um cut (520 dbu at 0.5 nm); Metal2 pad ends flush with the cut: no overlap.
        cut = (0, 0, 520, 520)
        flush = [(-2000, 0, 520, 520)]
        reached = [(-2000, -100, 700, 620)]
        metal3 = [(-2000, -100, 700, 620)]
        self.assertGreater(self.counts(flush, [cut], metal3)["V2.3b"], 0)
        self.assertEqual(self.counts(reached, [cut], metal3)["V2.3b"], 0)

    @staticmethod
    def cuts(columns, rows, space, x0=0, y0=0):
        """Return ``columns`` x ``rows`` 0.26 um cuts ``space`` apart, in 0.5 nm units."""
        pitch = 520 + space
        return [(x0 + i * pitch, y0 + j * pitch, x0 + i * pitch + 520, y0 + j * pitch + 520)
                for i in range(columns) for j in range(rows)]

    def test_v2b_selects_the_decks_arrays_and_only_those(self):
        """via.rb via_rule_2b: fused block, smaller side 1.86 um or more, 16 or more cuts."""
        def found(via2):
            return self.counts([], via2)["V2.2b"]
        # 4x4 at 0.30 um: 12 facing pairs each way. The port once dropped every array and said 0.
        self.assertEqual(found(self.cuts(4, 4, 600)), 24)
        self.assertEqual(found(self.cuts(4, 8, 600)), 52)
        self.assertEqual(found(self.cuts(4, 4, 720)), 0)  # 0.36 um: compliant
        # Under the threshold the same 0.30 um spacing is legal: 9 cuts, then 24 cuts only 1.38 um wide.
        self.assertEqual(found(self.cuts(3, 3, 600)), 0)
        self.assertEqual(found(self.cuts(3, 8, 600)), 0)
        # A block with a tail narrower than 1.86 um is dropped whole (the deck's loc_exc).
        self.assertEqual(found(self.cuts(4, 4, 600) + self.cuts(2, 8, 600, y0=4 * 1120)), 0)
        # The #93 mechanism: a 2x2 landing 0.295 um beside a compliant 4x4 fuses with it (< 0.4 um)
        # and is then short of 0.36 um; at 0.49 um, the repaired clearance, it stays separate.
        array = self.cuts(4, 4, 720)
        right = 3 * 1240 + 520
        self.assertGreater(found(array + self.cuts(2, 2, 520, x0=right + 590)), 0)
        self.assertEqual(found(array + self.cuts(2, 2, 520, x0=right + 980)), 0)

    def test_tie_stack_cross_is_an_area_finding_until_the_stub_completes_it(self):
        cross = [(0, 100, 760, 660), (100, 0, 660, 760)]  # two 0.28 x 0.38 um pads: 0.1344 um2
        self.assertEqual(self.counts(cross, [])["M2.3"], 1)
        self.assertEqual(self.counts(cross + [(100, -220, 660, 980)], [])["M2.3"], 0)  # 0.196 um2
