import hashlib
import importlib.util
import json
from collections import Counter
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

from layout import klt
from spec import structure_map

ROOT = Path(__file__).resolve().parents[1]
BANKS = ROOT / "design" / "array-banks"
CONTRACT = ROOT / "layout" / "selection" / "bus-interface.json"
LABEL = [36, 10]
THIN_OXIDE_NATIVE_MODEL = "nfet_03v3_nvt_unofficial"
THIN_OXIDE_NATIVE_CODES = frozenset({*range(368, 374), *range(387, 394)})
FAMILIES = {
    "nthin": (1, 80, ("nfet_03v3",)),
    "pthin": (81, 152, ("pfet_03v3",)),
    "nthick": (249, 304, ("nfet_06v0",)),
    "pthick": (305, 360, ("pfet_06v0",)),
    "nnative": (361, 400, ("nfet_06v0_nvt", THIN_OXIDE_NATIVE_MODEL)),
}
DROPPED = set(range(153, 249))
TAP_RULES = {
    "nplus.enclosing.comp.1", "nplus.space.pcomp.1", "nplus.space.pcomp.far.1",
    "pplus.enclosing.comp.1", "pplus.enclosing.comp.far.1", "pplus.space.ncomp.1",
}


def centre(box):
    return (box[0] + box[2]) // 2, (box[1] + box[3]) // 2


def map_targets():
    rows = structure_map.read_map(codes=range(1, 401))
    return {code: (row.module, row.target) for code, row in rows.items()}


