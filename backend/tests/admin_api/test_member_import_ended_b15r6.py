"""backend-B15-r6 F2: somebody whose end date passed gets that term stored as expired, never renewed or charged."""
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from apps.makerspaces import membership_import_accept as accept

NOW = datetime(2026, 12, 25, 12, tzinfo=UTC)
SPACE = SimpleNamespace(timezone="UTC", pk=1)


def _plan(kind="rolling", **extra):
    return SimpleNamespace(**{"plan_type": kind, "interval": "yearly", "custom_days": None, "makerspace": SPACE,
                              "is_active": True, "archived_at": None, **extra})


@pytest.mark.parametrize("plan, starts_on, ends_on, expected", [
    (_plan(), date(2023, 1, 1), date(2024, 6, 30), (date(2023, 1, 1), date(2024, 7, 1))),
    (_plan(), None, date(2024, 6, 30), (date(2024, 6, 30), date(2024, 7, 1))),
    (_plan("fixed_end", fixed_end_date=date(2024, 12, 31)), date(2024, 1, 1), None, (date(2024, 1, 1), date(2025, 1, 1))),
    (_plan("fixed_end", fixed_end_date=date(2021, 1, 1)), date(2022, 3, 1), None, (date(2021, 1, 1), date(2021, 1, 2))),
])
def test_the_past_term_keeps_the_files_dates(plan, starts_on, ends_on, expected):
    starts_at, ends_at = accept.import_term(plan, SPACE, starts_on, ends_on, NOW)
    assert (starts_at.date(), ends_at.date()) == expected


@pytest.mark.parametrize("gone", [{}, {"is_active": False}, {"archived_at": NOW}])
@pytest.mark.parametrize("ends_on, expired", [(date(2024, 6, 30), True), (date(2099, 1, 1), False)])
def test_accepting_expires_only_a_past_term(monkeypatch, ends_on, expired, gone):
    """A past term is history whatever became of its plan (r7 F1); a running one needs a plan still offered."""
    term, closed = SimpleNamespace(pk=5), []
    monkeypatch.setattr("apps.makerspaces.membership_plan_services.create_term", lambda *_, **__: term)
    monkeypatch.setattr("apps.makerspaces.membership_renewals._expire", closed.append)
    monkeypatch.setattr(accept.MembershipTerm, "objects",
                        SimpleNamespace(filter=lambda **_: SimpleNamespace(update=lambda **__: 1)))
    imported = SimpleNamespace(plan=_plan(**gone), starts_on=None, ends_on=ends_on)
    assert accept._open_term(None, None, imported, SPACE) is (None if gone and not expired else term)
    assert closed == ([term] if expired else [])


def test_an_import_has_no_grace_its_history_ends_with_the_term(monkeypatch):
    """r7 L1: ended yesterday on a renewing plan with grace days, it lapsed yesterday, not next week."""
    from datetime import timedelta

    from apps.makerspaces import membership_renewals, membership_term_history as history
    ended = NOW - timedelta(days=1)
    plan = _plan(auto_renew=True, effective_grace_days=7)
    term = SimpleNamespace(pk=5, plan=plan, ends_at=ended, membership_id=1, renewal_credit_review_at=None,
                           grace_until=ended, membership=SimpleNamespace(makerspace=SPACE, status="active",
                                                                         renewal_cancelled_at=None))
    rows, written = SimpleNamespace(filter=lambda **_: rows, exclude=lambda **_: rows, exists=lambda: False), []
    monkeypatch.setattr(history, "MembershipTerm", SimpleNamespace(objects=rows, Status=accept.MembershipTerm.Status))
    monkeypatch.setattr(history, "record", lambda _term, status, *, effective_at, **_more: written.append((status, effective_at)))
    monkeypatch.setattr(membership_renewals, "feature_enabled", lambda *_: True)
    history.record_expiry(term)
    assert written == [("lapsed", ended)]
    term.grace_until, written[:] = None, []
    history.record_expiry(term)
    assert [status for status, _ in written] == ["grace", "lapsed"], "a member of the space keeps their grace"


def test_no_lapse_mail_for_a_term_that_was_over_when_it_was_stored(monkeypatch):
    from apps.makerspaces import membership_renewal_reminders as reminders
    from apps.makerspaces.models import MakerspaceMembership
    monkeypatch.setattr(reminders, "rbac", SimpleNamespace(scope_for_scheduled_work=lambda rows, **_: rows))
    monkeypatch.setattr(reminders, "_group_eligible", lambda _space: MakerspaceMembership.objects.all())
    assert 'created_at" >= ' in str(reminders._terms(SimpleNamespace(pk=1)).query).split(" WHERE ", 1)[1]
