import importlib.util
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

from layout.records import sha256_file as sha

ROOT = Path(__file__).resolve().parents[1]
DIODES = ROOT / "design/diodes"
MAP = ROOT / "spec/structure-map.md"
BUILT = {
    445: "diode_nd2ps_06v0",
    446: "diode_pd2nw_06v0",
    450: "diode_nd2ps_06v0",
    451: "diode_pd2nw_06v0",
}
DROPPED = "Dropped — no matching threshold-implant option for this structure in GF180D."
CELL_OUTLINE = [0, 0, 235480, 99120]
BANK_OUTLINE = [0, 0, 240480, 426480]
PLACEMENTS = {"445": [0, 0], "446": [0, 109120], "450": [0, 218240], "451": [0, 327360]}
TERMINALS = ["VSS", "C445", "A446", "C446", "C450", "A451", "C451"]
STREAMS = ("445", "446", "450", "451", "bank")
GENERATOR_SPEC = importlib.util.spec_from_file_location(
    "diode_generate", DIODES / "generate.py"
)
HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None


def fill_totals(stream):
    receipt = json.loads((DIODES / f"area_diode_{stream}.fill.json").read_text())
    return {row["name"]: (row["total_pct"], row["rule"]) for row in receipt["layers"]}


def map_rows():
    rows = {}
    for line in MAP.read_text().splitlines():
        match = re.match(r"^\| (4[45]\d) \| AreaDiodes!([^|]+)\|", line)
        if match:
            rows[int(match.group(1))] = [
                cell.strip() for cell in line.strip("|").split("|")
            ]
    return rows


def terminal_of(pin):
    if "_" not in pin:
        return pin
    code = int(pin.split("_")[1])
    anode = "VSS" if BUILT[code] == "diode_nd2ps_06v0" else f"A{code}"
    return anode if pin.startswith("F1") else f"C{code}"


