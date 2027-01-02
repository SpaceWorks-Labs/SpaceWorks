"""persona-fx-membership F3: German dates and the date text a spreadsheet writes are accepted."""
from datetime import date

from apps.admin_api.bulk_import_members import normalise

MAPPING = {"email": "email", "starts_on": "from", "ends_on": "to"}


def test_german_and_spreadsheet_dates_are_read():
    for start, end in (("01.02.2025", "31.12.2025"), ("2025-02-01 00:00:00", "2025-12-31 00:00:00")):
        row, errors = normalise({"email": "a@example.com", "from": start, "to": end}, MAPPING)[:2]
        assert (row["starts_on"], row["ends_on"]) == (date(2025, 2, 1), date(2025, 12, 31))
        assert not errors
