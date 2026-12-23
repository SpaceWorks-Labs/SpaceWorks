"""persona-fx-lending-r2 F6 (decision 2171): the late fee across renewals bills each overdue day once.

DB-free: `late_lines` with a stub price card (1.00 a day, UTC) and the stretches `renewal_stretches` builds from
`request.renewed` audit rows. Before the clamp, a stretch ran to the renewal time even when that renewal's new due
date was earlier, so the days in between were billed twice.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

from apps.hardware_requests.renewal_late_days import renewal_stretches
from apps.payments.pricing.build_loans import late_lines

D = datetime(2026, 3, 2, 12, 0, tzinfo=timezone.utc)
RENEWAL_DAYS = 7


class _Card:
    makerspace = SimpleNamespace(timezone="UTC")
    currency = "EUR"

    def __init__(self, grace=0):
        self._rate = SimpleNamespace(amount=Decimal("1.00"), source="default", cap=None, grace=grace)

    def prefetch(self, *_args):
        return None

    def default(self, _key):
        return self._rate

    def resolve(self, _key, _targets):
        return self._rate


def _renewed(old_due, renewed_at, new_due):
    return renewed_at, {"old_return_due_at": old_due.isoformat(), "return_due_at": new_due.isoformat()}


def _days(rows, due_at, returned_at, grace=0):
    lines = late_lines(_Card(grace), [(SimpleNamespace(pk=1), 1)], due_at=due_at, now=returned_at,
                       overdue_periods=renewal_stretches(rows))
    return int(lines[0].quantity) if lines else 0


def _renew(old_due, renewed_at):
    return max(old_due, renewed_at) + timedelta(days=RENEWAL_DAYS)


def test_one_renewal_ten_days_late():
    renewed_at = D + timedelta(days=10)
    new_due = _renew(D, renewed_at)
    assert _days([_renewed(D, renewed_at, new_due)], new_due, new_due + timedelta(days=2)) == 12


def test_two_renewals_each_three_days_late():
    first_at = D + timedelta(days=3)
    first_due = _renew(D, first_at)
    second_at = first_due + timedelta(days=3)
    second_due = _renew(first_due, second_at)
    rows = [_renewed(D, first_at, first_due), _renewed(first_due, second_at, second_due)]
    assert _days(rows, second_due, second_due + timedelta(days=1)) == 7


def test_grace_applies_to_each_stretch():
    renewed_at = D + timedelta(days=1)
    new_due = _renew(D, renewed_at)
    assert _days([_renewed(D, renewed_at, new_due)], new_due, new_due + timedelta(days=3), grace=2) == 1


def test_a_legacy_renewal_due_before_its_renewal_time_is_not_billed_twice():
    # Before F14 a renewal set new due = old due + 7, here three days before the renewal itself.
    legacy_due = D + timedelta(days=7)
    rows = [_renewed(D, D + timedelta(days=10), legacy_due)]
    assert _days(rows, legacy_due, D + timedelta(days=12)) == 12


def test_a_guest_pass_capped_renewal_is_not_billed_twice():
    # cap_due clamped the renewal to a moment before the renewal time (the pass ended earlier).
    renewed_at = D + timedelta(days=4)
    capped_due = D + timedelta(days=2)
    assert _days([_renewed(D, renewed_at, capped_due)], capped_due, D + timedelta(days=5)) == 5


def test_an_early_renewal_records_no_stretch():
    assert renewal_stretches([_renewed(D, D - timedelta(days=1), D + timedelta(days=6))]) == []
