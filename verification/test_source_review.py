import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "spec/0003-npfet-moscap-source-review.md"
MAP = ROOT / "spec/structure-map.md"
INDEX = ROOT / "spec/README.md"
GATE = "An independent source review must confirm this before generation"
ARCHIVE_SHA = "3a2cd00d40a059ade77b36afbeb45bc819e77ca80858668226809e3e932a03e3"
CODES = {
    418: "MOSCAP2",
    427: "MOSCAPOVL2/R3",
    428: "MOSCAPOVL2/R2",
    429: "MOSCAPOVL2/R1",
}
LINK = "(0003-npfet-moscap-source-review.md)"


def map_rows():
    rows = {}
    for line in MAP.read_text().splitlines():
        if not any(line.startswith(f"| {code} |") for code in CODES):
            continue
        cells = [s.strip() for s in line.strip("|").split("|")]
        rows[int(cells[0])] = cells
    return rows


class SourceReviewRecord(unittest.TestCase):
    def test_record_confirms_the_four_codes_as_pfet_03v3(self):
        text = RECORD.read_text()
        for token in (
            "npfet_01v8",
            "pfet_03v3",
            ARCHIVE_SHA,
            "moscap1.mdm",
            "moscap2.mdm",
            "PR #9",
            "#118",
            "20261201-r23",
        ):
            with self.subTest(token=token):
                self.assertIn(token, text)
        for code, module in CODES.items():
            with self.subTest(code=code):
                self.assertIn(f"| {code} | {module} |", text)
        self.assertRegex(text, r"(?i)no row or bound of decision 0001")

    def test_map_no_longer_gates_the_codes_and_links_the_record(self):
        text = MAP.read_text()
        self.assertNotIn(GATE, text)
        self.assertNotIn("The proposed interpretation", text)
        line = next(row for row in text.splitlines() if row.startswith("- `MOSCAP2`"))
        self.assertIn(LINK, line)

    def test_map_rows_keep_the_source_spelling_and_the_confirmed_target(self):
        rows = map_rows()
        self.assertEqual(set(rows), set(CODES))
        for code, module in CODES.items():
            with self.subTest(code=code):
                self.assertEqual(rows[code][2], module)
                self.assertEqual(rows[code][3], "sky130_fd_pr__npfet_01v8")
                self.assertTrue(rows[code][6].startswith("pfet_03v3, "), rows[code][6])

    def test_index_lists_the_record(self):
        self.assertIn(LINK, INDEX.read_text())

    def test_record_is_ratified_on_merge(self):
        self.assertRegex(RECORD.read_text(), r"(?m)^Status: RATIFIED on merge$")
        self.assertNotIn("Status: proposed", RECORD.read_text())
        self.assertIn(
            f"{LINK} (ratified on merge: confirms codes 418 and 427–429 as `pfet_03v3`;",
            INDEX.read_text(),
        )
