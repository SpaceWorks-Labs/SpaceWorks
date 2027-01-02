"""aud-privacy F5: bringing a guest does not turn an e-mail address into a name (no database)."""

from types import SimpleNamespace

import pytest

from apps.makerspaces import serializers_guest_passes as guests
from apps.makerspaces.throttles import SponsorGuestInviteThrottle
from apps.makerspaces.views_guest_passes import SponsoredGuestsView

HOLDER = SimpleNamespace(email="ada@example.test", display_name="Ada", first_name="Augusta", last_name="King")


@pytest.mark.parametrize(("address", "shown"), [
    ("ada@example.test", "a***@example.test"), ("", ""), (None, ""), ("@example.test", ""), ("no-at-sign", "")])
def test_an_address_is_masked_after_its_first_letter(address, shown):
    assert guests.masked_email(address) == shown


@pytest.mark.parametrize(("chosen", "shown"), [("", "a***@example.test"), ("  ", "a***@example.test"), ("Ada", "Ada")])
def test_the_sponsor_sees_the_chosen_name_or_the_masked_address(chosen, shown):
    holder = SimpleNamespace(**{**vars(HOLDER), "display_name": chosen})
    name = guests.SponsorGuestSerializer().get_guest_name(SimpleNamespace(holder=holder))
    assert name == shown and "Augusta" not in name


def test_only_invitations_count_and_they_count_per_member():
    assert SponsorGuestInviteThrottle in SponsoredGuestsView.throttle_classes
    throttle = SponsorGuestInviteThrottle()
    assert (throttle.num_requests, throttle.duration) == (10, 3600)

    def key(method, pk):
        user = SimpleNamespace(is_authenticated=True, pk=pk)
        return throttle.get_cache_key(SimpleNamespace(method=method, user=user, META={}), None)

    assert key("GET", 1) is None and key("POST", 1) and key("POST", 1) != key("POST", 2)
