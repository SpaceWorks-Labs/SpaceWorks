"""B14 r2 F12: a second sponsor tier of the same name is refused on `name` through the endpoint."""
import pytest
from django.urls import reverse

from apps.payments.donations.models import SponsorTier
from tests.money_modes.helpers import OFFLINE, set_mode
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db


def test_a_duplicate_tier_name_is_a_400_on_name_when_adding_and_renaming():
    space = set_mode(make_space("tier-names"), "donations", OFFLINE)
    space.enabled_features = sorted(set(space.enabled_features) | {"finance.donations", "finance.sponsors"})
    space.save(update_fields=["enabled_features"])
    client = authenticated_client(make_member("tier-names-staff", space))
    listing = reverse("admin-sponsor-tiers", kwargs={"makerspace_id": space.pk})

    gold = client.post(listing, {"name": "Gold", "rank": 1}, format="json")
    again = client.post(listing, {"name": "Gold", "rank": 2}, format="json")
    silver = client.post(listing, {"name": "Silver", "rank": 3}, format="json")
    assert (gold.status_code, again.status_code, silver.status_code) == (201, 400, 201), (gold.data, again.data)
    renamed = client.patch(reverse("admin-sponsor-tier", kwargs={"makerspace_id": space.pk, "pk": silver.data["id"]}),
                           {"name": "Gold"}, format="json")

    assert renamed.status_code == 400
    assert "name" in str(again.data) and "name" in str(renamed.data)
    assert sorted(SponsorTier.objects.filter(makerspace=space).values_list("name", "rank")) == [
        ("Gold", 1), ("Silver", 3)]
