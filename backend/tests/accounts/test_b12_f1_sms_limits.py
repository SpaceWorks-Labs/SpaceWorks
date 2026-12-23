"""B12 F1: linking texts any number the member types, so the account itself is capped."""

from types import SimpleNamespace

import pytest
from django.core.cache.backends.locmem import LocMemCache

from apps.accounts import throttles
from apps.accounts.views_phone import PhoneLinkConfirmView, PhoneLinkStartView
from config import throttles as deployment


def test_link_routes_keep_every_limit():
    start = set(PhoneLinkStartView.throttle_classes)
    baselines = {deployment.DeploymentDeviceRateThrottle, deployment.DeploymentUserRateThrottle,
                 deployment.DeploymentAnonRateThrottle}
    assert baselines <= start and baselines <= set(PhoneLinkConfirmView.throttle_classes)
    assert {throttles.PhoneLinkAccountThrottle, throttles.PhoneLinkAccountDailyThrottle,
            throttles.PhoneOtpRequestThrottle, throttles.PhoneOtpNumberThrottle} <= start


@pytest.mark.parametrize("throttle,allowed", [
    (throttles.PhoneLinkAccountThrottle, 5), (throttles.PhoneLinkAccountDailyThrottle, 10)])
def test_new_numbers_do_not_escape_the_account_cap(monkeypatch, throttle, allowed):
    monkeypatch.setattr(throttle, "cache", LocMemCache(f"b12-{allowed}", {}))

    def allow(number, pk=7):
        request = SimpleNamespace(user=SimpleNamespace(pk=pk), data={"phone": number})
        return throttle().allow_request(request, None)

    results = [allow(f"+9198000000{index:02d}") for index in range(30)]
    assert results.count(True) == allowed and not any(results[allowed:])
    assert allow("+919800000099", pk=8) is True
