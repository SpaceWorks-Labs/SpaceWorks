"""unit-scope-3 r2 F3 (decision 2242): whoever may not open the gift list finds no gift in the staff search.

The case marked `django_db` needs PostgreSQL; the other does not.
"""
import pytest

from tests.admin_api.unit_scope_3_support import A, ACTOR, SPACE, limits, three  # noqa: F401


def test_the_search_asks_what_the_gift_list_asks(limits, monkeypatch):
    """r2 F3."""
    from apps.admin_api import search_sources_r3 as search
    from apps.payments.donations import gates
    monkeypatch.setattr(search, "feature_enabled", lambda *args: True)

    def scoped(*args):
        raise LookupError
    monkeypatch.setattr(gates, "scoped", scoped)
    hits = []
    limits.narrow = {A.MANAGE_DONATIONS, A.VIEW_FINANCE}
    search._donations(hits, ACTOR, SPACE, "roof", 5)  # returns before it reads a gift
    assert not hits
    limits.narrow = {A.MANAGE_DONATIONS}  # finance is still held for the whole space
    with pytest.raises(LookupError):
        search._donations(hits, ACTOR, SPACE, "roof", 5)


@pytest.mark.django_db(transaction=True)
def test_the_search_shows_no_gift_to_a_limited_lead():
    from django.urls import reverse
    from apps.payments.donations.models import Donation, DonationCampaign
    world, lead, boss, unlimit = three("us3-find", "finance.donations", "charges.enabled", "charges.donations",
                                       modules=("payments",))
    campaign = DonationCampaign.objects.create(makerspace=world.space, name="Roof fund", slug="roof", currency="usd")
    Donation.objects.create(makerspace=world.space, campaign=campaign, amount="5.00", currency="usd",
                            created_by=world.boss)
    url = f"{reverse('admin-search')}?makerspace_id={world.space.pk}&q=Roof"

    def gifts(client):
        response = client.get(url)
        assert response.status_code == 200, response.content
        return [row for row in response.json()["results"] if row["entity"] == "donations"]
    assert not gifts(lead) and len(gifts(boss)) == 1
    unlimit()
    assert len(gifts(lead)) == 1


def test_the_search_narrows_guest_passes_as_the_pass_list_does(limits, monkeypatch):
    """Decision 963: a pass names its holder, so a lead limited to one unit finds their own people only."""
    from apps.admin_api import search_sources_more as search
    from apps.maintenance.incidents import scope as incidents
    from apps.makerspaces import member_unit_scope
    from apps.payments import area_queue
    monkeypatch.setattr(search, "module_enabled", lambda *args: False)
    monkeypatch.setattr(search, "feature_enabled", lambda *args: True)
    monkeypatch.setattr(area_queue, "owned_subject_types", lambda *args: [])
    monkeypatch.setattr(incidents, "incidents_on", lambda space: False)
    monkeypatch.setattr(search.rbac, "scope_by_action", lambda actor, action, rows, **kwargs: rows)

    def narrowed(rows, actor, space_id, lookup, action=None):
        assert (lookup, action) == ("holder_id", A.MANAGE_MEMBERS)
        raise LookupError
    monkeypatch.setattr(member_unit_scope, "narrow_user_queryset", narrowed)
    with pytest.raises(LookupError):
        search.extra_hits(ACTOR, SPACE, "ann", 5)
