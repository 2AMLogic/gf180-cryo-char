"""Bind the published routed capture grids to the decks sent to the fleet."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim/readout"))
import capture_grid


class RoutedCaptureDecks(unittest.TestCase):
    def test_all_published_decks_rebuild_from_the_current_route(self):
        manifests = [
            ROOT / "design" / block / "measurements.manifest.json"
            for block in ("rings", "ro-crossing")
        ]
        recorded = {}
        for manifest in manifests:
            tables = json.loads(manifest.read_text())["fleet_measurements"]
            for shards in tables.values():
                for shard in shards:
                    for name, digest in shard["decks"].items():
                        key = (shard["source"], name)
                        self.assertNotIn(key, recorded)
                        recorded[key] = digest

        expected = {}
        for source, controller in (("open_pdks", False), ("wafer-space", False), ("open_pdks", True)):
            for name, table, row in capture_grid.points(source, controller):
                _, deck, _ = capture_grid.bench(table, row, source)
                expected[(source, name)] = hashlib.sha256(deck.encode()).hexdigest()
        self.assertEqual(len(expected), 166)
        self.assertDictEqual(recorded, expected)
