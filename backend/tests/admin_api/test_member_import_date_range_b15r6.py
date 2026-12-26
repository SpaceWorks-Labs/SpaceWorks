"""backend-B15-r6 F3: a date no term can use names its row and column; the other rows are planned."""
from datetime import UTC, date, datetime
from types import SimpleNamespace

from apps.admin_api import bulk_import_members as members
from apps.admin_api.bulk_import_members_terms import add_terms
from apps.makerspaces.membership_import_accept import import_term

NOW = datetime(2026, 12, 25, 12, tzinfo=UTC)
SPACE = SimpleNamespace(timezone="Asia/Kolkata", financial_year_start_month=4)
MAPPING = {"email": "email", "plan": "plan", "starts_on": "start", "ends_on": "end"}
PLAN = SimpleNamespace(plan_type="lifetime", makerspace=SPACE)


def test_out_of_range_dates_name_the_row_and_column():
    existing = {"member_emails": set(), "pending": {}, "numbers": {}, "plans": {"p": PLAN}}
    rows = [{"email": "a@x.test", "plan": "p", "start": "", "end": "31.12.9999"},
            {"email": "b@x.test", "plan": "p", "start": "0001-01-01", "end": ""},
            {"email": "c@x.test", "plan": "p", "start": "31.12.1899", "end": ""},
            {"email": "d@x.test", "plan": "p", "start": "2024-01-01", "end": ""}]
    planned = members.plan_rows(None, rows, MAPPING, existing=existing)
    assert [(item["row"], item["action"], item["reason"]) for item in planned] == [
        (2, "skip", "ends_on_invalid"), (3, "skip", "starts_on_invalid"), (4, "skip", "starts_on_invalid"),
        (5, "create", "")]
    add_terms(SPACE, planned, rows, MAPPING, existing, NOW)
    assert planned[3]["term"]["starts_on"] == "2024-01-01"


def test_a_stored_row_with_such_a_date_can_still_be_accepted():
    assert import_term(PLAN, SPACE, date(1, 1, 1), date(9999, 12, 31), NOW) == (NOW, None)


def test_only_the_rows_shown_get_a_term():
    existing = {"pending": {}, "plans": {"p": PLAN}}
    planned = [{"row": n + 2, "action": "create", "data": {"email": f"{n}@x.test", "plan": "p",
                "starts_on": date(2024, 1, 1), "ends_on": None}} for n in range(members.PREVIEW_ROWS + 1)]
    add_terms(SPACE, planned, [{}] * len(planned), MAPPING, existing, NOW)
    assert "term" in planned[-2] and "term" not in planned[-1]
