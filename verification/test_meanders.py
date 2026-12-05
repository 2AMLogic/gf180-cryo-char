import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest import mock

import klayout.db as db

from layout.selection import landing

ROOT = Path(__file__).resolve().parents[1]
FAMILY = ROOT / "design" / "meanders"
MAP = ROOT / "spec" / "structure-map.md"
LAYERS = {
    "Metal2": 36,
    "Metal3": 42,
    "Metal4": 46,
    "MetalTop": 81,
    "via1": 35,
    "via2": 38,
    "via3": 40,
    "via4": 41,
}
TERMINALS = ("F1", "S1", "F2", "S2")
PLACED = {
    465: "resmet_m2",
    466: "resmet_m3",
    467: "resmet_m4",
    468: "resmet_m5",
    471: "resmet_m2",
    472: "resmet_m3",
    473: "resmet_m4",
    474: "resmet_m5",
    478: "vdaisy_v1",
    479: "vdaisy_v2",
    480: "vdaisy_v3",
    481: "vdaisy_v4",
}
DROPPED = {464, 469, 470, 475, 476, 477}
WIDTH = {
    "resmet_m2": 280,
    "resmet_m3": 280,
    "resmet_m4": 280,
    "resmet_m5": 440,
    "vdaisy_v1": 280,
    "vdaisy_v2": 280,
    "vdaisy_v3": 280,
    "vdaisy_v4": 440,
}
SPACE = {
    "resmet_m2": 280,
    "resmet_m3": 280,
    "resmet_m4": 280,
    "resmet_m5": 460,
    "vdaisy_v1": 280,
    "vdaisy_v2": 280,
    "vdaisy_v3": 280,
    "vdaisy_v4": 460,
}


def map_rows():
    rows = {}
    for line in MAP.read_text().splitlines():
        if not line.startswith("| "):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) == 7 and cells[0].isdigit() and 464 <= int(cells[0]) <= 481:
            rows[int(cells[0])] = cells
    return rows


