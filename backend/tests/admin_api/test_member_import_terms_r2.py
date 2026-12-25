"""persona-fx-membership-r2 F3: an old start with no end date opens the CURRENT period, shown in the preview."""
from datetime import UTC, datetime
from types import SimpleNamespace

from apps.admin_api.bulk_import_members_terms import add_terms
from apps.makerspaces import membership_import_accept as accept
from apps.makerspaces.models_membership_terms import LIFETIME_ENDS_AT

NOW = datetime(2026, 12, 25, 12, tzinfo=UTC)
SPACE = SimpleNamespace(timezone="UTC", financial_year_start_month=4)


def _plan(kind, interval="yearly"):
    return SimpleNamespace(plan_type=kind, interval=interval, custom_days=None, makerspace=SPACE, fixed_end_date=None,
                           Interval=SimpleNamespace(MONTHLY="monthly", YEARLY="yearly"))


def _term(plan):
    planned = [{"row": 2, "action": "create", "data": {"email": "a@x.test", "plan": "p", "starts_on": datetime(2022, 3, 1).date(),
                                                        "ends_on": None}}]
    add_terms(SPACE, planned, [{"Email": "", "Plan": "", "Start": ""}], {"email": "Email", "plan": "Plan", "starts_on": "Start"},
              {"pending": {}, "plans": {"p": plan}}, NOW)
    return planned[0]["term"]


def test_a_financial_year_plan_starts_in_the_current_year():
    assert _term(_plan("financial_year")) == {"starts_on": "2026-04-01", "ends_on": "2027-03-31", "ended": False}


def test_rolling_and_lifetime():
    assert _term(_plan("rolling", "monthly")) == {"starts_on": "2026-12-01", "ends_on": "2026-12-31", "ended": False}
    assert _term(_plan("lifetime")) == {"starts_on": "2022-03-01", "ends_on": None, "ended": False}
    assert accept.current_period_start(_plan("lifetime"), SPACE, datetime(2022, 3, 1, tzinfo=UTC), NOW).year == 2022


def test_a_passed_fixed_end_date_opens_no_term():
    plan = _plan("fixed_end")
    plan.fixed_end_date = datetime(2021, 1, 1).date()
    assert accept.import_term(plan, SPACE, datetime(2022, 3, 1).date(), None, NOW) is None
    assert _term(plan) == {"starts_on": None, "ends_on": None, "ended": True}
