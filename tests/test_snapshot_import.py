"""Unit tests for the CSV/Excel temperature parsing (no Tk needed)."""

from __future__ import annotations

import os
import tempfile
import unittest

import numpy as np
import openpyxl

from src.core.components.snapshot import (
    MAX_TEMP_C,
    MIN_TEMP_C,
    cells_to_array,
    clean_temperatures,
    parse_csv_text,
    read_xlsx,
)

_EXPECTED = [[21.5, 22.0], [23.0, 24.5]]


class ParseCsvTextTests(unittest.TestCase):
    def test_separators_and_decimal_marks(self):
        cases = {
            "comma, point": "21.5,22.0\n23.0,24.5\n",
            "semicolon, comma": "21,5;22,0\n23,0;24,5\n",
            "semicolon, point": "21.5;22.0\r\n23.0;24.5\r\n",
            "tab, comma": "21,5\t22,0\n23,0\t24,5\n",
            "tab, point": "21.5\t22.0\n23.0\t24.5\n",
            "suffix": "21.5 °C,22.0°C\n23.0 °C,24.5 °C\n",
            "BOM": "\ufeff21,5;22,0\n23,0;24,5\n",
            "trailing separator, blank lines": "21,5;22,0;\n\n23,0;24,5;\n\n",
        }
        for name, text in cases.items():
            with self.subTest(name):
                np.testing.assert_array_equal(parse_csv_text(text), _EXPECTED)

    def test_integer_only_csv(self):
        np.testing.assert_array_equal(parse_csv_text("20,21\n22,23\n"), [[20, 21], [22, 23]])

    def test_separator_and_decimal_mark_not_guessed_from_first_line(self):
        data = parse_csv_text("20\n21,5;22\n")
        np.testing.assert_array_equal(data, [[20, np.nan], [21.5, 22]])


class ReadXlsxTests(unittest.TestCase):
    def _read(self, rows, edit=None):
        workbook = openpyxl.Workbook()
        for row in rows:
            workbook.active.append(row)
        if edit:
            edit(workbook)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'frame.xlsx')
            workbook.save(path)
            return read_xlsx(path)

    def test_gaps_text_and_short_rows(self):
        data = self._read([[21.5, "22 °C", 23], [None, "x"], [], [24]])
        nan = np.nan
        np.testing.assert_array_equal(
            data, [[21.5, 22, 23], [nan, nan, nan], [nan, nan, nan], [24, nan, nan]]
        )

    def test_empty_formatted_cells_do_not_enlarge_the_image(self):
        def edit(workbook):
            workbook.active.cell(9, 9).number_format = '0.0'

        self.assertEqual(self._read([[1, 2], [3, 4]], edit).shape, (2, 2))

    def test_first_sheet_is_read_even_if_another_is_active(self):
        def edit(workbook):
            workbook.create_sheet("other").append([9, 9, 9])
            workbook.active = 1

        np.testing.assert_array_equal(self._read([[1, 2]], edit), [[1, 2]])

    def test_empty_sheet_is_refused(self):
        with self.assertRaises(ValueError):
            clean_temperatures(self._read([]))


class CleanTemperaturesTests(unittest.TestCase):
    def test_unreadable_cells_become_minimum_and_are_counted(self):
        data, note = clean_temperatures(cells_to_array([["25", "x"], [None, 30.0]]))
        np.testing.assert_array_equal(data, [[25, 25], [25, 30]])
        self.assertIn("2 unreadable cell(s)", note)

    def test_out_of_range_values_are_clipped_and_counted(self):
        data, note = clean_temperatures(np.array([[760.0, -300.0], [20.0, 750.8]]))
        np.testing.assert_array_equal(data, [[MAX_TEMP_C, MIN_TEMP_C], [20.0, 750.8]])
        self.assertIn("2 value(s) clipped", note)
        raw = np.round((data + 273.15) * 64.0)
        self.assertEqual((raw.min(), raw.max()), (0, 65535))

    def test_clean_data_has_no_note(self):
        self.assertEqual(clean_temperatures(np.array([[20.0]]))[1], "")

    def test_no_numeric_cell_fails(self):
        for text in ("", "a;b\nc;d\n"):
            with self.subTest(text), self.assertRaisesRegex(ValueError, "no numeric"):
                clean_temperatures(parse_csv_text(text))


if __name__ == "__main__":
    unittest.main()
