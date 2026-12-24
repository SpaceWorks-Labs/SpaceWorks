"""aud-privacy F5: what a sponsor's list shows before and after the guest takes part, and how many they may try."""

from datetime import timedelta

import pytest
from django.core.cache import caches
from django.urls import reverse
from django.utils import timezone

from apps.makerspaces.models import GuestPass
from apps.makerspaces.module_install import install_module
from tests.makerspaces.l4_helpers import member
from tests.makerspaces.test_guest_pass_api import _on as enable_guest_passes
from tests.return_helpers import authenticated_client, make_space, make_user

pytestmark = pytest.mark.django_db


@pytest.fixture
def hosting():
    for name in ("default", "throttle"):
        if name in caches.settings:
            caches[name].clear()
    space = make_space("sponsor-privacy")
    install_module(space, "membership")
    enable_guest_passes(space)
    sponsor = member("privacy-sponsor", space)
    return space, sponsor, reverse("member-sponsored-guests", args=[space.pk])


def test_the_legal_name_is_never_shown_to_the_sponsor(hosting):
    space, sponsor, url = hosting
    guest = make_user("privacy-guest", email="ada@example.test", first_name="Augusta", last_name="King",
                      display_name="Ada", access_status="active")
    now = timezone.now()
    guest_pass = GuestPass.objects.create(
        makerspace=space, holder=guest, sponsor=sponsor.user, sponsor_membership=sponsor, kind="sponsored",
        status="issued", valid_from=now, valid_until=now + timedelta(hours=1), pass_date=now.date())
    client = authenticated_client(sponsor.user)

    before = client.get(url)
    assert before.json() == []  # decision 2278: a row here would say that the address has an account

    GuestPass.objects.filter(pk=guest_pass.pk).update(status="active")
    after = client.get(url)
    assert after.json()[0]["guest_name"] == "Ada"
    assert "Augusta" not in before.content.decode() + after.content.decode()


def test_the_eleventh_address_in_an_hour_is_refused_and_unknown_ones_count(hosting):
    _space, sponsor, url = hosting
    client = authenticated_client(sponsor.user)
    codes = [client.post(url, {"email": f"nobody{number}@example.test"}, format="json").status_code
             for number in range(11)]
    assert 429 not in codes[:10] and codes[10] == 429
    assert client.get(url).status_code == 200