class ArrayBanks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.interface = json.loads((BANKS / "interface.json").read_text())
        cls.record = json.loads((BANKS / "verification.json").read_text())
        cls.targets = map_targets()

    def test_interface_names_the_shipped_streams(self):
        self.assertEqual(set(self.interface["banks"]), set(FAMILIES))
        for family, (first, last, models) in FAMILIES.items():
            bank, evidence = self.interface["banks"][family], self.record["families"][family]
            gds = BANKS / bank["gds"]
            self.assertEqual(hashlib.sha256(gds.read_bytes()).hexdigest(), bank["gds_sha256"], family)
            self.assertEqual(bank["gds_sha256"], evidence["gds_sha256"])
            self.assertEqual(
                hashlib.sha256((BANKS / bank["reference"]).read_bytes()).hexdigest(),
                evidence["reference_sha256"],
            )
            cells = bank["cells"]
            self.assertEqual(sorted(c["code"] for c in cells.values()), list(range(first, last + 1)))
            self.assertEqual({c["model"] for c in cells.values()}, set(models))
            if family == "nnative":
                thin_codes = {c["code"] for c in cells.values() if c["model"] == THIN_OXIDE_NATIVE_MODEL}
                self.assertEqual(thin_codes, THIN_OXIDE_NATIVE_CODES)
            self.assertEqual(evidence["devices"], last - first + 1)
            self.assertEqual(len(bank["pins"]), evidence["pins"])
            expected_pins = 3 * len(cells) + 1 if family.startswith("n") else 4 * len(cells)
            self.assertEqual(len(bank["pins"]), expected_pins)
            self.assertEqual(evidence["outline_nm"], bank["outline_nm"])
            self.assertAlmostEqual(evidence["area_um2"], bank["area_um2"], places=3)
            self.assertEqual(evidence["area_um2"], bank["outline_nm"][0] * bank["outline_nm"][1] / 1e6)

    def test_reference_netlists_follow_the_map_target_column(self):
        card = re.compile(r"^Xc(\d{3}) (\S+) (\S+) (\S+)(?: (\S+))? (\S+) L=([\d.]+)U W=([\d.]+)U$")
        for family, (first, last, models) in FAMILIES.items():
            lines = (BANKS / f"array_{family}.spice").read_text().splitlines()
            header = re.search(r"^\.SUBCKT array_\w+ (.*)$", "\n".join(lines), re.M)[1].split()
            shared = family.startswith("n")
            expected = [f"c{c:03d}_{t}" for c in range(first, last + 1) for t in "DGSB" if not shared or t != "B"]
            self.assertEqual(header, expected + (["VSS"] if shared else []), family)
            cards = [card.match(line) for line in lines if line.startswith("Xc")]
            self.assertEqual(len(cards), last - first + 1, family)
            for match in cards:
                code, d, g, s, body, device_model, length, width = match.groups()
                code = int(code)
                expected_model = (
                    THIN_OXIDE_NATIVE_MODEL if code in THIN_OXIDE_NATIVE_CODES else models[0]
                )
                self.assertEqual(device_model, expected_model)
                _, target = self.targets[code]
                drawn = re.match(r"^(nfet_\w+|pfet_\w+), ([\d.]+) × ([\d.]+), nf=1;", target)
                self.assertEqual((drawn[2], drawn[3]), (width, length), f"code {code}")
                self.assertEqual((d, g, s), tuple(f"c{code:03d}_{t}" for t in "DGS"))
                self.assertEqual(body, "VSS" if shared else f"c{code:03d}_B")

    def test_every_code_is_accounted_for(self):
        codes = {int(c): e for c, e in self.record["codes"].items()}
        self.assertEqual(sorted(codes), list(range(1, 401)))
        statuses = {c: e["status"] for c, e in codes.items()}
        self.assertEqual({c for c, s in statuses.items() if s == "built"}, set(range(1, 401)) - DROPPED)
        self.assertEqual({c for c, s in statuses.items() if s == "dropped"}, DROPPED)
        self.assertNotIn("cut", statuses.values())
        for c in DROPPED:
            self.assertIn("threshold-implant", codes[c]["reason"])
        no_trace = {c for c, e in codes.items() if e["status"] == "built" and not e["nist_trace"]}
        thick = {c for c, e in codes.items() if e.get("family") in ("nthick", "pthick")}
        self.assertEqual(no_trace, thick | {134})
        self.assertEqual(len(no_trace), 113)
        self.assertTrue(self.record["toolchain"]["nist_archive_checked"])

    def test_readme_table_matches_the_record(self):
        text = (BANKS / "README.md").read_text()
        table = text.split("<!-- codes:begin -->")[1].split("<!-- codes:end -->")[0]
        rows = [line for line in table.splitlines() if re.match(r"^\| \d+ \|", line)]
        self.assertEqual(len(rows), 400)
        for line in rows:
            code, ident, model, geometry, pins, trace, status = (s.strip() for s in line.strip("|").split("|"))
            entry = self.record["codes"][code]
            self.assertEqual(ident, entry["ident"])
            self.assertEqual(entry["status"], "built" if status == "built" else status.split(":")[0])
            self.assertEqual(trace == "**none**", entry["status"] == "built" and not entry["nist_trace"])
            if entry["status"] == "built":
                self.assertEqual(model, entry["model"])
                self.assertEqual(geometry, f"{entry['w_um']:g} × {entry['l_um']:g}")

    def test_physical_evidence(self):
        for family, (first, last, _) in FAMILIES.items():
            evidence = self.record["families"][family]
            devices = last - first + 1
            native = evidence["drc"]["bank"]["native"]
            self.assertEqual((native["status"], native["violations"]), ("clean", 0), family)
            self.assertEqual(native["checked_categories"], self.record["toolchain"]["rule_categories"])
            cells = evidence["drc"]["cells"]
            self.assertEqual(cells["native"], {"clean": devices, "total": devices})
            self.assertEqual(evidence["drc"]["bank"]["curated"]["rules"], cells["curated_markers"])
            self.assertTrue(set(cells["curated_markers"]) <= TAP_RULES)
            lvs = evidence["lvs"]
            self.assertEqual(set(lvs["devices"].values()), {devices})
            self.assertEqual(set(lvs["nets"].values()), {evidence["pins"]})
            self.assertEqual(set(lvs["pins"].values()), {evidence["pins"]})
            self.assertGreaterEqual(evidence["lvs_swapped_geometry"]["device.property"], 2)
        runset = self.record["families"]["nnative"]["lvs_runset"]
        self.assertEqual(runset["status"], "match")
        self.assertEqual(set(runset["counts"]["devices"].values()), {27})
        self.assertEqual(set(runset["counts"]["nets"].values()), {82})
        self.assertEqual(set(runset["counts"]["pins"].values()), {82})
        self.assertEqual(runset["omitted_thin_oxide_native_codes"], sorted(THIN_OXIDE_NATIVE_CODES))
        self.assertEqual(runset["plain_6v_reference"], "mismatch")
        plain = json.loads((BANKS / "array_nnative.lvs-runset-plain6v.json").read_text())
        self.assertEqual((plain["status"], plain["counts"]["devices"]["matched"]), ("mismatch", 0))
        unmatched = Counter((m["side"], m["device"]["class"].casefold()) for m in plain["mismatches"] if m["category"] == "device.unmatched")
        self.assertEqual(unmatched, {("layout", "nfet_06v0_nvt"): 27, ("reference", "nfet_06v0"): 27})
        patched_meta = runset["patched_thin_oxide_native"]
        self.assertEqual(patched_meta["unofficial_model"], THIN_OXIDE_NATIVE_MODEL)
        self.assertEqual(patched_meta["status"], "match")
        self.assertEqual(set(patched_meta["counts"]["devices"].values()), {40})
        self.assertEqual(set(patched_meta["counts"]["nets"].values()), {121})
        self.assertEqual(set(patched_meta["counts"]["pins"].values()), {121})
        self.assertEqual((patched_meta["thick_oxide_devices"], patched_meta["thin_oxide_native_devices"]), (27, 13))
        self.assertEqual(patched_meta["all_6v_native_reference"], "mismatch")
        patched_all6v = json.loads((BANKS / "array_nnative.lvs-runset-patched-all6v.json").read_text())
        self.assertEqual((patched_all6v["status"], patched_all6v["counts"]["devices"]["matched"]), ("mismatch", 27))
        unmatched_patched = Counter((m["side"], m["device"]["class"].casefold()) for m in patched_all6v["mismatches"] if m["category"] == "device.unmatched")
        self.assertEqual(unmatched_patched, {("layout", THIN_OXIDE_NATIVE_MODEL): 13, ("reference", "nfet_06v0_nvt"): 13})
        self.assertEqual(self.record["toolchain"]["klt"], "0.9.2")
        self.assertIn("f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7", self.record["toolchain"]["pdk"])

    def test_committed_drc_and_lvs_envelopes(self):
        for family in FAMILIES:
            native = json.loads((BANKS / f"array_{family}.drc-native.json").read_text())
            curated = json.loads((BANKS / f"array_{family}.drc-curated.json").read_text())
            lvs = json.loads((BANKS / f"array_{family}.lvs.json").read_text())
            evidence = self.record["families"][family]
            self.assertEqual((native["status"], native["violation_count"]), ("clean", 0))
            self.assertEqual(native["provenance"]["deck"], evidence["drc"]["bank"]["native"]["deck"])
            self.assertEqual(curated["rule_counts"], evidence["drc"]["bank"]["curated"]["rules"])
            self.assertEqual(lvs["status"], "match")
            self.assertEqual(lvs["counts"], evidence["lvs"])
            self.assertEqual(
                {(n["layout"].casefold(), n["reference"].casefold()) for n in lvs["net_correspondence"] if n["pin"]},
                {(p.casefold(), p.casefold()) for p in self.interface["banks"][family]["pins"]},
            )