class MeanderBank(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.structures = json.loads((FAMILY / "structures.json").read_text())
        cls.record = json.loads((FAMILY / "verification.json").read_text())
        cls.codes = cls.structures["codes"]

    def test_every_map_row_has_a_disposition(self):
        rows = map_rows()
        self.assertEqual(set(rows), set(range(464, 482)))
        self.assertEqual({int(c) for c in self.codes}, set(rows))
        for code, row in rows.items():
            entry = self.codes[str(code)]
            target = row[6]
            with self.subTest(code=code):
                self.assertEqual(entry["specimen"], row[2])
                if code in DROPPED:
                    self.assertTrue(target.startswith("Dropped"))
                    self.assertEqual(entry["status"], "dropped")
                    self.assertEqual(entry["reason"], target)
                    self.assertNotIn("pins", entry)
                    continue
                self.assertEqual(LAYERS[target.split(",", 1)[0]], entry["layer"])
                self.assertEqual(entry["cell"], PLACED[code])
                self.assertEqual(entry["status"], "built")
                self.assertEqual(set(entry["pins"]), set(TERMINALS))

    def test_streams_match_their_recorded_digests(self):
        recorded = self.record["sha256"]
        streams = {f"{name}.gds" for name in self.structures["cells"]}
        streams |= {
            "meander_via_bank.gds",
            "meander_via_bank.lef",
            "meander_via_bank.spice",
            "meander_via_bank.socket.json",
            "structures.json",
        }
        self.assertEqual(set(recorded), streams)
        for name, digest in recorded.items():
            with self.subTest(name=name):
                self.assertEqual(
                    hashlib.sha256((FAMILY / name).read_bytes()).hexdigest(), digest
                )
        self.assertEqual(
            self.record["pdk"]["open_pdks"], "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
        )

    def test_every_stream_passes_both_drc_decks(self):
        for name, cell in self.record["cells"].items():
            with self.subTest(cell=name):
                self.assertEqual(
                    (cell["native"]["status"], cell["native"]["violations"]),
                    ("clean", 0),
                )
                self.assertEqual(cell["native"]["checked_categories"], 763)
                self.assertEqual(cell["curated"], {"status": "clean", "rules": {}})
        bank = self.record["bank"]
        self.assertEqual(
            (bank["native"]["status"], bank["native"]["violations"]), ("clean", 0)
        )
        self.assertEqual(bank["native"]["checked_categories"], 763)
        self.assertEqual(bank["curated"], {"status": "clean", "rules": {}})

    def test_lvs_matches_the_bank_and_fails_the_faults(self):
        bank = self.record["bank"]
        mixed = bank["curated_lvs"]
        self.assertEqual(mixed["status"], "match")
        for key, expected in {"nets": 381, "devices": 369, "pins": 48}.items():
            self.assertEqual(mixed["counts"][key], dict.fromkeys(("layout", "reference", "matched"), expected))
        report = json.loads((FAMILY / "lvs-meander_via_bank-curated.json").read_text())
        self.assertEqual(report["provenance"]["klt_git_commit"], "b78864e82bb0f44e320554c1fc0114e31745fc61")
        for name, cell in self.record["cells"].items():
            with self.subTest(cell=name):
                if name in {"resmet_m5", "vdaisy_v4"}:
                    self.assertEqual(cell["lvs"]["status"], "mismatch")
                    result = cell["curated_lvs"]
                else:
                    result = cell["lvs"]
                self.assertEqual(result["status"], "match")
                self.assertEqual(result["counts"]["pins"]["matched"], 4)
        self.assertEqual(bank["lvs"]["status"], "mismatch")
        self.assertEqual(self.record["deck_control"]["status"], "match")
        self.assertEqual(self.record["deck_control"]["counts"]["pins"],
                         {"layout": 0, "reference": 2, "matched": 0})
        self.assertEqual(set(bank["faults"]), {"meander_open", "via_open", "via4_open", "terminal_short"})
        for result in bank["faults"].values():
            self.assertEqual(result["status"], "mismatch")
        via4 = bank["faults"]["via4_open"]["mismatches"]
        self.assertEqual(via4["device.unmatched"], 1)
        self.assertEqual(via4["net.split"], 1)

    def test_geometry_keeps_the_drawn_minima_and_the_window(self):
        for name, cell in self.structures["cells"].items():
            with self.subTest(cell=name):
                self.assertEqual(cell["width_nm"], WIDTH[name])
                self.assertEqual(cell["space_nm"], SPACE[name])
                self.assertEqual(cell["run_nm"], 40000)
                self.assertLessEqual(cell["window_extent_nm"], 40000)
                self.assertGreaterEqual(cell["window_extent_nm"], 39000)
                self.assertEqual(cell["turns"], cell["runs"] - 1)
                self.assertEqual(
                    cell["turn_vias"],
                    cell["runs"] - 1 if cell["kind"] == "chain" else 0,
                )
                if cell["kind"] == "meander":
                    self.assertEqual(cell["pitch_nm"], WIDTH[name] + cell["space_nm"])
                    self.assertEqual(
                        cell["length_nm"],
                        40000 * cell["runs"] + (cell["runs"] - 1) * cell["space_nm"],
                    )
                else:
                    self.assertEqual(cell["length_nm"], 40000 * cell["runs"])
                self.assertEqual(
                    cell["resistors"],
                    3 if cell["kind"] == "meander" else cell["runs"] + 2,
                )

    def test_every_built_code_has_four_kelvin_pins_inside_the_bank(self):
        outline = self.structures["bank"]["outline_nm"]
        boxes = []
        for code in PLACED:
            pins = self.codes[str(code)]["pins"]
            for terminal in TERMINALS:
                box = pins[terminal]
                with self.subTest(code=code, terminal=terminal):
                    self.assertEqual((box[2] - box[0], box[3] - box[1]), (1000, 1000))
                    self.assertTrue(outline[0] <= box[0] < box[2] <= outline[2])
                    self.assertTrue(outline[1] <= box[1] < box[3] <= outline[3])
                boxes.append(tuple(box))
            self.assertEqual(
                [(pins[t][1], pins[t][3]) for t in ("F2", "S2")], [(1000, 2000)] * 2
            )
            self.assertEqual(
                [(pins[t][1], pins[t][3]) for t in ("F1", "S1")], [(47000, 48000)] * 2
            )
            slot = self.codes[str(code)]["slot"] * 56000
            # The sense contact sits between its force pin and the body window.
            self.assertTrue(
                pins["F2"][0] < pins["S2"][0] and pins["S2"][2] < slot + 7000
            )
            if pins["F1"][0] > pins["S1"][0]:
                self.assertTrue(slot + 47000 < pins["S1"][0] < pins["F1"][0])
            else:
                self.assertTrue(
                    pins["F1"][0] < pins["S1"][0] and pins["S1"][2] < slot + 7000
                )
        self.assertEqual(len(boxes), 48)
        self.assertEqual(len(set(boxes)), 48)

    def test_lef_and_spice_name_every_pin_by_code(self):
        lef = (FAMILY / "meander_via_bank.lef").read_text()
        self.assertIn("ORIGIN 0 0 ;", lef)
        w, h = (v / 1000 for v in (self.structures["bank"]["outline_nm"][2:]))
        self.assertIn(f"SIZE {w:.3f} BY {h:.3f} ;", lef)
        names = [f"{t}_{code}" for code in PLACED for t in TERMINALS]
        self.assertEqual(sorted(re.findall(r"^  PIN (\S+)", lef, re.M)), sorted(names))
        for code in PLACED:
            for terminal in TERMINALS:
                x1, y1, x2, y2 = (
                    v / 1000 for v in self.codes[str(code)]["pins"][terminal]
                )
                self.assertIn(f"RECT {x1:.3f} {y1:.3f} {x2:.3f} {y2:.3f} ;", lef)
        spice = (FAMILY / "meander_via_bank.spice").read_text()
        header = re.search(r"^\.subckt meander_via_bank ([^\n]*)", spice, re.M).group(1)
        self.assertEqual(header.split(), names)
        calls = re.findall(r"^X(\d+) (\S+) (\S+) (\S+) (\S+) (\S+)$", spice, re.M)
        self.assertEqual({int(c[0]) for c in calls}, set(PLACED))
        for code, *nets_and_cell in calls:
            self.assertEqual(
                nets_and_cell, [f"{t}_{code}" for t in TERMINALS] + [PLACED[int(code)]]
            )
        for cell, info in self.structures["cells"].items():
            body = re.search(
                rf"^\.subckt {cell}\b.*?^\.ends", spice, re.M | re.S
            ).group()
            self.assertIn(f".subckt {cell} F1 S1 F2 S2", body)
            self.assertRegex(body, r"(?m)^Rlead1 F1 S1 rm2 l=2u w=0.28u$")
            self.assertRegex(body, r"(?m)^Rlead2 S2 F2 rm2 l=2u w=0.28u$")
            resistors = re.findall(r"^(R\S+) (\S+) (\S+) (\S+) ", body, re.M)
            self.assertEqual(len(resistors), info["resistors"])
            models = {r[3] for r in resistors}
            self.assertEqual(models, set(info["models"]))
            if info["kind"] == "meander":
                self.assertEqual([r[1:3] for r in resistors[1:2]], [("S1", "S2")])
            else:
                runs = info["runs"]
                self.assertEqual(resistors[1][1:3], ("S1", f"v{runs - 2}"))
                self.assertIn(resistors[1][3], models)
                self.assertEqual(resistors[-2][1:3], ("v0", "S2"))

    def test_bank_pins_agree_with_the_bus_interface_contract(self):
        contract = json.loads((ROOT / "layout" / "selection" / "bus-interface.json").read_text())["codes"]
        placed = set(self.structures["bank"]["placed_codes"])
        for code in placed:
            self.assertEqual(contract[str(code)]["status"], "built")
            expected = [f"{bus}_{code:03d}" for bus in ("F1", "S1", "F2", "S2")]
            self.assertEqual(contract[str(code)]["pins"][str(code)], expected)
        built = {int(c) for c, row in contract.items() if 464 <= int(c) <= 481 and row["status"] == "built"}
        self.assertEqual(placed, built)
        self.assertEqual([self.codes[str(c)]["slot"] for c in (468, 474, 481)], [3, 7, 11])
        self.assertEqual(self.structures["bank"]["reserved_codes"], [])

    def test_dummy_fill_leaves_every_pins_landing_window(self):
        """Issue #113's own measurement on meander_via_bank and the eight standalone
        cell streams: the LEF / declared pin rectangles against every dummy-metal
        layer, then the 2.5 um-grown window the track contract reserves."""
        tracks = landing.tracks()
        pins = landing.lef_pins(FAMILY / "meander_via_bank.lef")
        declared = {
            f"{t}_{code}": db.Box(*self.codes[str(code)]["pins"][t])
            for code in PLACED
            for t in TERMINALS
        }
        self.assertEqual(pins, declared)
        self.assertEqual(len(pins), 48)
        layout = db.Layout()
        layout.read(str(FAMILY / "meander_via_bank.gds"))
        dummy = landing.dummy_regions(layout, layout.top_cell())
        self.assertEqual(sorted(dummy), ["34/4", "42/4", "46/4", "81/4"])
        hits, _ = landing.covered(pins.values(), dummy)
        self.assertEqual(hits, 0)
        window = landing.window(
            pins.values(), db.Box(*self.structures["bank"]["outline_nm"]), tracks
        )
        for label, region in dummy.items():
            self.assertEqual((window & region).area(), 0, label)

        evidence = self.record["bank"]["landing"]
        self.assertEqual(evidence["layers"], [[34, 4], [42, 4], [46, 4], [81, 4]])
        self.assertEqual(evidence["clearance_nm"], landing.clearance(tracks))
        self.assertEqual(evidence["pins"], 48)
        self.assertEqual(evidence["untrimmed"]["pins_with_dummy"], 24)
        self.assertEqual(evidence["trimmed"]["pins_with_dummy"], 0)
        for label in dummy:
            self.assertEqual(evidence["trimmed"]["window_under_dummy_um2"][label], 0)
            self.assertGreater(evidence["untrimmed"]["window_under_dummy_um2"][label], 0)
            self.assertAlmostEqual(
                evidence["untrimmed"]["dummy_um2"][label]
                - evidence["trimmed"]["dummy_um2"][label],
                evidence["removed_um2"][label],
                places=3,
                msg=label,
            )
            self.assertGreaterEqual(
                evidence["removed_um2"][label]
                - evidence["untrimmed"]["window_under_dummy_um2"][label],
                0,
                label,
            )
        for label, pct in evidence["trimmed"]["density_percent"].items():
            self.assertGreaterEqual(pct, 30.0, label)
            self.assertLessEqual(
                pct, evidence["untrimmed"]["density_percent"][label], label
            )
        self.assertEqual(
            evidence["trimmed"]["density_percent"]["Metal2"],
            evidence["untrimmed"]["density_percent"]["Metal2"],
        )
        pre_trim = self.structures["bank"]["fill"]["density_percent"]
        for label, struct_key in (
            ("Metal1", "Metal1"),
            ("Metal2", "Metal2"),
            ("Metal3", "Metal3"),
            ("Metal4", "Metal4"),
            ("Metal5", "MetalTop"),
        ):
            self.assertAlmostEqual(
                pre_trim[struct_key],
                evidence["untrimmed"]["density_percent"][label],
                places=2,
                msg=label,
            )

        cell_extent = db.Box(*self.structures["cell_extent_nm"])
        for name, cell in self.record["cells"].items():
            with self.subTest(cell=name):
                cell_layout = db.Layout()
                cell_layout.read(str(FAMILY / f"{name}.gds"))
                cell_dummy = landing.dummy_regions(cell_layout, cell_layout.top_cell())
                cell_boxes = [
                    db.Box(*self.structures["cells"][name]["pins"][t]["box_nm"])
                    for t in TERMINALS
                ]
                cell_hits, _ = landing.covered(cell_boxes, cell_dummy)
                self.assertEqual(cell_hits, 0)
                cell_window = landing.window(cell_boxes, cell_extent, tracks)
                for label, region in cell_dummy.items():
                    self.assertEqual((cell_window & region).area(), 0, label)
                self.assertEqual(cell["landing"]["pins_with_dummy"], 0)
                self.assertGreaterEqual(
                    min(cell["landing"]["density_percent"].values()), 30.0
                )
                self.assertTrue(
                    all(
                        v == 0
                        for v in cell["landing"]["window_under_dummy_um2"].values()
                    )
                )


class ReportReplay(unittest.TestCase):
    """Issue #130: a replay writes every KLT report into scratch and nothing under
    HERE; --record copies the reports in byte for byte once every check passed."""

    REPORTS = (
        "drc-native-resmet_m2.json",
        "drc-curated-resmet_m2.json",
        "lvs-resmet_m2.json",
        "lvs-deck-control.json",
    )
    SCRATCH_ONLY = ("categories.txt", "resmet_m2.spice", "deck-control.gds")
    PDK = Path("/pdk-root-under-test/gf180mcuD")
    DECK_REPORT = "drc-native-resmet_m2.json"

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(FAMILY))
        spec = importlib.util.spec_from_file_location("meander_verify", FAMILY / "verify.py")
        cls.verify = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.verify)

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(FAMILY))
        sys.modules.pop("generate", None)

    def setUp(self):
        here, scratch = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
        for tmp in (here, scratch):
            self.addCleanup(tmp.cleanup)
        self.here, self.scratch = Path(here.name), Path(scratch.name)
        self.results = {"cells": {}, "bank": {}, "deck_control": {}, "sha256": {}, "pdk": {}}
        (self.here / "verification.json").write_text(
            json.dumps(self.results, indent=2, sort_keys=True) + "\n"
        )
        for name in self.REPORTS:
            (self.scratch / name).write_text(f'{{"fresh": "{name}"}}\n')
            (self.here / name).write_text('{"committed": true}\n')
        for name in self.SCRATCH_ONLY:
            (self.scratch / name).write_text("scratch only\n")
        patcher = mock.patch.object(self.verify, "HERE", self.here)
        patcher.start()
        self.addCleanup(patcher.stop)

    def committed(self):
        """Every file under HERE by name and bytes, which a replay must leave as it found it."""
        return {p.name: p.read_bytes() for p in self.here.iterdir()}

    def test_faithful_replay_writes_nothing_under_here(self):
        before = self.committed()
        self.verify.publish(self.results, self.scratch, record=False, pdk=self.PDK)
        self.assertEqual(self.committed(), before)

    def test_drifted_replay_fails_and_still_writes_nothing(self):
        before = self.committed()
        with self.assertRaises(ValueError):
            self.verify.publish(
                {**self.results, "drift": 1}, self.scratch, record=False, pdk=self.PDK
            )
        self.assertEqual(self.committed(), before)

    def test_record_copies_every_report_byte_for_byte_and_nothing_else(self):
        self.verify.publish(self.results, self.scratch, record=True, pdk=self.PDK)
        after = self.committed()
        for name in self.REPORTS:
            self.assertEqual(after[name], (self.scratch / name).read_bytes(), name)
        self.assertEqual(
            after["verification.json"],
            (json.dumps(self.results, indent=2, sort_keys=True) + "\n").encode(),
        )
        self.assertEqual(set(after), {*self.REPORTS, "verification.json"})

    def test_record_spells_a_deck_bearing_report_on_its_way_in(self):
        """Issue #194: klt writes the deck it ran as a host path; the committed copy
        names it under $PDK_ROOT, whatever path the PDK was passed."""
        deck = f"{self.PDK}/libs.tech/klayout/tech/drc/gf180mcu.drc"
        (self.scratch / self.DECK_REPORT).write_text(
            json.dumps({"deck": deck, "status": "clean"}, indent=2) + "\n"
        )
        self.verify.publish(self.results, self.scratch, record=True, pdk=self.PDK)
        recorded = json.loads((self.here / self.DECK_REPORT).read_text())
        self.assertEqual(
            recorded,
            {"deck": "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc",
             "status": "clean"},
        )
        self.assertNotIn(str(self.PDK.parent), (self.here / self.DECK_REPORT).read_text())

    def test_drc_addresses_both_reports_in_scratch(self):
        rules = [f"RULE.{i}" for i in range(self.verify.CATEGORIES)]
        categories = self.scratch / "categories.txt"
        categories.write_text("\n".join(rules) + "\n")
        native = {
            "status": "clean",
            "violation_count": 0,
            "coverage": {"rules_checked": rules},
            "provenance": {"deck": "gf180mcu.drc"},
        }
        with mock.patch.object(
            self.verify, "run", side_effect=[native, {"status": "clean", "rule_counts": {}}]
        ) as run:
            self.verify.drc("resmet_m2", Path("/pdk-root-under-test"), categories, self.scratch)
        self.assertEqual(
            [call.args[0][call.args[0].index("-o") + 1] for call in run.call_args_list],
            [
                str(self.scratch / "drc-native-resmet_m2.json"),
                str(self.scratch / "drc-curated-resmet_m2.json"),
            ],
        )

    def test_record_omits_only_the_native_drc_console_log(self):
        name = "drc-native-resmet_m2.json"
        evidence = {
            "status": "clean",
            "violation_count": 0,
            "coverage": {"rules_checked": ["DM1.2b"]},
            "provenance": {"deck": {"name": "gf180mcu.drc"}},
        }
        expected = (json.dumps(evidence, indent=2) + "\n").encode()
        for log in ("08:07:17 Memory Usage (424752K)", "08:10:07 Memory Usage (426368K)"):
            report = evidence | {"deck_output": {"stdout": log, "line_count": 1, "truncated": False}}
            (self.scratch / name).write_text(json.dumps(report, indent=2) + "\n")
            self.verify.publish(self.results, self.scratch, record=True, pdk=self.PDK)
            self.assertEqual((self.here / name).read_bytes(), expected)


