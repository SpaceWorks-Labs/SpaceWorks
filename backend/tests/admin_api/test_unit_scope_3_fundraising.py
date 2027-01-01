"""unit-scope-3 F3 (decision 2242): donors, gifts and sponsor charges belong to no unit.

The cases marked `django_db` need PostgreSQL; the others do not.
"""
from types import SimpleNamespace as NS

import pytest

from tests.admin_api.unit_scope_3_support import (  # noqa: F401
    A, ACTOR, SPACE, forbids, limits, refused, three,
)


def test_donor_money_needs_the_whole_space_whichever_action_opens_it(limits):
    from apps.payments.donations import gates
    gates.require_whole_space(ACTOR, 7)
    limits.narrow = {A.MANAGE_DONATIONS, A.VIEW_FINANCE}
    assert refused(gates.require_whole_space, ACTOR, 7)
    gates.require_whole_space(ACTOR, 7, record=True)  # record_payment is still held for the whole space
    limits.narrow.add(A.RECORD_PAYMENT)
    assert refused(gates.require_whole_space, ACTOR, 7, record=True)


def test_a_sponsor_stays_readable_but_its_payments_do_not(limits, monkeypatch):
    from apps.payments.donations import gates, views_sponsors
    asked = []
    monkeypatch.setattr(gates, "staff_space", lambda *args, **kwargs: asked.append(args) or SPACE)
    limits.narrow = {A.MANAGE_DONATIONS, A.VIEW_FINANCE, A.RECORD_PAYMENT}
    assert refused(gates.sponsor_money_space, ACTOR, 7, gates.SPONSORS)
    assert asked, "the sponsor gate still runs first"
    # The gate the route names is the gate that runs.
    request = NS(user=ACTOR)
    assert refused(views_sponsors._row, request, None, 7, 1, gate=gates.sponsor_money_space)


@pytest.mark.django_db(transaction=True)
def test_donor_and_sponsor_money_refuse_a_limited_lead_only():
    from apps.payments.donations.models import Sponsor
    world, lead, boss, unlimit = three("us3-fund", "finance.donations", "finance.sponsors", "charges.enabled",
                                       "charges.donations", modules=("payments",))
    sponsor = Sponsor.objects.create(makerspace=world.space, name="Maker Mart")
    money = [world.url("admin-donation-donors"), world.url("admin-donation-campaigns"),
             world.url("admin-sponsor-charges", pk=sponsor.pk)]
    for url in money:
        assert forbids(lead.get(url)), url
        assert boss.get(url).status_code == 200, url
    assert forbids(lead.post(money[-1], {"amount": "100.00"}, format="json"))
    assert not sponsor.charges.exists()
    # The sponsor list itself names companies, not members, and stays open.
    assert lead.get(money[-1].replace(f"/{sponsor.pk}/charges", "")).status_code == 200
    unlimit()
    for url in money:
        assert lead.get(url).status_code == 200, url


def test_a_sponsor_is_read_by_limited_staff_and_changed_by_whole_space_staff(limits, monkeypatch):
    """r2 F2: every sponsor, tier, perk, logo and archive write passes `record=True` through this gate."""
    from apps.makerspaces import servability
    from apps.payments.donations import gates
    monkeypatch.setattr(gates.rbac, "scope_by_visibility_or_action", lambda *args, **kwargs: None)
    monkeypatch.setattr(servability, "servable_queryset", lambda rows=None, **_more: NS(first=lambda: SPACE))
    monkeypatch.setattr(gates, "require_feature", lambda *args: None)
    assert gates.staff_space(ACTOR, 7, gates.SPONSORS, record=True) is SPACE
    limits.narrow = {A.MANAGE_DONATIONS, A.VIEW_FINANCE, A.RECORD_PAYMENT}
    assert gates.staff_space(ACTOR, 7, gates.SPONSORS) is SPACE
    assert refused(gates.staff_space, ACTOR, 7, gates.SPONSORS, record=True)


@pytest.mark.django_db(transaction=True)
def test_limited_staff_read_sponsors_and_change_none():
    from apps.payments.donations.models import Sponsor, SponsorTier
    world, lead, boss, unlimit = three("us3-tier", "finance.donations", "finance.sponsors", "charges.enabled",
                                       "charges.donations", modules=("payments",))
    sponsor = Sponsor.objects.create(makerspace=world.space, name="Maker Mart")
    tier = SponsorTier.objects.create(makerspace=world.space, name="Gold", amount="500.00", currency="usd")
    listing, tiers = world.url("admin-sponsors"), world.url("admin-sponsor-tiers")
    one, one_tier = world.url("admin-sponsor", pk=sponsor.pk), world.url("admin-sponsor-tier", pk=tier.pk)
    for url in (listing, tiers, one):
        assert lead.get(url).status_code == 200, url
    assert forbids(lead.post(listing, {"name": "Mine"}, format="json"))
    assert forbids(lead.post(tiers, {"name": "Free"}, format="json"))
    assert forbids(lead.patch(one, {"name": "X"}, format="json"))
    assert forbids(lead.patch(one_tier, {"amount": "1.00"}, format="json"))
    assert forbids(lead.post(world.url("admin-sponsor-archive", pk=sponsor.pk)))
    assert forbids(lead.post(world.url("admin-sponsor-perks"), {"tier": tier.pk, "description": "Logo"}, format="json"))
    sponsor.refresh_from_db()
    tier.refresh_from_db()
    assert (sponsor.name, sponsor.archived_at, tier.amount) == ("Maker Mart", None, 500)
    assert Sponsor.objects.count() == 1 and SponsorTier.objects.count() == 1
    assert boss.patch(one_tier, {"amount": "400.00"}, format="json").status_code == 200
    unlimit()
    assert lead.patch(one_tier, {"amount": "300.00"}, format="json").status_code == 200

