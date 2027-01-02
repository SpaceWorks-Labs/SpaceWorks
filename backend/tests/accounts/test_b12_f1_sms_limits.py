"""B12 F1: linking texts any number the member types, so the account itself is capped."""

from types import SimpleNamespace

import pytest
from django.core.cache.backends.locmem import LocMemCache
from rest_framework.exceptions import Throttled

from apps.accounts import throttles
from apps.accounts.views_phone import PhoneLinkConfirmView, PhoneLinkStartView
from config import throttles as deployment


def test_link_routes_keep_every_limit():
    start = set(PhoneLinkStartView.throttle_classes)
    baselines = {deployment.DeploymentDeviceRateThrottle, deployment.DeploymentUserRateThrottle,
                 deployment.DeploymentAnonRateThrottle}
    assert baselines <= start and baselines <= set(PhoneLinkConfirmView.throttle_classes)
    assert {throttles.PhoneLinkIPThrottle, throttles.PhoneOtpNumberThrottle} <= start
    # The account limits are asked just before sending, never by DRF for every request.
    assert not {throttles.PhoneLinkAccountThrottle, throttles.PhoneLinkAccountDailyThrottle} & start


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


@pytest.mark.parametrize("challenge,hourly,daily", [
    (None, 0, 0),  # step-up, cooldown, bad number, no SMS: nothing was sent
    (SimpleNamespace(sms_attempted=False, sms_sent=False), 0, 0),
    (SimpleNamespace(sms_attempted=True, sms_sent=False), 0, 1),
    (SimpleNamespace(sms_attempted=True, sms_sent=True), 1, 1),
])
def test_only_texts_are_counted(monkeypatch, challenge, hourly, daily):
    cache = LocMemCache(f"b12-count-{hourly}{daily}{challenge is None}", {})
    cache.clear()
    monkeypatch.setattr(throttles.PhoneLinkAccountThrottle, "cache", cache)
    request = SimpleNamespace(user=SimpleNamespace(pk=11), data={})

    held = throttles.reserve_link_budget(request)
    throttles.settle_link_budget(held, challenge)

    assert len(cache.get(held[1].key)) == hourly and len(cache.get(held[0].key)) == daily


def test_a_full_hour_leaves_the_day_budget_alone(monkeypatch):
    cache = LocMemCache("b12-full", {})
    cache.clear()
    monkeypatch.setattr(throttles.PhoneLinkAccountThrottle, "cache", cache)
    request = SimpleNamespace(user=SimpleNamespace(pk=12), data={})
    for _ in range(5):
        daily, _hourly = throttles.reserve_link_budget(request)
    for _ in range(3):
        with pytest.raises(Throttled):
            throttles.reserve_link_budget(request)
    assert len(cache.get(daily.key)) == 5
