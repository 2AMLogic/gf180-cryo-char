"""One reader for the structure map's table: every generator sees the same rows and the
same failures, instead of a parse that skips or crashes depending on the consumer."""

import tempfile
import unittest
from pathlib import Path

from spec import structure_map


class StructureMapTest(unittest.TestCase):
    def test_the_committed_map_reads_into_its_493_rows_in_file_order(self):
        rows = structure_map.read_map()
        self.assertEqual(list(rows), list(range(1, 494)))
        first = rows[1]
        self.assertEqual(first.code, 1)
        self.assertEqual(first.cell, "FETModules!B3")
        self.assertEqual(first.module, "nthin/1_1")
        self.assertEqual(first.device, "sky130_fd_pr__nfet_01v8")
        self.assertEqual(first.geometry, "W=0.36/L=0.15")
        self.assertEqual(first.terminals, "1=B 2=G 3=S 4=D")
        marker = ("; **Run 3: cut and code reserved, deferred** "
                  "(proposed, conditional on no installed, clean route at the 2026-12-08 cutoff; none at e9bb7c51; [Decision 0007](0007-run3-array-deferral.md))")
        self.assertEqual(first.target, "nfet_03v3, 0.36 × 0.28, nf=1; single device in addressed array" + marker)
        self.assertEqual(first.worksheet, "FETModules")
        self.assertEqual(rows[482].worksheet, "ROSC")

    def test_a_row_still_indexes_like_the_cell_lists_it_replaces(self):
        row = structure_map.read_map()[466]
        self.assertEqual(row[1], "ResMet!B23")
        self.assertEqual(row[2], "Restmet3")
        self.assertEqual(row[3], "M3")
        self.assertEqual(row[-1], row.target)
        self.assertEqual(tuple(row), (466, "ResMet!B23", "Restmet3", "M3", "40 micron turns end to end",
                                      "1=Sense T2 2=R2T 3=R2B 4=Sense B2", row.target))

    def test_codes_select_the_callers_rows_and_a_missing_code_fails(self):
        rows = structure_map.read_map(codes=range(464, 482))
        self.assertEqual(list(rows), list(range(464, 482)))
        self.assertEqual(rows[464].worksheet, "ResMet")
        with self.assertRaisesRegex(ValueError, r"does not carry selection codes \[494, 495\]"):
            structure_map.read_map(codes=range(493, 496))
        with self.assertRaisesRegex(ValueError, r"does not carry selection codes \[494\]"):
            structure_map.read_map(codes={401, 494, 466})

    def test_header_separator_and_prose_are_not_rows(self):
        rows = structure_map.read_map()
        self.assertNotIn("Select", rows)
        self.assertTrue(all(isinstance(row.code, int) for row in rows.values()))

    def test_a_code_row_with_another_cell_count_fails_instead_of_being_skipped(self):
        for cells in ("| 494 | ResMet!B99 | Restmet9 | M3 | 40 micron turns end to end | 1=F 2=S |",
                      "| 494 | ResMet!B99 | Restmet9 | M3 | 40 micron turns end to end | 1=F 2=S | a | b |"):
            with self.subTest(cells=cells), tempfile.TemporaryDirectory() as tmp:
                edited = Path(tmp) / "structure-map.md"
                edited.write_text(structure_map.MAP.read_text() + cells + "\n")
                with self.assertRaisesRegex(ValueError, r"code 494 does not carry seven cells"):
                    structure_map.read_map(edited)

    def test_a_code_that_appears_twice_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            edited = Path(tmp) / "structure-map.md"
            edited.write_text(structure_map.MAP.read_text()
                              + "| 1 | FETModules!B3 | nthin/1_1 | d | W=0.36/L=0.15 | 1=B | nfet_03v3, 0.36 × 0.28 |\n")
            with self.assertRaisesRegex(ValueError, r"code 1 appears twice in the structure map"):
                structure_map.read_map(edited)

    def edited_map(self, tmp, transform):
        edited = Path(tmp) / "structure-map.md"
        edited.write_text(transform(structure_map.MAP.read_text()))
        return edited

    def test_an_indented_code_row_is_read_not_dropped(self):
        row = next(l for l in structure_map.MAP.read_text().splitlines() if l.startswith("| 445 |"))
        with tempfile.TemporaryDirectory() as tmp:
            edited = self.edited_map(tmp, lambda t: t.replace(row, "  " + row + "  "))
            self.assertEqual(structure_map.read_map(edited)[445], structure_map.read_map()[445])
            doubled = self.edited_map(tmp, lambda t: t + "  " + row + "\n")
            with self.assertRaisesRegex(ValueError, r"code 445 appears twice"):
                structure_map.read_map(doubled)

    def test_a_second_final_pipe_is_an_empty_eighth_cell(self):
        row = next(l for l in structure_map.MAP.read_text().splitlines() if l.startswith("| 445 |"))
        with tempfile.TemporaryDirectory() as tmp:
            edited = self.edited_map(tmp, lambda t: t.replace(row, row + "|"))
            with self.assertRaisesRegex(ValueError, r"code 445 does not carry seven cells"):
                structure_map.read_map(edited)

    def test_empty_cells_before_the_selection_code_are_refused(self):
        row = next(line for line in structure_map.MAP.read_text().splitlines() if line.startswith("| 445 |"))
        with tempfile.TemporaryDirectory() as tmp:
            for prefix in ("|", "|  |"):
                with self.subTest(prefix=prefix):
                    edited = self.edited_map(tmp, lambda text: text.replace(row, prefix + row))
                    with self.assertRaisesRegex(ValueError, r"code 445 must be in the first cell"):
                        structure_map.read_map(edited)


if __name__ == "__main__":
    unittest.main()
