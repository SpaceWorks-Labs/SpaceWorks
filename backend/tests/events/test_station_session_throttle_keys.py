"""Station session budgets belong to a signed session, never to the public station token (aud-security-3 PEV-F2)."""

from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.events.throttles import EventStationPinTokenThrottle, EventStationSessionThrottle
from apps.hardware_requests.replay_throttles import ReplayExecuteThrottle, ReplayPrepareThrottle
from apps.makerspaces.kiosk_station_throttles import KioskStationSessionThrottle
from apps.makerspaces.station_sessions import sign_session

SESSION_THROTTLES = [EventStationSessionThrottle, KioskStationSessionThrottle,
                     ReplayPrepareThrottle, ReplayExecuteThrottle]


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


class View:
    def __init__(self, token):
        self.kwargs = {"public_token": token}


def request(throttle, *, cookie=None, ip="203.0.113.5"):
    made = APIRequestFactory().get("/", REMOTE_ADDR=ip)
    if cookie is not None:
        made.COOKIES[throttle.cookie_name] = cookie
    return Request(made)


def signed(throttle, token, session_id=None, *, salt=None):
    return sign_session(public_token=token, version=1, session_id=session_id or uuid4(),
                        expires_at=timezone.now() + timedelta(hours=1), salt=salt or throttle.cookie_salt)


@pytest.mark.parametrize("throttle", SESSION_THROTTLES)
def test_cookieless_calls_never_spend_the_stations_budget(throttle, monkeypatch):
    monkeypatch.setattr(throttle, "THROTTLE_RATES", {throttle.scope: "2/hour"})
    token = uuid4()
    anonymous = [throttle().allow_request(request(throttle), View(token)) for _ in range(3)]
    assert anonymous == [True, True, False]
    cookie = signed(throttle, token)
    station = [throttle().allow_request(request(throttle, cookie=cookie), View(token)) for _ in range(3)]
    assert station == [True, True, False]  # its own full budget, even from the same address


@pytest.mark.parametrize("throttle", SESSION_THROTTLES)
def test_only_a_genuine_cookie_for_this_station_gets_a_session_budget(throttle):
    token = uuid4()
    address = throttle().get_cache_key(request(throttle), View(token))
    for cookie in ("", "junk", signed(throttle, uuid4()), signed(throttle, token, salt="another.salt")):
        assert throttle().get_cache_key(request(throttle, cookie=cookie), View(token)) == address
    session = uuid4()
    key = throttle().get_cache_key(request(throttle, cookie=signed(throttle, token, session)), View(token))
    assert key != address and str(session) in key and str(token) not in key


def test_pin_guesses_stay_counted_per_station():
    token = uuid4()
    keys = {EventStationPinTokenThrottle().get_cache_key(request(EventStationSessionThrottle, ip=ip), View(token))
            for ip in ("203.0.113.5", "203.0.113.6")}
    assert len(keys) == 1
