"""Round 11 lane ``op`` shard 02 (decision 760): comparisons and date derivations with no database.

Shapes (every witness is a literal oracle at the five New York boundary scenarios):

* **strict expiry on an object** - ``obj.expires_at <= / > now``: live strictly BEFORE the instant, gone AT it.
* **grace / cap arithmetic** - ``now - 10min`` and a claim cap compared at the exact instant.
* **financial year / local noon** - a date derived from a tenant's local day, never the UTC day.
* **day comparison** - ``due_on < today`` where ``today`` is the tenant's local day.
"""
from datetime import date, datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace as NS

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_op_world_census_D04 import freeze_clock
from tests.census.scenarios_census_D04 import EDGE, key

NOON_UTC = {"spring": 16}  # New York noon is 16:00Z in daylight time (the spring day), 17:00Z on the other four


def fy_dates(case):
    """April-start financial-year start of the scenario day, spelled out."""
    day = case.date
    return date(day.year if day.month >= 4 else day.year - 1, 4, 1)


def fy_start(case, invoke, patch):
    """``fy_start``: the financial year of a LOCAL day - 23:30 on 31 March New York is still the old year."""
    space, january = case.space(), NS(timezone="America/New_York", financial_year_start_month=1)
    assert invoke(space, case.date) == fy_dates(case)
    assert invoke(space, datetime(2024, 4, 1, 3, 30, tzinfo=dt_timezone.utc)) == date(2023, 4, 1)  # 23:30 local, 31 Mar
    assert invoke(space, datetime(2024, 4, 1, 4, 0, tzinfo=dt_timezone.utc)) == date(2024, 4, 1)  # local midnight
    assert invoke(january, case.date) == date(case.date.year, 1, 1)
    assert invoke(january, datetime(2025, 1, 1, 4, 59, 59, tzinfo=dt_timezone.utc)) == date(2024, 1, 1)  # 23:59:59 31 Dec


def fallback_start(case, invoke, patch):
    """``_fallback_start``: the date-only April/January fallback used before the financial-year module loads."""
    space = case.space()
    assert invoke(space, case.date) == fy_dates(case)
    assert invoke(space, date(2024, 3, 31)) == date(2023, 4, 1) and invoke(space, date(2024, 4, 1)) == date(2024, 4, 1)
    assert invoke(NS(financial_year_start_month=0), date(2024, 3, 31)) == date(2023, 4, 1)  # unset -> the April default
    assert invoke(NS(financial_year_start_month=1), case.date) == date(case.date.year, 1, 1)


def fy_end_exclusive(case, invoke, patch):
    """``fy_end_exclusive``: the first day of the NEXT financial year, a whole year after the start (leap years too)."""
    for start in (fy_dates(case), date(2023, 4, 1), date(2024, 1, 1), date(2024, 2, 1)):
        assert invoke(start) == date(start.year + 1, start.month, 1)


def received_at(case, invoke, patch):
    """``received_at``: the claimed transfer date at the space's LOCAL noon (an absolute instant)."""
    hour = NOON_UTC.get(case.name, 17)
    claim = NS(paid_on=case.date, payment=NS(makerspace=case.space()))
    got = invoke(claim)
    assert got.astimezone(dt_timezone.utc) == datetime(case.date.year, case.date.month, case.date.day, hour,
                                                       tzinfo=dt_timezone.utc), case.name
    blank = NS(paid_on=case.date, payment=NS(makerspace=NS(timezone="")))
    assert invoke(blank).astimezone(dt_timezone.utc).hour == 12  # no zone configured -> UTC noon


def parse_month(case, invoke, patch):
    """``parse_month``: a typed month wins; anything else falls back to the 1st of the tenant's current month."""
    first = case.date.replace(day=1)
    assert invoke("2024-02", case.date) == date(2024, 2, 1)
    for bad in ("junk", None, "2024-13", "1999-05", "2101-01", ""):
        assert invoke(bad, case.date) == first, bad


def campaign_status(case, invoke, patch):
    """``_status``: scheduled until ``starts_at`` (inclusive start), ended AT ``ends_at``."""
    end = case.bounds[1]
    row = lambda **values: NS(is_active=True, starts_at=None, ends_at=None, **values)  # noqa: E731
    assert invoke(row(), end) == "open"
    assert invoke(NS(is_active=False, starts_at=None, ends_at=None), end) == "inactive"
    assert invoke(NS(is_active=True, starts_at=end, ends_at=None), end - EDGE) == "scheduled"
    assert invoke(NS(is_active=True, starts_at=end, ends_at=None), end) == "open"
    assert invoke(NS(is_active=True, starts_at=None, ends_at=end), end - EDGE) == "open"
    assert invoke(NS(is_active=True, starts_at=None, ends_at=end), end) == "ended"
    assert invoke(NS(is_active=True, starts_at=None, ends_at=end), end + EDGE) == "ended"


def perk_state(case, invoke, patch):
    """``_state``: a perk is due through its local due day and overdue from the next local day."""
    day = case.date
    assert invoke(NS(fulfilled_at=day, due_on=day - timedelta(days=9)), day) == "fulfilled"
    assert invoke(NS(fulfilled_at=None, due_on=None), day) == "open"
    assert invoke(NS(fulfilled_at=None, due_on=day), day) == "due"
    assert invoke(NS(fulfilled_at=None, due_on=day), day + timedelta(days=1)) == "overdue"
    assert invoke(NS(fulfilled_at=None, due_on=day - timedelta(days=1)), day) == "overdue"


