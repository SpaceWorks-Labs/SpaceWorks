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
