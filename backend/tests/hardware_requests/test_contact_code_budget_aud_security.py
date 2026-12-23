"""aud-security F4, F5: one address gets five codes an hour everywhere, and guests cannot spend sign-up mail."""

from unittest import mock

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.exceptions import Throttled
from rest_framework.throttling import BaseThrottle

from apps.accounts.models import DailyOtpEmailCounter
from apps.hardware_requests import contact_verification
from apps.hardware_requests.throttles import DonationCodeClientThrottle
from apps.makerspaces.limits import reserve_platform_otp_quota
from apps.payments.donations.views_public import DonationEmailCodeView
from tests.return_helpers import make_space


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


def test_the_address_budget_is_shared_and_ignores_spelling():
    for _ in range(5):
        assert not contact_verification._address_spent("a@b.test")
        contact_verification._count_address(contact_verification.normalize_email(" A@b.test "))
    assert contact_verification._address_spent("a@b.test")
    assert not contact_verification._address_spent("other@b.test")
    with pytest.raises(Throttled):  # refused before a space is even looked at
        contact_verification.issue_code(None, "A@B.test")


def test_a_cache_outage_does_not_block_a_borrower():
    with mock.patch.object(contact_verification.cache, "get", side_effect=ConnectionError):
        assert not contact_verification._address_spent("a@b.test")


def test_the_donation_code_route_has_its_own_client_limit(monkeypatch):
    assert DonationCodeClientThrottle in DonationEmailCodeView.throttle_classes
    monkeypatch.setattr(BaseThrottle, "get_ident", lambda self, request: "198.51.100.4")
    allowed = [DonationCodeClientThrottle().allow_request(object(), None) for _ in range(11)]
    assert allowed == [True] * 10 + [False]


@pytest.mark.django_db
def test_six_codes_from_two_spaces_send_five_mails(monkeypatch):
    spaces = [make_space("code-a"), make_space("code-b")]
    sent = mock.Mock(return_value=True)
    monkeypatch.setattr("apps.integrations.email.send_email_verification_otp", sent)
    monkeypatch.setattr(contact_verification, "EMAIL_VERIFICATION_RESEND_COOLDOWN", timezone.timedelta(0))
    for number in range(5):
        contact_verification.issue_code(spaces[number % 2], "victim@example.test")
    with pytest.raises(Throttled):
        contact_verification.issue_code(spaces[1], "victim@example.test")
    assert sent.call_count == 5


@pytest.mark.django_db
def test_guest_codes_stop_at_the_share_kept_for_account_mail(settings, monkeypatch):
    monkeypatch.setattr("apps.makerspaces.domain_verification.is_self_host", lambda: False)
    settings.MANAGED_RESOURCE_LIMITS = {"otp_email": 4}
    assert [reserve_platform_otp_quota(account_mail=False) for _ in range(3)] == [True, True, False]
    assert [reserve_platform_otp_quota() for _ in range(3)] == [True, True, False]
    assert DailyOtpEmailCounter.objects.get().count == 4
