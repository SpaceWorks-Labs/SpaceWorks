"""Trying access codes on the public ticket shop has its own small budget (aud-security-3 PEV-F1)."""

import pytest
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.events.throttles import TicketShopCodeCallerThrottle, TicketShopThrottle
from apps.events.views_ticketing_shop import PublicEventTicketShopView


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


def allowed(method):
    request = Request(getattr(APIRequestFactory(), method)("/"))
    request.user = AnonymousUser()
    return TicketShopThrottle().allow_request(request, PublicEventTicketShopView())


def test_the_21st_code_guess_in_an_hour_is_refused_and_reads_go_on():
    assert settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["event_access_code"] == "20/hour"
    assert PublicEventTicketShopView.throttle_classes == [TicketShopThrottle, TicketShopCodeCallerThrottle]
    assert [allowed("post") for _ in range(21)] == [True] * 20 + [False]
    assert all(allowed("get") for _ in range(30))
