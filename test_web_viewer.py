import math
import tempfile
import unittest
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font

from web_viewer import find_latest_report, header_metadata, json_value, sheet_payload


class ReportViewerTests(unittest.TestCase):
    def test_latest_report_uses_report_date_before_modification_time(self):
        with tempfile.TemporaryDirectory() as directory:
            older = Path(directory) / "Delivery_Report_2026-12-28.xlsx"
            newer = Path(directory) / "Delivery_Report_2026-12-30.xlsx"
            ignored = Path(directory) / "Delivery_Report_2026-12-31_draft.xlsx"
            older.touch()
            newer.touch()
            ignored.touch()
            newer.touch()
            self.assertEqual(find_latest_report(Path(directory)), newer)

    def test_header_metadata_prefers_excel_filter_header(self):
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.append(["Title"])
        worksheet.append(["Notes"])
        worksheet.append(["Symbol", "Price"])
        worksheet.append(["ABC", 123])
        worksheet.auto_filter.ref = "A3:B4"

        row, candidates = header_metadata(worksheet)

        self.assertEqual(row, 3)
        self.assertIn(3, candidates)
        workbook.close()

    def test_payload_keeps_sheet_rows_and_serializes_unsafe_numbers(self):
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.append(["Symbol", "Return", "Date"])
        worksheet.append(["ABC", 0.15, date(2026, 12, 30)])
        worksheet["B1"].font = Font(bold=True)
        worksheet["B1"].fill = PatternFill(fill_type="solid", fgColor="FFFFFF")
        worksheet["B3"] = math.nan
        worksheet.auto_filter.ref = "A1:C3"

        payload = sheet_payload(worksheet)

        self.assertEqual(payload["headerRow"], 1)
        self.assertEqual(payload["data"][1]["values"], ["ABC", 0.15, "2026-12-30"])
        self.assertIsNone(json_value(math.nan))
        self.assertEqual(len(payload["columnFormats"]), 3)
        workbook.close()


if __name__ == "__main__":
    unittest.main()
