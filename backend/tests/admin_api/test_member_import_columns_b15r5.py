"""backend-B15-r5 F3 (decision 2357): a repeated import never empties what the file has no column for."""
from datetime import date

from apps.admin_api import bulk_import_members as members
from apps.admin_api.bulk_import_members_apply import _fill
from apps.makerspaces.models import ImportedMember

NARROW = {"email": "Email", "name": "Name"}
WIDE = {**NARROW, "phone": "Phone", "member_number": "Number", "starts_on": "Start"}


def _record():
    return ImportedMember(email="a@example.test", name="Asha", phone="123", external_number="A-1",
                          starts_on=date(2026, 1, 1), ends_on=date(2026, 12, 31), gstin="32AAAAA0000A1Z5",
                          state_code="32", staff_notes="paid cash")


def test_a_missing_column_keeps_the_stored_value():
    record = _record()
    data, _errors = members.normalise({"Email": "a@example.test", "Name": "Asha K"}, NARROW)
    _fill(record, data, {}, members.present_fields({"Email": "", "Name": ""}, NARROW))
    assert (record.name, record.phone, record.external_number) == ("Asha K", "123", "A-1")
    assert (record.starts_on, record.ends_on) == (date(2026, 1, 1), date(2026, 12, 31))
    assert (record.gstin, record.state_code, record.staff_notes) == ("32AAAAA0000A1Z5", "32", "paid cash")


def test_the_preview_names_every_value_an_empty_cell_clears():
    existing = {"member_emails": set(), "pending": {"a@example.test": _record()}, "numbers": {}, "plans": {}}
    row = {"Email": "a@example.test", "Name": "Asha", "Phone": "", "Number": "", "Start": ""}
    planned = members.plan_rows(None, [row], WIDE, existing=existing)
    assert (planned[0]["action"], planned[0]["clears"]) == ("update", ["phone", "member_number", "starts_on"])
    payload = members.preview_payload(list(row), WIDE, planned)
    assert payload["clears"] == [{"row": 2, "email": "a@example.test", "fields": planned[0]["clears"]}]


def test_a_new_end_date_before_the_stored_start_is_refused():
    existing = {"member_emails": set(), "pending": {"a@example.test": _record()}, "numbers": {}, "plans": {}}
    planned = members.plan_rows(None, [{"Email": "a@example.test", "End": "2025-05-01"}],
                                {"email": "Email", "ends_on": "End"}, existing=existing)
    assert (planned[0]["action"], planned[0]["reason"]) == ("skip", "dates_out_of_order")