class ReportPaths(unittest.TestCase):
    """Issue #145: the runset engine records its two input paths verbatim, so a
    recorded report named the worktree and the tempdir of whoever recorded it.
    --record spells a committed input relative to the repository root and a
    scratch-built one by its bare name, and changes nothing else in the report."""

    LEAVES = ("layout", "reference")
    PDK = Path("/pdk-root-under-test/gf180mcuD")

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(FAMILY))
        spec = importlib.util.spec_from_file_location("meander_verify", FAMILY / "verify.py")
        cls.verify = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.verify)

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(FAMILY))
        sys.modules.pop("generate", None)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "repo"
        self.here, self.scratch = root / "design" / "meanders", Path(tmp.name) / "scratch"
        for path in (self.here, self.scratch):
            path.mkdir(parents=True)
        patcher = mock.patch.object(self.verify, "HERE", self.here)
        patcher.start()
        self.addCleanup(patcher.stop)

    def normalise(self, path):
        return self.verify.normalise(path, self.scratch, self.PDK)

    def report(self, layout, reference, **rest):
        """A runset-engine report as klt writes it into scratch, its inputs verbatim."""
        path = self.scratch / "lvs-probe.json"
        report = {"engine": "klayout-runset", "layout": layout, "reference": reference} | rest
        path.write_text(json.dumps(report, indent=2) + "\n")
        return path

    def recorded(self, path):
        return json.loads(self.normalise(path))

    def test_committed_inputs_are_spelled_relative_to_the_repository_root(self):
        committed = self.here / "resmet_m2.gds"
        built = self.scratch / "resmet_m2.spice"
        rest = {
            "status": "match",
            "counts": {"nets": {"layout": 1, "reference": 1, "matched": 1}},
            "deck_file": "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/lvs/gf180mcu.lvs",
        }
        path = self.report(
            str(committed),
            str(built),
            **{**rest, "deck_file": f"{self.PDK}/libs.tech/klayout/tech/lvs/gf180mcu.lvs"},
        )
        self.assertEqual(
            self.recorded(path),
            rest
            | {
                "engine": "klayout-runset",
                "layout": "design/meanders/resmet_m2.gds",
                "reference": "resmet_m2.spice",
            },
        )

    def test_scratch_built_inputs_are_spelled_by_their_bare_name(self):
        """The fault controls and the deck control build both streams in scratch."""
        rest = {"status": "mismatch", "mismatch_count": 1}
        path = self.report(
            str(self.scratch / "bank-open-meander.gds"),
            str(self.scratch / "deck-control.spice"),
            **rest,
        )
        self.assertEqual(
            self.recorded(path),
            rest
            | {
                "engine": "klayout-runset",
                "layout": "bank-open-meander.gds",
                "reference": "deck-control.spice",
            },
        )

    def test_recorded_reports_carry_no_worktree_or_tempdir_path(self):
        path = self.report(
            str(self.here / "meander_via_bank.gds"), str(self.here / "meander_via_bank.spice")
        )
        recorded = self.recorded(path)
        for leaf in self.LEAVES:
            value = recorded[leaf]
            self.assertFalse(value.startswith("/"), leaf)
            self.assertNotIn(str(self.here), value, leaf)
            self.assertNotIn(str(self.scratch), value, leaf)

    def test_every_other_key_and_byte_is_left_as_klt_wrote_it(self):
        rest = {
            "schema_version": 1,
            "net_correspondence": [{"layout": "F1_465|F1_465", "reference": "F1_465", "pin": True}],
            "mismatches": [],
        }
        committed, built = str(self.here / "resmet_m2.gds"), str(self.scratch / "resmet_m2.spice")
        path = self.report(committed, built, **rest)
        fresh = path.read_bytes()
        for was, now in {
            json.dumps(committed).encode(): b'"design/meanders/resmet_m2.gds"',
            json.dumps(built).encode(): b'"resmet_m2.spice"',
        }.items():
            fresh = fresh.replace(was, now)
        self.assertEqual(self.normalise(path), fresh)

    def test_a_report_without_input_paths_is_returned_byte_for_byte(self):
        """A DRC report and the curated deck's scoped objects carry no path to spell."""
        for name, report in (
            (
                "drc-native-resmet_m2.json",
                {"status": "clean", "violation_count": 0, "file": "resmet_m2.gds"},
            ),
            (
                "lvs-resmet_m5-curated.json",
                {
                    "engine": "klayout",
                    "layout": {"path": "design/meanders/resmet_m5.gds", "scope": "repo"},
                    "reference": {"path": None, "scope": "external"},
                    "status": "match",
                },
            ),
        ):
            with self.subTest(report=name):
                path = self.scratch / name
                path.write_text(json.dumps(report, indent=2) + "\n")
                self.assertEqual(self.normalise(path), path.read_bytes())

    def test_a_report_without_input_paths_is_copied_however_klt_wrote_it(self):
        """Only the re-serialisation leans on klt's format; a verbatim copy does not."""
        path = self.scratch / "drc-native-resmet_m2.json"
        path.write_bytes(b'{\n    "status": "clean",\n    "violation_count": 0\n}\n')
        self.assertEqual(self.normalise(path), path.read_bytes())

    def test_a_report_klt_wrote_otherwise_than_json_dumps_is_refused(self):
        """Every other byte survives the re-serialisation only while klt writes the way
        json.dumps(indent=2) does; a report it wrote any other way must fail loud rather
        than be rewritten wholesale. The fixtures are written by hand, not with that
        call, or they could not differ from it."""
        committed, built = str(self.here / "resmet_m2.gds"), str(self.scratch / "resmet_m2.spice")
        head = f'{{\n  "layout": "{committed}",\n  "reference": "{built}"'
        wide = f'{{\n    "layout": "{committed}",\n    "reference": "{built}"\n}}\n'
        for written, raw in (
            ("four-space indent", wide),
            ("a float spelled 1e-9", head + ',\n  "ratio": 1e-9\n}\n'),
            ("a name left as UTF-8", head + ',\n  "name": "caf\u00e9"\n}\n'),
        ):
            with self.subTest(written=written):
                path = self.scratch / "lvs-probe.json"
                path.write_bytes(raw.encode())
                with self.assertRaisesRegex(ValueError, "json.dumps"):
                    self.normalise(path)

    def test_a_report_klt_wrote_with_sorted_keys_is_still_respelled(self):
        """json.loads keeps the key order it read, so re-serialising a sorted report keeps
        every other byte: only a report whose bytes would actually change is refused."""
        committed, built = str(self.here / "resmet_m2.gds"), str(self.scratch / "resmet_m2.spice")
        path = self.scratch / "lvs-probe.json"
        report = {"reference": built, "layout": committed, "status": "match"}
        path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        fresh = path.read_bytes()
        for was, now in {
            json.dumps(committed).encode(): b'"design/meanders/resmet_m2.gds"',
            json.dumps(built).encode(): b'"resmet_m2.spice"',
        }.items():
            fresh = fresh.replace(was, now)
        self.assertEqual(self.normalise(path), fresh)

    def test_an_input_outside_the_repository_and_scratch_is_refused(self):
        path = self.report("/elsewhere/resmet_m2.gds", str(self.scratch / "resmet_m2.spice"))
        with self.assertRaises(ValueError):
            self.normalise(path)


