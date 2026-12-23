"""aud-privacy F2: the public statistics page never names a child who has something on loan."""

import pytest
from rest_framework.test import APIClient

from apps.hardware_requests.models import HardwareRequest
from apps.inventory import public_stats_hardware
from apps.makerspaces.models import MinorProfile
from tests.makerspaces.test_public_stats_holder_names import _loan_row, current_loan  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("minor", [True, False])
def test_a_minors_loan_says_member_even_when_the_space_shows_names(current_loan, minor, monkeypatch):  # noqa: F811
    makerspace, url = current_loan
    makerspace.public_stats_show_holder_names = True
    makerspace.save(update_fields=["public_stats_show_holder_names"])
    borrower = HardwareRequest.objects.get(makerspace=makerspace).requester
    if minor:
        MinorProfile.objects.create(makerspace=makerspace, user=borrower, declared_under_age=True)
    looked_up = []
    real = public_stats_hardware.public_display_name
    monkeypatch.setattr(public_stats_hardware, "public_display_name",
                        lambda **kwargs: looked_up.append(1) or real(**kwargs))

    row = _loan_row(APIClient().get(url))

    assert row["holder_name"] == ("Member" if minor else "Real Borrower")
    assert bool(looked_up) is not minor
