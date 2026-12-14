"""The evidence index names, for every transistor code and every ring specimen, a record
that exists and holds what the index says: checked against the structure map, the artifact
manifest, the bank's terminal table and the three measurement files. Set
CRYO_FET_BASELINES to the fetched transistor archive to check its rows against the map as
well; without it that one check is skipped and the rest run offline."""

import csv
import gzip
import hashlib
import io
import json
import os
import re
import tarfile
import unittest
from collections import Counter
from pathlib import Path

from spec import structure_map

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "design"
INDEX = DESIGN / "evidence-index.md"
ARCHIVE = os.environ.get("CRYO_FET_BASELINES")
CORNERS = ("typical", "ff", "ss", "fs", "sf")
SWEEPS = ("idvg", "idvd")
POINTS_PER_CORNER = {"nfet_03v3": 95, "pfet_03v3": 95, "nfet_03v3_nvt_unofficial": 0}
LONG_POINTS_PER_CORNER = 170
TOTAL_POINTS = 200_950
ARCHIVE_PRE_CONVERSION_MODELS = {code: "nfet_06v0_nvt" for code in (*range(368, 374), *range(387, 394))}
DROPPED_ARRAY_CODES = 96


def index_table(name):
    """`(header, rows)` of the index table between the `index:<name>` markers.

    Cells are stripped and lose their backticks; the rule under the header is dropped."""
    lines = INDEX.read_text(encoding="utf-8").splitlines()
    first = lines.index(f"<!-- index:{name}:begin -->") + 1
    block = lines[first:lines.index(f"<!-- index:{name}:end -->")]
    rows = [
        [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")]
        for line in block
        if line.startswith("|")
    ]
    data = [row for row in rows if not set(row[0]) <= set("-:")]
    return rows[0], data[1:]


def expand(cell):
    """The selection codes a `Codes` cell names: `1–80` on its own or in a comma list."""
    codes = []
    for part in cell.split(","):
        first, _, last = part.strip().partition("–")
        codes += range(int(first), int(last or first) + 1)
    return codes


def model(row):
    """The GF180 model a map row's target names first: `nfet_03v3, 0.36 × 0.28, nf=1; ...`."""
    return row.target.split(",")[0]


def drawn(row):
    """The drawn W and L a map row's target names, in µm."""
    return tuple(float(value) for value in re.search(r"([\d.]+) × ([\d.]+)", row.target).groups())


def points_per_corner(row):
    return POINTS_PER_CORNER.get(model(row), LONG_POINTS_PER_CORNER)


def fet_rows():
    """The transistor table as `(codes, module, model, bias points, record)` tuples."""
    return [
        (expand(codes), module, device, int(count.replace(",", "")), record)
        for codes, module, device, count, record in index_table("fets")[1]
    ]


def points_per_code():
    """`code: bias points` the transistor table states for every code it names."""
    return {code: points // len(codes) for codes, _, _, points, _ in fet_rows() for code in codes}


def ring_rows():
    """The ring table as `(code, port, NIST library, GF180 library, record, VROs)` tuples."""
    return [
        (
            int(code),
            int(port),
            nist,
            library,
            record,
            [float(value) for value in re.findall(r"(\d+(?:\.\d+)?) V", vro)],
        )
        for code, port, nist, library, record, vro in index_table("rings")[1]
    ]


def artifact_entries():
    """The manifest entries the transistor rows name, as `MANIFEST#name`."""
    records = {record for _, _, _, _, record in fet_rows()}
    if len(records) != 1:
        raise AssertionError(f"the transistor rows name {len(records)} records, expected one")
    manifest, name = records.pop().split("#")
    return [
        entry
        for entry in json.loads((DESIGN / manifest).read_text(encoding="utf-8"))["entries"]
        if entry["name"] == name
    ]


def measured_supplies(record):
    """`(port, VRO)` pairs at which a measurement file holds at least one frequency."""
    with (DESIGN / record).open(encoding="utf-8", newline="") as stream:
        rows = [row for row in csv.DictReader(stream) if row["frequency_mhz"]]
    return {(int(row["port"]), float(row.get("vro_v") or row["vro"])) for row in rows}


def bank_terminals():
    """`address: (port, core)` from the bank README's terminal table."""
    terminals = {}
    for line in (DESIGN / "bank/README.md").read_text(encoding="utf-8").splitlines():
        found = re.match(r"^\| (\d+) \| (\d+) \| ([^|]+?) \| R[12] \|$", line)
        if found:
            terminals[int(found.group(2))] = (int(found.group(1)), found.group(3).strip())
    return terminals


class EvidenceIndexTest(unittest.TestCase):
    def test_the_transistor_rows_cover_the_retained_codes_as_the_map_lists_them(self):
        rows = structure_map.read_map()
        covered = {}
        stated = points_per_code()
        for codes, module, device, points, _ in fet_rows():
            self.assertEqual(points, len(codes) * len(CORNERS) * points_per_corner(rows[codes[0]]))
            for code in codes:
                self.assertNotIn(code, covered, f"code {code} is named twice")
                covered[code] = stated[code]
                self.assertEqual(
                    (rows[code].module.split("/")[0], model(rows[code])),
                    (module, device),
                    f"code {code}",
                )
        retained = sorted(
            code for code in range(1, 417) if not rows[code].target.startswith(("Dropped", "Cut"))
        )
        self.assertEqual(sorted(covered), retained)
        dropped = sorted(set(range(1, 401)) - set(covered))
        self.assertEqual(len(dropped), DROPPED_ARRAY_CODES)
        self.assertTrue(all(rows[code].target.startswith("Dropped") for code in dropped))
        self.assertEqual(sum(covered.values()), TOTAL_POINTS)

    def test_the_transistor_record_is_an_entry_of_the_artifact_manifest(self):
        entry, = artifact_entries()
        self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
        self.assertGreater(entry["size"], 0)
        self.assertEqual(
            entry["uri"],
            "artifact:evidence/2AMLogic__gf180-cryo-char/"
            f"{entry['sha256'][:2]}/{entry['sha256']}",
        )

    def test_every_ring_row_matches_the_bank_table_and_its_family(self):
        rows = structure_map.read_map()
        terminals = bank_terminals()
        built = json.loads((DESIGN / "bank/ro_bank.codes.json").read_text(encoding="utf-8"))
        primary = {
            address: (int(code), entry["family"])
            for code, entry in built.items()
            for address in entry.get("addresses", [])
        }
        with (DESIGN / "rings/measurements.csv").open(encoding="utf-8", newline="") as stream:
            families = {int(row["port"]): row["family"] for row in csv.DictReader(stream)}
        self.assertEqual(sorted(terminals), sorted(primary))
        self.assertEqual(len(families), 8)
        named = set()
        for code, port, nist, library, _, _ in ring_rows():
            self.assertEqual(terminals[code], (port, library), f"address {code}")
            owner, family = primary[code]
            self.assertEqual(families[port], family, f"port {port}")
            self.assertEqual(rows[owner].module, f"{nist} inverter")
            named.add(code)
        self.assertEqual(sorted(named), sorted(primary))

    def test_the_ring_rows_state_exactly_the_supplies_the_files_hold(self):
        stated = {
            (record, port, vro)
            for _, port, _, _, record, vros in ring_rows()
            for vro in vros
        }
        records = {record for *_, record, _ in ring_rows()}
        held = {(record, port, vro) for record in records for port, vro in measured_supplies(record)}
        self.assertEqual(stated, held)

    def test_every_measurement_file_is_pinned_by_the_manifest_beside_it(self):
        for record in sorted({record for *_, record, _ in ring_rows()}):
            path = DESIGN / record
            manifest = json.loads(path.with_suffix(".manifest.json").read_text(encoding="utf-8"))
            pinned = manifest["sha256"][path.relative_to(ROOT).as_posix()]
            self.assertEqual(pinned, hashlib.sha256(path.read_bytes()).hexdigest(), record)

    def test_the_design_readme_links_the_index_and_every_index_link_resolves(self):
        self.assertIn("(evidence-index.md)", (DESIGN / "README.md").read_text(encoding="utf-8"))
        for target in re.findall(r"\]\(([^)]+)\)", INDEX.read_text(encoding="utf-8")):
            if target.startswith("http"):
                continue
            path, _, anchor = target.partition("#")
            linked = (DESIGN / path).resolve()
            self.assertTrue(linked.is_file(), target)
            if anchor:
                headings = re.findall(r"^#+ (.+)$", linked.read_text(encoding="utf-8"), re.MULTILINE)
                self.assertIn(anchor, [heading.lower().replace(" ", "-") for heading in headings], target)


@unittest.skipUnless(ARCHIVE, "set CRYO_FET_BASELINES to the fetched cryo-direct-fet-baselines.tar.gz")
class TransistorArchiveTest(unittest.TestCase):
    def test_the_archive_holds_the_bias_points_the_index_names_for_every_code(self):
        entry, = artifact_entries()
        data = Path(ARCHIVE).read_bytes()
        self.assertEqual(
            (hashlib.sha256(data).hexdigest(), len(data)), (entry["sha256"], entry["size"])
        )
        rows = structure_map.read_map()
        expected = {
            code: (len(CORNERS) * LONG_POINTS_PER_CORNER if code in ARCHIVE_PRE_CONVERSION_MODELS else pts)
            for code, pts in points_per_code().items()
        }
        counts, sweeps, wrong = Counter(), {}, set()
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            zipped = gzip.GzipFile(fileobj=archive.extractfile("fet-sweeps.csv.gz"))
            with io.TextIOWrapper(zipped, encoding="utf-8") as stream:
                for row in csv.DictReader(stream):
                    code = int(row["code"])
                    counts[code] += 1
                    sweeps.setdefault(code, set()).add((row["corner"], row["sweep"]))
                    source = rows[code]
                    archived_model = ARCHIVE_PRE_CONVERSION_MODELS.get(code, model(source))
                    keyed = (
                        row["workbook"],
                        row["source_id"],
                        row["model"],
                        float(row["w_um"]),
                        float(row["l_um"]),
                    )
                    if keyed != (source.cell, source.module, archived_model, *drawn(source)):
                        wrong.add(code)
        self.assertEqual(counts, Counter(expected))
        self.assertEqual(wrong, set())
        self.assertEqual(
            sweeps,
            {code: {(corner, sweep) for corner in CORNERS for sweep in SWEEPS} for code in expected},
        )


if __name__ == "__main__":
    unittest.main()
