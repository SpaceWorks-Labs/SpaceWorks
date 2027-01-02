"""A registered API client's tier budget must not widen how many access codes one caller may try."""
from types import SimpleNamespace

from apps.events.throttles import TicketShopCodeCallerThrottle
from apps.events.views_ticketing_shop import PublicEventTicketShopView


def _request(method, api_client):
    return SimpleNamespace(method=method, api_client=api_client, META={"REMOTE_ADDR": "203.0.113.7"}, headers={})


def test_only_a_client_sent_code_attempt_is_counted_per_caller():
    throttle = TicketShopCodeCallerThrottle()
    assert throttle.rate == "20/hour"
    assert "203.0.113.7" in throttle.get_cache_key(_request("POST", object()), None)
    assert throttle.get_cache_key(_request("GET", object()), None) is None
    assert throttle.get_cache_key(_request("POST", None), None) is None
    assert TicketShopCodeCallerThrottle in PublicEventTicketShopView.throttle_classes
