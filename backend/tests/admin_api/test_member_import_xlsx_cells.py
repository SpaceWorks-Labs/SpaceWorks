"""backend-B15-r3 F1: typed Excel cells (dates, numbers) import like the same values typed as text."""
import io
from datetime import date, datetime

import openpyxl
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.admin_api.bulk_import_members import normalise, suggest_mapping
from apps.admin_api.bulk_import_parsers import rows_from_upload


def _rows(headers, values):
    book = openpyxl.Workbook()
    book.active.append(headers)
    book.active.append(values)
    out = io.BytesIO()
    book.save(out)
    return rows_from_upload(SimpleUploadedFile("members.xlsx", out.getvalue()))


def test_date_cells_give_the_two_dates_and_no_reason():
    headers = ["Email", "Start date", "End date"]
    rows = _rows(headers, ["a@example.test", date(2026, 1, 1), datetime(2027, 1, 1, 9, 30)])
    data, errors = normalise(rows[0], suggest_mapping(headers))
    assert errors == []
    assert (data["starts_on"], data["ends_on"]) == (date(2026, 1, 1), date(2027, 1, 1))


def test_number_cells_keep_their_digits():
    headers = ["Email", "Phone", "Member number", "State code", "Record only"]
    rows = _rows(headers, ["a@example.test", 9.87654321e9, 1001.0, 7.0, 1.0])
    data, errors = normalise(rows[0], suggest_mapping(headers))
    assert errors == []
    assert (data["phone"], data["member_number"], data["state_code"], data["record_only"]) == (
        "9876543210", "1001", "07", True)