class ArrayBankSockets(unittest.TestCase):
    """Each macro's `klt.socket/1` descriptor is `interface.json`'s pad list named against #90."""

    @classmethod
    def setUpClass(cls):
        cls.interface = json.loads((BANKS / "interface.json").read_text())
        cls.contract = json.loads(CONTRACT.read_text())
        template = cls.contract["naming"]["dut_pin"]
        cls.contract_pin = {(int(code), t["role"]): template.format(bus=t["bus"], address=int(code))
                            for code, e in cls.contract["codes"].items()
                            if e["status"] == "built" and "FETModules" in cls.contract["classes"][e["class"]]["worksheets"]
                            for t in cls.contract["classes"][e["class"]]["terminals"]}
        cls.listed = {p for e in cls.contract["codes"].values() for pins in e.get("pins", {}).values() for p in pins}

    def sockets(self):
        return {family: json.loads((BANKS / f"{bank['top']}.socket.json").read_text())
                for family, bank in self.interface["banks"].items()}

    def test_every_socket_pin_is_a_contract_pin_at_its_interface_box(self):
        self.assertEqual(self.interface["pin_layer"], self.contract["tracks"]["pin_layer"]["gds"])
        self.assertEqual(self.interface["label_layer"], LABEL)
        for family, bank in self.interface["banks"].items():
            socket = self.sockets()[family]
            self.assertEqual((socket["schema"], socket["name"]), ("klt.socket/1", bank["top"]), family)
            self.assertEqual(socket["outline"], dict(zip(("x0", "y0", "x1", "y1"),
                                                         (v / 1000 for v in (0, 0, *bank["outline_nm"])))))
            expected = []
            for label, box in bank["pins"].items():
                name = "VSS"
                if label != "VSS":
                    name = self.contract_pin.get((int(label[1:4]), label[5:]))
                    self.assertIn(name, self.listed, (family, label))
                expected.append((name, LABEL, *centre(box)))
            declared = [(p["name"], p["layer"], round(p["x"] * 1000), round(p["y"] * 1000)) for p in socket["pins"]]
            self.assertEqual(declared, expected, family)

    def test_the_body_of_an_n_channel_code_is_the_bank_vss(self):
        seen = set()
        for family, bank in self.interface["banks"].items():
            names = {p["name"] for p in self.sockets()[family]["pins"]}
            shared = family.startswith("n")
            self.assertEqual("VSS" in names, shared, family)
            self.assertEqual(any(n.startswith("F4_") for n in names), not shared, family)
            self.assertEqual({int(n[3:]) for n in names - {"VSS"}}, {c["code"] for c in bank["cells"].values()}, family)
            seen |= names
        self.assertFalse({f"F{k}_{c:03d}" for k in (1, 2, 3, 4) for c in DROPPED} & seen)