def payout_metadata(case, invoke, patch):
    """``validate_record_metadata``: a payout dated in the future is refused, one dated AT now is accepted."""
    from apps.payments.event_payouts.validation import PayoutValidationError

    end = case.bounds[1]
    ok = invoke(method="cash", payment_reference=" slip-1 ", paid_at=end, now=end)
    assert ok == {"method": "cash", "reference": "slip-1", "paid_at": end}
    with pytest.raises(PayoutValidationError) as error:
        invoke(method="cash", payment_reference="slip-1", paid_at=end, now=end - EDGE)
    assert error.value.code == "payout_date_in_future"
    with pytest.raises(PayoutValidationError) as error:
        invoke(method="barter", payment_reference="slip-1", paid_at=end, now=end)
    assert error.value.code == "invalid_payout_method"


def invitation_state(case, invoke, patch):
    """``get_state``: an invitation is active strictly before its expiry and expired AT it."""
    end = case.bounds[1]
    live = NS(redeemed_at=None, revoked_at=None, expires_at=end)
    for at, state in ((end - EDGE, "active"), (end, "expired"), (end + EDGE, "expired")):
        freeze_clock(patch, at)
        assert invoke(None, live) == state, at
    assert invoke(None, NS(redeemed_at=end, revoked_at=end, expires_at=end)) == "redeemed"
    assert invoke(None, NS(redeemed_at=None, revoked_at=end, expires_at=end + timedelta(days=2))) == "revoked"


def session_active(case, invoke, patch):
    """``get_active``: a presence session is active strictly before its expiry, never once ended."""
    end = case.bounds[1]
    for at, active in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        freeze_clock(patch, at)
        assert invoke(None, NS(ended_at=None, expires_at=end)) is active, at
    freeze_clock(patch, end - EDGE)
    assert invoke(None, NS(ended_at=end - 2 * EDGE, expires_at=end)) is False


def renewal_expiry(case, invoke, patch):
    """``renewal_expiry``: a lapsed session renews for ten minutes of grace (inclusive), capped by the claim."""
    from apps.presence.policy import PresenceError

    end, space = case.bounds[1], case.space()
    grace = timedelta(minutes=10)

    def refused(row, now, code, claim=None):
        with pytest.raises(PresenceError) as error:
            invoke(row, space, now=now, duration_minutes=30, claim=claim)
        assert str(error.value.detail["code"]) == code, (now, code)

    row = NS(created_via_claim_session_id=None, ended_at=None, end_reason="", expires_at=end, event_registration_id=None)
    assert invoke(row, space, now=end + grace, duration_minutes=30) == end + grace + timedelta(minutes=30)
    refused(row, end + grace + EDGE, "session_expired")
    refused(None, end, "session_required")
    refused(NS(**{**vars(row), "ended_at": end, "end_reason": "user_ended"}), end, "session_ended")
    claimed = NS(**{**vars(row), "created_via_claim_session_id": 7})
    refused(claimed, end, "presence_expired", claim=NS(pk=7, absolute_expires_at=end, revoked_at=None))  # cap AT now: nothing left
    assert invoke(claimed, space, now=end, duration_minutes=30, claim=NS(pk=7, absolute_expires_at=end + EDGE, revoked_at=None)) == end + EDGE
    refused(claimed, end, "presence_expired", claim=NS(pk=7, absolute_expires_at=end + grace, revoked_at=end))  # 28cb7d955
    refused(claimed, end, "session_required", claim=NS(pk=8, absolute_expires_at=end + grace, revoked_at=None))  # another claim's row


def overview_window(case, invoke, patch):
    """``resolve_window``: the deployment-wide overview is UTC by design - its month starts at the UTC 1st."""
    end = case.bounds[1]
    for now in (end - EDGE, end):
        today = now.astimezone(dt_timezone.utc).date()
        window = invoke("this_month", now=now)
        assert (window.start, window.end) == (datetime(today.year, today.month, 1, tzinfo=dt_timezone.utc), now), now
        assert invoke("this_year", now=now).start == datetime(today.year, 1, 1, tzinfo=dt_timezone.utc)
    assert invoke("all_time", now=end).start is None


def overview_cache_part(case, invoke, patch):
    """``OverviewWindow.cache_part``: keys the cache by the window's UTC end day (a different day from NY's here)."""
    from apps.operations.platform_overview_window import resolve_window

    end = case.bounds[1]
    for now in (end - EDGE, end):
        window = resolve_window("this_month", now=now)
        utc_day = now.astimezone(dt_timezone.utc).date()
        assert invoke(window) == f"this_month:{window.start.isoformat()}:{utc_day.isoformat()}", now
    assert invoke(resolve_window("all_time", now=end)) == f"all_time:-:{end.astimezone(dt_timezone.utc).date().isoformat()}"


_WITNESSES = (
    ("payments.tax.fy", "fy_start", fy_start),
    ("payments.tax.fy", "_fallback_start", fallback_start),
    ("payments.tax.fy", "fy_end_exclusive", fy_end_exclusive),
    ("payments.offline_claims", "received_at", received_at),
    ("presence.public_feed", "parse_month", parse_month),
    ("payments.donations.reports", "_status", campaign_status),
    ("payments.donations.reports_sponsors", "_state", perk_state),
    ("payments.event_payouts.ledger_math", "validate_record_metadata", payout_metadata),
    ("organizations.serializers_admin", "OrganizationInvitationSerializer.get_state", invitation_state),
    ("presence.serializers", "PresenceSessionSerializer.get_active", session_active),
    ("presence.renewal", "renewal_expiry", renewal_expiry),
    ("operations.platform_overview_window", "resolve_window", overview_window),
    ("operations.platform_overview_window", "OverviewWindow.cache_part", overview_cache_part),
)
CASES = {key(module, name): callable_case(key(module, name), lambda invoke, scenario, patch, w=witness:
                                          w(scenario, invoke, patch))
         for module, name, witness in _WITNESSES}
DATABASE_CASES = set()