class DeckPaths(unittest.TestCase):
    """Issue #194: klt writes the deck it ran as the file's host path whenever the PDK
    is passed, so the record named the PDK's mount point. --record spells a deck
    under the PDK as $PDK_ROOT/<variant>/..., klt's own token for the install root,
    wherever that PDK sits; a deck named without a path is kept as klt wrote it and
    a deck on any other path is refused."""

    PDK = Path("/pdk-root-under-test/gf180mcuD")
    DRC = "libs.tech/klayout/tech/drc/gf180mcu.drc"
    LVS = "libs.tech/klayout/tech/lvs/gf180mcu.lvs"

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(FAMILY))
        spec = importlib.util.spec_from_file_location("meander_verify", FAMILY / "verify.py")
        cls.verify = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.verify)

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(FAMILY))
        sys.modules.pop("generate", None)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "repo"
        self.here, self.scratch = root / "design" / "meanders", Path(tmp.name) / "scratch"
        for path in (self.here, self.scratch):
            path.mkdir(parents=True)
        patcher = mock.patch.object(self.verify, "HERE", self.here)
        patcher.start()
        self.addCleanup(patcher.stop)

    def native_drc(self, pdk, **rest):
        """A native-deck DRC report as klt writes it with the PDK passed: the deck at
        the top level and again under native_deck; the provenance block's deck is an
        object, not a path."""
        report = {
            "schema_version": 3,
            "file": {"path": "design/meanders/resmet_m2.gds", "scope": "repo"},
            "deck": f"{pdk}/{self.DRC}",
            "status": "clean",
            "provenance": {
                "pdk": {"source": "--pdk-root flag"},
                "deck": {"name": "gf180mcu.drc", "released": False},
            },
            "native_deck": {"kind": "pdk_main_script", "deck_file": f"{pdk}/{self.DRC}"},
        } | rest
        path = self.scratch / "drc-native-resmet_m2.json"
        path.write_text(json.dumps(report, indent=2) + "\n")
        return path

    def runset_lvs(self, pdk, **rest):
        """A runset-engine LVS report: the deck at the top level and under
        provenance.runset, beside the two input paths #145 already spells."""
        report = {
            "engine": "klayout-runset",
            "layout": str(self.here / "resmet_m2.gds"),
            "reference": str(self.scratch / "resmet_m2.spice"),
            "deck_file": f"{pdk}/{self.LVS}",
            "status": "match",
            "provenance": {
                "deck": {"name": "gf180mcu.lvs"},
                "runset": {"deck_file": f"{pdk}/{self.LVS}", "exit_status": 0},
            },
        } | rest
        path = self.scratch / "lvs-resmet_m2.json"
        path.write_text(json.dumps(report, indent=2) + "\n")
        return path

    def normalise(self, path, pdk=PDK):
        return self.verify.normalise(path, self.scratch, pdk)

    def test_native_drc_deck_leaves_are_spelled_under_the_pdk_root(self):
        recorded = json.loads(self.normalise(self.native_drc(self.PDK)))
        spelled = f"$PDK_ROOT/gf180mcuD/{self.DRC}"
        self.assertEqual(recorded["deck"], spelled)
        self.assertEqual(recorded["native_deck"], {"kind": "pdk_main_script", "deck_file": spelled})
        self.assertEqual(
            recorded["provenance"]["deck"], {"name": "gf180mcu.drc", "released": False}
        )
        self.assertEqual(
            recorded["file"], {"path": "design/meanders/resmet_m2.gds", "scope": "repo"}
        )

    def test_runset_lvs_deck_leaves_are_spelled_under_the_pdk_root(self):
        recorded = json.loads(self.normalise(self.runset_lvs(self.PDK)))
        spelled = f"$PDK_ROOT/gf180mcuD/{self.LVS}"
        self.assertEqual(recorded["deck_file"], spelled)
        self.assertEqual(recorded["provenance"]["runset"], {"deck_file": spelled, "exit_status": 0})
        self.assertEqual(recorded["provenance"]["deck"], {"name": "gf180mcu.lvs"})
        self.assertEqual(
            (recorded["layout"], recorded["reference"]),
            ("design/meanders/resmet_m2.gds", "resmet_m2.spice"),
        )

    def test_the_pdk_may_sit_at_any_absolute_path(self):
        """The record's own failure: a run with the PDK at /home/ubuntu/.ciel and one
        with it at /Users/someone/.ciel must commit the same bytes."""
        elsewhere = Path("/Users/someone/.ciel/gf180mcuD")
        for write in (self.native_drc, self.runset_lvs):
            with self.subTest(report=write.__name__):
                committed = self.normalise(write(self.PDK), self.PDK)
                self.assertEqual(self.normalise(write(elsewhere), elsewhere), committed)
                self.assertIn(b"$PDK_ROOT/gf180mcuD/", committed)
                self.assertNotIn(b"/.ciel/", committed)

    def test_every_other_byte_is_left_as_klt_wrote_it(self):
        path = self.native_drc(self.PDK)
        host = json.dumps(f"{self.PDK}/{self.DRC}").encode()
        stable = json.dumps(f"$PDK_ROOT/gf180mcuD/{self.DRC}").encode()
        self.assertEqual(path.read_bytes().count(host), 2)
        self.assertEqual(self.normalise(path), path.read_bytes().replace(host, stable))

    def test_a_deck_named_without_a_path_is_left_as_klt_wrote_it(self):
        """The curated deck is recorded by name on both engines, so those ten reports
        have nothing to spell and are copied as klt wrote them, format and all."""
        for name, report in (
            (
                "drc-curated-resmet_m2.json",
                {
                    "file": {"path": "design/meanders/resmet_m2.gds", "scope": "repo"},
                    "deck": "gf180mcu",
                    "provenance": {"deck": {"name": "gf180mcu.drc"}},
                },
            ),
            (
                "lvs-resmet_m5-curated.json",
                {
                    "engine": "klayout",
                    "layout": {"path": "design/meanders/resmet_m5.gds", "scope": "repo"},
                    "reference": {"path": None, "scope": "external"},
                    "reference_conversion": {"deck": "gf180mcu"},
                    "provenance": {"deck": {"name": "gf180mcu.lvs"}},
                },
            ),
        ):
            with self.subTest(report=name):
                path = self.scratch / name
                path.write_text(json.dumps(report, indent=4) + "\n")
                self.assertEqual(self.normalise(path), path.read_bytes())

    def test_a_deck_bearing_report_klt_wrote_otherwise_than_json_dumps_is_refused(self):
        """The round-trip guard covers the deck leaves too. A DRC report has no input
        path to spell, so before the deck leaves it never went through the guard."""
        path = self.native_drc(self.PDK)
        path.write_text(json.dumps(json.loads(path.read_text()), indent=4) + "\n")
        with self.assertRaisesRegex(ValueError, "json.dumps"):
            self.normalise(path)

    def test_a_deck_outside_the_pdk_is_refused(self):
        """A deck klt found anywhere but under the PDK verify.py was given is not this
        record's to spell, and keeping its host path would leak it."""
        for deck in (f"/elsewhere/{self.DRC}", f"{self.PDK.parent}/{self.LVS}"):
            with self.subTest(deck=deck):
                path = self.native_drc(self.PDK, deck=deck)
                with self.assertRaisesRegex(ValueError, "deck"):
                    self.normalise(path)


class Regeneration(unittest.TestCase):
    """Issue #194: the streams regenerate byte for byte on Linux only; on macOS arm64
    they are the same size and geometrically equal but differ in bytes, so the error
    that stops the replay before any check names the stream and says so."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(FAMILY))
        spec = importlib.util.spec_from_file_location("meander_verify", FAMILY / "verify.py")
        cls.verify = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.verify)

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(FAMILY))
        sys.modules.pop("generate", None)

    def test_a_stream_that_differs_names_itself_and_the_platform_limit(self):
        builds = []

        def generate(out, trim=True):
            (out / "meander_via_bank.gds").write_bytes(f"build {len(builds)}".encode())
            builds.append(out)

        argv = ["verify.py", "--pdk", "/pdk-root-under-test/gf180mcuD"]
        with mock.patch.object(self.verify.generate, "generate", side_effect=generate):
            with mock.patch.object(sys, "argv", argv):
                with self.assertRaisesRegex(ValueError, r"meander_via_bank\.gds.*Linux only"):
                    self.verify.main()