class EnvelopeReplay(unittest.TestCase):
    """verify.py writes the 17 KLT envelopes only under --record; a replay compares each with its committed file.
    The rendering and storage mechanics are tested once, in test_layout_klt.py."""

    PDK = Path("/pdk/gf180mcuD")

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.here = Path(scratch.name)
        for pattern in ("array_*.drc-*.json", "array_*.lvs*.json"):
            for path in BANKS.glob(pattern):
                shutil.copy(path, self.here / path.name)

    def committed(self):
        return {p.name: p.read_text() for p in self.here.iterdir()}

    def replay(self, envelopes):
        klt.store_envelopes(envelopes, self.here, record=False, pdk_root=self.PDK.parent)

    def test_faithful_replay_writes_nothing(self):
        envelopes = {name: klt.envelope(json.loads(text), self.PDK.parent)
                     for name, text in self.committed().items()}
        self.assertEqual(len(envelopes), 19)
        committed = self.committed()
        with mock.patch.object(Path, "write_text") as write:
            self.replay(envelopes)
        write.assert_not_called()
        self.assertEqual(self.committed(), committed)

    def test_altered_field_fails_the_replay(self):
        """A field no other test binds, such as a curated violation's source cell, still fails the replay."""
        altered = {
            "array_nnative.drc-curated.json": (("violations", 0, "source_cell"), "nnative_c999"),
            "array_nnative.lvs.json": (("mismatches", 0, "severity"), "error"),
            "array_nnative.lvs-runset-plain6v.json": (("category_counts", "net.unmatched"), 241),
        }
        committed = self.committed()
        envelopes = {name: klt.envelope(json.loads(text), self.PDK.parent)
                     for name, text in committed.items()}
        for name, (path, value) in altered.items():
            report = json.loads(envelopes[name])
            node = report
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = value
            envelopes[name] = klt.envelope(report, self.PDK.parent)
        with self.assertRaises(ValueError) as caught:
            self.replay(envelopes)
        for name in altered:
            self.assertIn(name, str(caught.exception))
        self.assertEqual(self.committed(), committed)

    def test_committed_pdk_search_roots_do_not_fail_the_replay(self):
        """An envelope carrying provenance.pdk.ambiguous_sources does not fail a fresh replay that drops it."""
        name = "array_nnative.drc-native.json"
        with_ambiguous = json.loads((self.here / name).read_text())
        with_ambiguous["provenance"]["pdk"]["ambiguous_sources"] = ["/other/pdk"]
        (self.here / name).write_text(json.dumps(with_ambiguous, indent=2) + "\n")
        committed = self.committed()
        self.assertIn("ambiguous_sources", json.loads(committed[name])["provenance"]["pdk"])
        envelopes = {n: klt.envelope(json.loads(t), self.PDK.parent) for n, t in committed.items()}
        self.assertNotIn("ambiguous_sources", envelopes[name])
        self.replay(envelopes)


