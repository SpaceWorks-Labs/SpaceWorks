"""A pledge that keeps failing never holds back the ones behind it (servability L1)."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.operations.sweep_isolation import collect
from apps.payments.donations import tasks
from apps.payments.donations.models import DonationPledge
from tests.l18_local.helpers import setup


@pytest.mark.django_db
def test_a_failing_pledge_does_not_hold_back_the_next(monkeypatch):
    space, _, donor = setup("pledge-turns", "finance.recurring_donations", "charges.enabled", "charges.donations")
    day = timezone.localdate() - timedelta(days=3)
    rows = [DonationPledge.objects.create(
        makerspace=space, donor=donor, amount=Decimal("20"), currency="inr", interval="monthly",
        starts_on=day, next_due_on=day, created_by=donor) for _ in range(2)]
    tried = []

    def fail_first(pk, today):
        tried.append(pk)
        if pk == rows[0].pk:
            raise RuntimeError("no")
        return True

    monkeypatch.setattr("apps.payments.donations.pledges.raise_one", fail_first)

    with collect() as failures:
        assert [tasks.raise_pledges_task.run(limit=1) for _ in range(2)] == [0, 1]
    assert failures.count == 1
    assert tried == [row.pk for row in rows]


def test_the_local_days_take_turns_to_go_first(monkeypatch):
    """One day's failing rows cannot use up the whole budget on every run."""
    from datetime import datetime, timezone as utc
    from types import SimpleNamespace

    from django.core.cache import cache

    spaces = [SimpleNamespace(pk=1, timezone="Pacific/Pago_Pago"), SimpleNamespace(pk=2, timezone="Pacific/Auckland")]
    rows = SimpleNamespace(only=lambda *a: rows, order_by=lambda *a: rows, iterator=lambda: iter(spaces))
    monkeypatch.setattr("apps.makerspaces.servability.servable_queryset", lambda *a, **_more: rows)
    monkeypatch.setattr("apps.makerspaces.scheduled_scope.live_space_ids", lambda source, *_rest: {1, 2})
    monkeypatch.setattr(tasks.timezone, "now", lambda: datetime(2026, 12, 24, 12, tzinfo=utc.utc))
    cache.clear()

    def finder(limit, today, *, makerspace_ids):
        return makerspace_ids[:limit]

    taken = [tasks._local_candidates("x", finder, 1, turn="t")[0][0] for _ in range(4)]
    assert taken == [1, 2, 1, 2]
