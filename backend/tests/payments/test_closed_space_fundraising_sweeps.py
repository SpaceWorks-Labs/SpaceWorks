"""Pledges and sponsor perks of an archived or paused space never fill the scheduled batch (screens-07 r2 F9)."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.payments.donations import tasks
from apps.payments.donations.models import DonationPledge, Sponsor, SponsorPerk
from apps.payments.donations.pledges import due_pledge_ids
from tests.closed_space_helpers import CLOSED, assert_open_spaces_only, close, sweep_queries
from tests.l18_local.helpers import setup


@pytest.mark.parametrize("source,finder", [
    ("finance.recurring_donations", due_pledge_ids), ("finance.sponsors", tasks.due_perk_ids)])
def test_the_space_list_holds_open_spaces_only(monkeypatch, source, finder):
    assert_open_spaces_only(sweep_queries(monkeypatch, lambda: tasks._local_candidates(source, finder, 10)))


@pytest.mark.django_db
@pytest.mark.parametrize("how", CLOSED)
def test_a_closed_space_does_not_hold_back_an_open_ones_pledge(monkeypatch, how):
    features = ("finance.recurring_donations", "charges.enabled", "charges.donations")
    today, rows = timezone.localdate(), []
    for slug, days in ((f"pledge-closed-{how}", 40), (f"pledge-open-{how}", 2)):
        space, _, donor = setup(slug, *features)
        day = today - timedelta(days=days)
        rows.append(DonationPledge.objects.create(
            makerspace=space, donor=donor, amount=Decimal("20"), currency="inr", interval="monthly",
            starts_on=day, next_due_on=day, created_by=donor))
    close(rows[0].makerspace, how)
    raised = []
    monkeypatch.setattr("apps.payments.donations.pledges.raise_one", lambda pk, day: raised.append(pk) or True)

    tasks.raise_pledges_task(limit=1)

    assert raised == [rows[1].pk]


@pytest.mark.django_db
@pytest.mark.parametrize("how", CLOSED)
def test_a_closed_space_does_not_hold_back_an_open_ones_perk(monkeypatch, how):
    today, rows = timezone.localdate(), []
    for slug, days in ((f"perk-closed-{how}", 40), (f"perk-open-{how}", 2)):
        space, _, _ = setup(slug, "finance.sponsors")
        sponsor = Sponsor.objects.create(makerspace=space, name="Sponsor")
        rows.append(SponsorPerk.objects.create(makerspace=space, sponsor=sponsor, description="Banner",
                                               due_on=today - timedelta(days=days)))
    close(rows[0].makerspace, how)
    sent = []
    monkeypatch.setattr("apps.payments.donations.notices.notify_perk_due", lambda perk: sent.append(perk.pk))

    assert tasks.remind_perks_task(limit=1) == 1

    assert sent == [rows[1].pk]
    rows[0].refresh_from_db()
    assert rows[0].reminded_on is None  # still due when the space opens again