class AreaDiodes(unittest.TestCase):
    def setUp(self):
        self.record = json.loads((DIODES / "verification.json").read_text())
        self.rows = map_rows()

    def test_per_code_table_matches_the_map(self):
        codes = self.record["codes"]
        self.assertEqual(sorted(map(int, codes)), list(range(445, 452)))
        self.assertEqual({int(c) for c, s in codes.items() if s == "built"}, set(BUILT))
        self.assertEqual(
            {int(c) for c, s in codes.items() if s == DROPPED}, {447, 448, 449}
        )
        readme = (DIODES / "README.md").read_text()
        for code, row in self.rows.items():
            with self.subTest(code=code):
                self.assertEqual(row[1], f"AreaDiodes!B{3 + 10 * (code - 445)}")
                if code in BUILT:
                    self.assertIn(BUILT[code], row[6])
                    self.assertIn("five parallel 40 × 40 junctions", row[6])
                    self.assertEqual(row[5], "1=C1 2=A1")
                    self.assertRegex(
                        readme,
                        rf"(?m)^\| {code} \| AreaDiodes!B\d+ \| AreaDiode\d \| [^|]+ \| {BUILT[code]},"
                        r" five parallel 40 × 40 junctions \| Built \|$",
                    )
                else:
                    self.assertTrue(row[6].startswith("Dropped"))
                    self.assertRegex(
                        readme,
                        rf"(?m)^\| {code} \| AreaDiodes!B\d+ \| AreaDiode\d \| [^|]+ \| — \| Dropped: [^|]+ \|$",
                    )
        self.assertNotRegex(readme, r"\|\s*Cut\s*\|")

    def test_specimen_evidence_names_the_shipped_views(self):
        cells = self.record["cells"]
        self.assertEqual(sorted(cells), sorted(map(str, BUILT)))
        for code, model in BUILT.items():
            evidence = cells[str(code)]
            with self.subTest(code=code):
                for extension, key in (
                    ("gds", "gds_sha256"),
                    ("spice", "reference_sha256"),
                    ("fill.json", "fill_sha256"),
                ):
                    self.assertEqual(
                        sha(DIODES / f"area_diode_{code}.{extension}"), evidence[key]
                    )
                self.assertEqual(evidence["outline_nm"], CELL_OUTLINE)
                self.assertEqual(evidence["area_um2"], 23340.7776)
                junction = evidence["junction"]
                self.assertEqual(
                    (
                        junction["class"],
                        junction["count"],
                        junction["area_um2"],
                        junction["perimeter_um"],
                    ),
                    (model, 5, 1600.0, 160.0),
                )
                self.assertEqual(
                    (junction["total_area_um2"], junction["total_perimeter_um"]),
                    (8000.0, 800.0),
                )
                pins = sorted(evidence["pins"])
                self.assertEqual(
                    pins,
                    sorted(
                        ["VSS", f"C{code}"]
                        if model == "diode_nd2ps_06v0"
                        else [f"A{code}", f"C{code}", "VSS"]
                    ),
                )
                for name, pin in evidence["pins"].items():
                    self.assertEqual(
                        (pin["layer"], pin["x_nm"]),
                        (36, 500) if name == "VSS" else (36, 234980),
                    )
                    self.assertTrue(0 <= pin["y_nm"] <= CELL_OUTLINE[3])
                for key, size in (
                    ("nets", len(pins)),
                    ("devices", 5),
                    ("pins", len(pins)),
                ):
                    self.assertEqual(set(evidence["lvs"][key].values()), {size})
                self.assertEqual(
                    (evidence["native"]["status"], evidence["native"]["violations"]),
                    ("clean", 0),
                )
                self.assertEqual(evidence["native"]["checked_categories"], 763)
                self.assertEqual(evidence["curated"]["rules"], {})
                self.assertGreaterEqual(evidence["density"]["Poly2"], 14)
                self.assertLessEqual(evidence["density"]["COMP"], 70)
                self.assertTrue(
                    all(
                        v >= 30
                        for k, v in evidence["density"].items()
                        if k.startswith("Metal")
                    )
                )
                self.assertGreaterEqual(evidence["density"]["COMP"], 25)
                fill = json.loads((DIODES / f"area_diode_{code}.fill.json").read_text())
                self.assertTrue(fill["all_pass"])
                self.assertTrue(all(row["pass"] for row in fill["layers"]))
                reference = (DIODES / f"area_diode_{code}.spice").read_text()
                self.assertIn(f".subckt area_diode_{code} ", reference)
                self.assertEqual(reference.count(f"{model} A=1600P P=160U"), 5)
        # The duplicate-geometry pairs stay separate cells with their own labels.
        self.assertNotEqual(
            sha(DIODES / "area_diode_445.gds"), sha(DIODES / "area_diode_450.gds")
        )
        self.assertNotEqual(
            sha(DIODES / "area_diode_446.gds"), sha(DIODES / "area_diode_451.gds")
        )

    def test_bank_is_a_placeable_macro_with_named_terminals(self):
        bank = self.record["bank"]
        self.assertEqual(bank["outline_nm"], BANK_OUTLINE)
        self.assertEqual(bank["area_um2"], 102559.9104)
        self.assertEqual(bank["placements_nm"], PLACEMENTS)
        self.assertEqual(bank["terminals"], TERMINALS)
        self.assertEqual(
            bank["junctions"], {"diode_nd2ps_06v0": 10, "diode_pd2nw_06v0": 10}
        )
        for key, size in (("nets", 7), ("devices", 20), ("pins", 7)):
            self.assertEqual(set(bank["lvs"][key].values()), {size})
        for extension, key in (
            ("gds", "gds_sha256"),
            ("spice", "reference_sha256"),
            ("extracted.spice", "extracted_sha256"),
            ("fill.json", "fill_sha256"),
        ):
            self.assertEqual(sha(DIODES / f"area_diode_bank.{extension}"), bank[key])
        self.assertEqual(
            (
                bank["native"]["status"],
                bank["native"]["violations"],
                bank["native"]["checked_categories"],
            ),
            ("clean", 0, 763),
        )
        self.assertEqual(bank["native"]["klt"], "0.9.2")
        pins = bank["pins"]
        buses = sorted(p for p in pins if p != "VSS")
        self.assertEqual(bank["abstract_pins"], 9)
        self.assertEqual(len(buses), 8)
        for code in BUILT:
            for kind in ("F1", "F2"):
                self.assertIn(f"{kind}_{code}", buses)
        for name, pin in pins.items():
            on_rail = name in ("VSS", "F1_445", "F1_450")
            self.assertEqual(
                (pin["layer"], pin["x_nm"]), (36, 500) if on_rail else (36, 239980)
            )
            self.assertTrue(0 <= pin["y_nm"] <= BANK_OUTLINE[3])
            self.assertIn(name, bank["pin_nets"][terminal_of(name)])
        expected = {
            t: sorted([t, *[p for p in buses if terminal_of(p) == t]])
            for t in TERMINALS
        }
        self.assertEqual(bank["pin_nets"], expected)
        self.assertEqual(bank["pin_nets"]["VSS"], ["F1_445", "F1_450", "VSS"])
        # The selection bus interface gives the diode class one contact per terminal.
        interface = json.loads(
            (ROOT / "layout/selection/bus-interface.json").read_text()
        )
        self.assertEqual(interface["classes"]["diode"]["sense_contact"], "shared")
        for code in BUILT:
            self.assertEqual(
                interface["codes"][str(code)]["pins"][str(code)],
                sorted(f"F{k}_{code}" for k in (1, 2)),
            )
        socket = json.loads((DIODES / "area_diode_bank.socket.json").read_text())
        self.assertEqual(socket["schema"], "klt.socket/1")
        self.assertEqual([v * 1000 for v in socket["outline"].values()], BANK_OUTLINE)
        self.assertEqual(
            {
                p["name"]: (p["layer"], round(p["x"] * 1000), round(p["y"] * 1000))
                for p in socket["pins"]
            },
            {name: ([36, 10], pin["x_nm"], pin["y_nm"]) for name, pin in pins.items()},
        )
        for extension, key in (("socket.json", "socket_sha256"), ("lef", "lef_sha256")):
            self.assertEqual(sha(DIODES / f"area_diode_bank.{extension}"), bank[key])
        abstract = (DIODES / "area_diode_bank.lef").read_text()
        self.assertEqual(abstract.count("\n  PIN "), 9)
        self.assertIn("\n  PIN F1_446\n", abstract)
        self.assertNotIn("S1_", abstract)
        request = json.loads((DIODES / "lvs.json").read_text())
        self.assertEqual(request["layout"]["declared_pins"], TERMINALS)
        self.assertEqual(
            (request["layout"]["file"], request["reference"]["netlist"]),
            ("area_diode_bank.gds", "area_diode_bank.spice"),
        )
        report = json.loads((DIODES / "lvs.report.json").read_text())
        self.assertEqual(report["status"], "match")
        self.assertEqual(report["counts"], bank["lvs"])
        extracted = json.loads((DIODES / "extract.report.json").read_text())
        self.assertEqual(len(extracted["devices"]), 20)
        self.assertTrue(
            all(
                d["params"] == {"area_um2": 1600.0, "perimeter_um": 160.0}
                for d in extracted["devices"]
            )
        )
        netlist = (DIODES / "area_diode_bank.extracted.spice").read_text()
        self.assertEqual((netlist.count("A=1600P"), netlist.count("P=160U")), (20, 20))
        self.assertIn(
            "D$1 F1_445|F1_450|VSS C445|F2_445 diode_nd2ps_06v0 A=1600P",
            netlist,
        )
        reference = (DIODES / "area_diode_bank.spice").read_text()
        self.assertIn(
            ".subckt area_diode_bank VSS C445 A446 C446 C450 A451 C451\n", reference
        )
        self.assertEqual(reference.count("\nX"), 4)
        for code in BUILT:
            self.assertIn(
                f".subckt area_diode_{code} VSS C{code}\n"
                if BUILT[code] == "diode_nd2ps_06v0"
                else f".subckt area_diode_{code} A{code} C{code} VSS\n",
                reference,
            )

    def test_cut_and_severed_controls(self):
        cuts = self.record["cut_controls"]
        self.assertEqual(sorted(cuts), sorted(map(str, BUILT)))
        for code, control in cuts.items():
            nets = 6 if BUILT[int(code)] == "diode_nd2ps_06v0" else 5
            self.assertEqual(control["outline_nm"], [0, 0, 240480, 317360])
            for key, size in (("nets", nets), ("devices", 15), ("pins", nets)):
                self.assertEqual(set(control["lvs"][key].values()), {size})
            self.assertEqual(
                (control["native"]["status"], control["native"]["checked_categories"]),
                ("clean", 763),
            )
            self.assertEqual(control["curated"]["rules"], {})
        severed = self.record["severed_cathode_lvs"]
        self.assertEqual(
            (severed["nets"]["layout"], severed["nets"]["reference"]), (8, 7)
        )
        self.assertEqual(severed["devices"]["matched"], 19)

    def test_readme_fill_percentages_match_the_receipts(self):
        totals = {stream: fill_totals(stream) for stream in STREAMS}
        specimens = [totals[stream] for stream in STREAMS[:-1]]
        for layer in ("COMP", "Poly2"):
            self.assertEqual(len({f"{s[layer][0]:.1f}" for s in specimens}), 1, layer)
        metals = [
            (value, layer, rule)
            for stream in totals.values()
            for layer, (value, rule) in stream.items()
            if layer.startswith("Metal")
        ]
        low, high = min(metals, key=lambda m: m[0]), max(metals, key=lambda m: m[0])
        bank = totals["bank"]
        readme = (DIODES / "README.md").read_text()
        sentence = re.search(
            r"The fill meets every global bound with margin: (.+? %)\.", readme
        )
        self.assertIsNotNone(sentence)
        self.assertEqual(
            sentence.group(1),
            f"COMP {specimens[0]['COMP'][0]:.1f} % and Poly2 {specimens[0]['Poly2'][0]:.1f} %"
            f" per specimen, {bank['COMP'][0]:.1f} % and {bank['Poly2'][0]:.1f} % in the bank,"
            f" and every metal between {low[0]:.1f} % ({low[1]}, {low[2]}) and {high[0]:.1f} %",
        )