class ReplayComparison(unittest.TestCase):
    """verify.py compares a replay with verification.json through physical(), which drops only the host's CLI string."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(BANKS))
        spec = importlib.util.spec_from_file_location("array_banks_verify", BANKS / "verify.py")
        cls.verify = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.verify)
        cls.record = json.loads((BANKS / "verification.json").read_text())

    @classmethod
    def tearDownClass(cls):
        sys.path.remove(str(BANKS))
        sys.modules.pop("generate", None)

    def replay(self, path, value):
        root = record = json.loads(json.dumps(self.record))
        for key in path[:-1]:
            record = record[key]
        record[path[-1]] = value
        return self.verify.physical(root)

    def test_host_cli_version_is_ignored(self):
        recorded = self.verify.physical(self.record)
        self.assertNotIn("klayout_cli", recorded["toolchain"])
        for version in ("KLayout 0.30.14", "KLayout 0.30.12"):
            replay = self.replay(("toolchain", "klayout_cli"), version)
            self.assertEqual(replay, recorded)
            self.assertEqual(self.verify.differing(replay, recorded), [])

    def test_altered_physical_field_fails_the_replay(self):
        recorded = self.verify.physical(self.record)
        for path, value in (
            (("families", "nthin", "drc", "bank", "native", "violations"), 1),
            (("families", "nthin", "drc", "bank", "curated", "rules", "nplus.enclosing.comp.1"), 79),
            (("families", "nnative", "lvs", "nets", "matched"), 0),
            (("toolchain", "klt"), "0.9.3"),
        ):
            with self.subTest(path=path):
                replay = self.replay(path, value)
                self.assertNotEqual(replay, recorded)
                self.assertEqual(self.verify.differing(replay, recorded), [".".join(path)])

    def test_archive_checked_flag_is_compared(self):
        recorded = self.verify.physical(self.record)
        self.assertTrue(recorded["toolchain"]["nist_archive_checked"])
        replay = self.replay(("toolchain", "nist_archive_checked"), False)
        self.assertNotEqual(replay, recorded)
        self.assertEqual(self.verify.differing(replay, recorded), ["toolchain.nist_archive_checked"])


if __name__ == "__main__":
    unittest.main()
