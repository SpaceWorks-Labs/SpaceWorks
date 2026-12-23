"""line-web-03-r3 F4 (decision 2097): the unsubscribe answer says whether the endpoint is still subscribed anywhere,
so the browser releases its push subscription only after the last space lets it go."""
import pytest
from django.urls import reverse

from apps.notifications import browser_alerts
from tests.l2_local.test_inbox_escalation_health import on, space_with_staff
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db
E, E2 = "https://fcm.googleapis.com/endpoint-e", "https://fcm.googleapis.com/endpoint-e2"
KEYS = {"p256dh": "a" * 80, "auth": "a" * 16}


@pytest.fixture
def spaces(monkeypatch):
    monkeypatch.setattr("apps.notifications.views_browser_alerts.configured", lambda: True)
    a, member = space_with_staff("endpoint-in-use-a")
    b, other = space_with_staff("endpoint-in-use-b")
    for space in (a, b):
        on(space, browser_alerts.FEATURE)
    return (a, member), (b, other)


def url(space):
    return reverse("notifications:browser-alert-subscriptions", kwargs={"makerspace_id": space.pk})


def subscribe(user, space, endpoint=E):
    response = authenticated_client(user).post(url(space), {"endpoint": endpoint, "keys": KEYS}, format="json")
    assert response.status_code == 200, response.data
    assert set(response.data) == {"subscribed_browsers"}


def unsubscribe(user, space, endpoint=E):
    response = authenticated_client(user).delete(url(space), {"endpoint": endpoint}, format="json")
    assert response.status_code == 200, response.data
    assert set(response.data) == {"subscribed_browsers", "endpoint_in_use"}
    return response.data["endpoint_in_use"]


def test_in_use_while_another_space_and_account_holds_it_then_released(spaces):
    (a, member), (b, other) = spaces
    subscribe(member, a)
    subscribe(other, b)
    assert unsubscribe(member, a) is True
    assert unsubscribe(other, b) is False
    subscribe(member, a)
    assert unsubscribe(member, a) is False


def test_another_endpoint_does_not_keep_it_in_use(spaces):
    (a, member), (b, other) = spaces
    subscribe(member, a)
    subscribe(other, b, E2)
    assert unsubscribe(member, a) is False


def test_get_keeps_its_shape(spaces):
    (a, member), _ = spaces
    assert set(authenticated_client(member).get(url(a)).data) == {"subscribed_browsers"}