@unittest.skipUnless(HAS_KLAYOUT, "design/diodes/verify.py imports klayout.db")
class EnvelopeReplay(unittest.TestCase):
    """verify.py writes the LVS request and three KLT reports only under --record; a replay compares each."""

    ENVELOPES = ("lvs.json", "lvs.report.json", "extract.report.json", "drc-native.json")
    PDK = Path("/pdk-root-under-test")

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(DIODES))
        spec = importlib.util.spec_from_file_location("diode_verify", DIODES / "verify.py")
        cls.verify = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.verify)

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(DIODES))
        sys.modules.pop("generate", None)

    def setUp(self):
        here, scratch = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
        for tmp in (here, scratch):
            self.addCleanup(tmp.cleanup)
        self.here, self.scratch = Path(here.name), Path(scratch.name)
        for name in self.ENVELOPES:
            shutil.copy(DIODES / name, self.here / name)
        for target, value in (("HERE", self.here), ("PDK_ROOT", self.PDK), ("RECORD", False)):
            patcher = mock.patch.object(self.verify, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def committed(self):
        """Every file under HERE by name and text, which a replay must leave exactly as it found it."""
        return {p.name: p.read_text() for p in self.here.iterdir()}

    def replayed(self, altered=()):
        """Render the envelopes as verify.py does from the committed content, with the given fields changed."""
        envelopes = {}
        for name in self.ENVELOPES:
            report = json.loads((self.here / name).read_text())
            for _, keys, value in [a for a in altered if a[0] == name]:
                node = report
                for key in keys[:-1]:
                    node = node[key]
                node[keys[-1]] = value
            envelopes[name] = self.verify.envelope(report)
        return envelopes

    def test_lvs_json_is_the_request_the_bank_lvs_sent(self):
        """The committed request is the one lvs() hands klt, its two streams spelled as committed."""
        sent = {}

        def run(args, *, request, codes, cwd, env):
            sent.update(request=request, codes=codes, cwd=cwd, env=env)
            return {"net_correspondence": []}

        gds, reference = (
            self.here / "area_diode_bank.gds",
            self.here / "area_diode_bank.spice",
        )
        with mock.patch.object(self.verify, "run", run):
            _, _, request = self.verify.lvs(
                gds, "area_diode_bank", reference, TERMINALS, self.verify.CLASSES
            )
        self.assertEqual(request, sent["request"])
        self.assertEqual((sent["cwd"], sent["env"]), (self.verify.HERE, self.verify.PDK_ENV))
        self.assertEqual(sent["request"]["layout"]["file"], str(gds))
        rendered = self.verify.envelope(self.verify.relative(sent["request"]))
        self.assertEqual(rendered, (DIODES / "lvs.json").read_text())

    def test_a_stream_outside_this_directory_is_not_rendered_relative(self):
        """A scratch stream, such as the severed strap, cannot be spelled into the evidence."""
        sent = {
            "layout": {"file": str(self.scratch / "severed.gds")},
            "reference": {"netlist": str(self.here / "area_diode_bank.spice")},
        }
        with self.assertRaises(ValueError):
            self.verify.relative(sent)

    def test_severed_strap_still_reads_its_mismatch_from_lvs(self):
        """The control that expects exit 3 still gets its report from lvs()."""
        shutil.copy(DIODES / "area_diode_bank.gds", self.here / "area_diode_bank.gds")
        seen = {}

        def run(args, *, request, codes, cwd, env):
            seen["codes"] = codes
            return {
                "net_correspondence": [],
                "status": "mismatch",
                "counts": {"nets": {"layout": 8, "reference": 7}},
            }

        with mock.patch.object(self.verify, "run", run):
            counts = self.verify.severed_strap(self.scratch, TERMINALS)
        self.assertEqual(seen["codes"], (3,))
        nets = counts["nets"]
        self.assertEqual((nets["layout"], nets["reference"]), (8, 7))

    def test_envelope_records_the_pdk_root_as_a_placeholder(self):
        report = {"deck": f"{self.PDK}/gf180mcuD/tech/gf180mcu.drc"}
        self.assertEqual(
            self.verify.envelope(report),
            '{\n  "deck": "$PDK_ROOT/gf180mcuD/tech/gf180mcu.drc"\n}\n',
        )

    def test_faithful_replay_regenerates_into_scratch_and_leaves_the_record_alone(self):
        committed = self.committed()
        envelopes = self.replayed()
        # The two envelopes without volatile fields render byte for byte as committed.
        for name in ("lvs.json", "lvs.report.json"):
            self.assertEqual(envelopes[name], committed[name])
        # The other two carry volatile fields; the render drops those and nothing else.
        volatile = {
            "extract.report.json": ("timing", "ambiguous_sources"),
            "drc-native.json": ("ambiguous_sources",),
        }
        for name, fields in volatile.items():
            fresh, recorded = json.loads(envelopes[name]), json.loads(committed[name])
            if "timing" in fields:
                recorded.pop("timing", None)
            recorded["provenance"]["pdk"].pop("ambiguous_sources", None)
            self.assertEqual(fresh, recorded)
        self.verify.store_envelopes(envelopes, self.scratch)
        self.assertEqual(self.committed(), committed)
        self.assertEqual(
            {p.name: p.read_text() for p in self.scratch.iterdir()}, envelopes
        )

    def test_envelope_drops_the_volatile_fields(self):
        """The wall clock and the other PDK roots searched cannot reproduce; nothing else is dropped."""
        payload = {
            "status": "extracted",
            "timing": {"total_seconds": 1.413},
            "provenance": {
                "pdk": {"name": "gf180mcuD", "ambiguous_sources": ["search root: ~/.ciel"]},
                "klt_version": "0.9.2",
            },
            "devices": [{"params": {"area_um2": 1600.0}, "timing": "kept"}],
        }
        rendered = self.verify.envelope(payload)
        self.assertEqual(
            rendered,
            '{\n  "status": "extracted",\n  "provenance": {\n    "pdk": {\n      "name": "gf180mcuD"\n'
            '    },\n    "klt_version": "0.9.2"\n  },\n  "devices": [\n    {\n      "params": {\n'
            '        "area_um2": 1600.0\n      },\n      "timing": "kept"\n    }\n  ]\n}\n',
        )
        self.assertEqual(payload["timing"], {"total_seconds": 1.413})
        self.assertEqual(
            self.verify.envelope({"provenance": {"pdk": None, "klt_version": "0.9.2"}}),
            '{\n  "provenance": {\n    "pdk": null,\n    "klt_version": "0.9.2"\n  }\n}\n',
        )

    def test_volatile_fields_do_not_fail_the_replay(self):
        """A committed wall clock or PDK search list no fresh run could repeat is not a difference,
        whether the committed file still carries them or is already a rendered envelope."""
        envelopes = self.replayed()
        committed = json.loads((self.here / "extract.report.json").read_text())
        committed["timing"] = {"total_seconds": 0.001}
        committed["provenance"]["pdk"]["ambiguous_sources"] = ["search root: /elsewhere"]
        (self.here / "extract.report.json").write_text(json.dumps(committed, indent=2) + "\n")
        self.verify.store_envelopes(envelopes, self.scratch)

    def test_unreadable_envelope_fails_the_replay(self):
        envelopes = self.replayed()
        (self.here / "extract.report.json").write_text("{not json")
        with self.assertRaises(ValueError) as caught:
            self.verify.store_envelopes(envelopes, self.scratch)
        self.assertIn("extract.report.json", str(caught.exception))

    def test_altered_field_fails_the_replay_naming_every_file(self):
        """A field no other test binds, such as a provenance commit or a mismatch severity, fails the replay."""
        altered = (
            ("lvs.json", ("options", "anchor_top_level_pins"), False),
            ("lvs.report.json", ("mismatches", 0, "severity"), "error"),
            ("extract.report.json", ("provenance", "klt_git_commit"), "0" * 40),
            ("drc-native.json", ("provenance", "klt_git_commit"), "0" * 40),
        )
        committed = self.committed()
        self.assertNotEqual(self.replayed(altered), committed)
        with self.assertRaises(ValueError) as caught:
            self.verify.store_envelopes(self.replayed(altered), self.scratch)
        for name in self.ENVELOPES:
            self.assertIn(name, str(caught.exception))
        self.assertEqual(self.committed(), committed)

    def test_one_altered_envelope_is_named_alone(self):
        """A drift confined to one envelope names that file and no other."""
        name = "drc-native.json"
        envelopes = self.replayed(((name, ("provenance", "klt_git_commit"), "0" * 40),))
        with self.assertRaises(ValueError) as caught:
            self.verify.store_envelopes(envelopes, self.scratch)
        self.assertIn(name, str(caught.exception))
        for other in set(self.ENVELOPES) - {name}:
            self.assertNotIn(other, str(caught.exception))

    def test_missing_envelope_fails_the_replay(self):
        envelopes = self.replayed()
        (self.here / "drc-native.json").unlink()
        with self.assertRaises(ValueError) as caught:
            self.verify.store_envelopes(envelopes, self.scratch)
        self.assertIn("drc-native.json", str(caught.exception))

    def test_record_writes_every_envelope_with_the_pdk_root_normalised(self):
        host_spelled = f"{self.PDK}/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc"
        envelopes = self.replayed((("drc-native.json", ("deck",), host_spelled),))
        self.verify.RECORD = True
        self.verify.store_envelopes(envelopes, self.scratch)
        self.assertEqual(self.committed(), envelopes)
        published = self.committed()["drc-native.json"]
        self.assertIn(
            "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc", published
        )
        self.assertNotIn(str(self.PDK), published)


@unittest.skipUnless(HAS_KLAYOUT, "design/diodes/generate.py imports klayout.db")
class MapRows(unittest.TestCase):
    """specimens() without a PDK: the row split and the CLI-only cut contract."""

    @classmethod
    def setUpClass(cls):
        cls.generate = importlib.util.module_from_spec(GENERATOR_SPEC)
        GENERATOR_SPEC.loader.exec_module(cls.generate)

    def specimens(self, cut=(), cut_row=None):
        """Run specimens() against the committed map, or with row `cut_row` marked Cut."""
        text = MAP.read_text()
        if cut_row is not None:
            lines = []
            for line in text.splitlines(keepends=True):
                cells = line.split("|")
                if len(cells) == 9 and cells[1].strip() == str(cut_row):
                    cells[-2] = " Cut — test freeze cut "
                    line = "|".join(cells)
                lines.append(line)
            text = "".join(lines)
        with tempfile.TemporaryDirectory() as tmp:
            edited = Path(tmp) / "structure-map.md"
            edited.write_text(text)
            with mock.patch.object(self.generate, "MAP", edited):
                return self.generate.specimens(cut)

    def test_the_committed_map_splits_into_four_built_and_three_dropped(self):
        built, dropped = self.specimens()
        self.assertEqual(sorted(built), [445, 446, 450, 451])
        self.assertEqual(sorted(dropped), [447, 448, 449])
        self.assertEqual(sorted(self.specimens(cut=(445,))[0]), [445, 446, 450, 451])

    def test_a_cut_map_row_is_refused_and_the_cut_stays_on_the_cli(self):
        for cut in ((), (445,)):
            with (
                self.subTest(cut=cut),
                self.assertRaisesRegex(ValueError, r"CLI-only.*--cut 445"),
            ):
                self.specimens(cut=cut, cut_row=445)

    def test_an_unexpected_area_diode_row_outside_the_expected_codes_is_refused(self):
        line = next(l for l in MAP.read_text().splitlines() if l.startswith("| 452 |"))
        cells = line.split("|")
        cells[2], cells[3] = " AreaDiodes!B9 ", " AreaDiode9 "
        text = MAP.read_text().replace(line, "|".join(cells))
        with tempfile.TemporaryDirectory() as tmp:
            edited = Path(tmp) / "structure-map.md"
            edited.write_text(text)
            with (
                mock.patch.object(self.generate, "MAP", edited),
                self.assertRaisesRegex(ValueError, r"area-diode rows changed.*452"),
            ):
                self.generate.specimens()

    def test_cutting_every_code_is_refused(self):
        with self.assertRaisesRegex(ValueError, r"--cut removes every area diode"):
            self.specimens(cut=(445, 446, 450, 451))

    def test_built_and_dropped_diodes_require_each_source_field(self):
        text = MAP.read_text()
        with tempfile.TemporaryDirectory() as tmp:
            edited = Path(tmp) / "structure-map.md"
            with mock.patch.object(self.generate, "MAP", edited):
                for code in range(445, 452):
                    row = next(line for line in text.splitlines() if line.startswith(f"| {code} |"))
                    for column, field in enumerate(("device", "geometry", "terminals"), start=4):
                        with self.subTest(code=code, field=field):
                            cells = row.split("|")
                            cells[column] = " "
                            edited.write_text(text.replace(row, "|".join(cells)))
                            with self.assertRaisesRegex(ValueError, f"Map row {code} has no source {field}"):
                                self.generate.specimens()


if HAS_KLAYOUT:
    import klayout.db as db

    from layout.selection import landing

    PINS_PER_STREAM = {"445": 2, "446": 3, "450": 2, "451": 3, "bank": 9}

    def declared_pads(stream):
        """The committed stream, its top cell and the pad `klt lef-abstract` declares for each
        `36/10` label: the one top-level Metal2 box under it."""
        layout = db.Layout()
        layout.read(str(DIODES / f"area_diode_{stream}.gds"))
        top = layout.top_cell()
        metal = layout.layer(36, 0)
        pads = []
        for shape in top.shapes(layout.layer(36, 10)).each():
            if not shape.is_text():
                continue
            point = shape.text.trans.disp
            under = [s.box for s in top.shapes(metal).each() if s.box.contains(point)]
            if len(under) != 1:
                raise ValueError(f"{stream}: {shape.text.string} sits on {len(under)} pads")
            pads.append((shape.text.string, under[0]))
        return layout, top, pads


@unittest.skipUnless(HAS_KLAYOUT, "the landing measurement reads the streams with klayout.db")
class LandingWindow(unittest.TestCase):
    """Issue #148's measurement replayed on the committed streams without the PDK: dummy metal
    over every declared pin pad, the window grown around it, and the recorded before/after."""

    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((DIODES / "verification.json").read_text())

    def evidence(self, stream):
        return self.record["bank"] if stream == "bank" else self.record["cells"][stream]

    def bounds(self, stream):
        receipt = json.loads((DIODES / f"area_diode_{stream}.fill.json").read_text())
        return {row["name"]: row["bound"] for row in receipt["layers"]}

    def test_dummy_fill_leaves_every_pins_landing_window(self):
        for stream in STREAMS:
            with self.subTest(stream=stream):
                layout, top, pads = declared_pads(stream)
                self.assertEqual(len(pads), PINS_PER_STREAM[stream])
                boxes = [box for _, box in pads]
                dummy = landing.dummy_regions(layout, top)
                self.assertEqual(sorted(dummy), ["34/4", "42/4", "46/4", "81/4"])
                hits, _ = landing.covered(boxes, dummy)
                self.assertEqual(hits, 0)
                keepout = landing.window(boxes, top.bbox(), landing.tracks())
                self.assertFalse(any((keepout & region).area() for region in dummy.values()))

    def test_the_bank_abstract_declares_the_pad_each_window_was_cut_around(self):
        first = {}
        for name, box in declared_pads("bank")[2]:
            first.setdefault(name, box)
        self.assertEqual(first, landing.lef_pins(DIODES / "area_diode_bank.lef"))

    def test_the_record_carries_the_before_and_after(self):
        for stream in STREAMS:
            with self.subTest(stream=stream):
                evidence = self.evidence(stream)["landing"]
                pins = PINS_PER_STREAM[stream]
                self.assertEqual(
                    (evidence["pins"], evidence["layers"]),
                    (pins, [list(layer) for layer in landing.DUMMY_METALS]),
                )
                self.assertEqual(evidence["clearance_nm"], landing.clearance(landing.tracks()))
                self.assertEqual(
                    (evidence["untrimmed"]["pins_with_dummy"], evidence["trimmed"]["pins_with_dummy"]),
                    (pins, 0),
                )
                _, top, pads = declared_pads(stream)
                keepout = landing.window([box for _, box in pads], top.bbox(), landing.tracks())
                self.assertEqual(evidence["window_um2"], round(keepout.area() * 1e-6, 3))
                density = landing.density(declared_pads(stream)[0], top)
                self.assertEqual(evidence["trimmed"]["density_percent"], density)
                for layer, bound in self.bounds(stream).items():
                    if layer.startswith("Metal"):
                        self.assertGreaterEqual(density[layer], bound, (stream, layer))


if __name__ == "__main__":
    unittest.main()
