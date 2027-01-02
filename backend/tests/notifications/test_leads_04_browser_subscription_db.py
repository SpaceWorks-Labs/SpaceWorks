import pytest
from django.urls import reverse

from apps.notifications import browser_alerts
from apps.notifications.models_browser_alerts import BrowserAlertSubscription
from tests.l2_local.test_inbox_escalation_health import on, space_with_staff
from tests.return_helpers import authenticated_client


@pytest.mark.django_db
@pytest.mark.parametrize("enforce_limit", [False, True])
def test_browser_subscription_cap_is_opt_in_and_allows_renewal(settings, monkeypatch, enforce_limit):
    # On by default since line-messages-02-r2 (P3-F6); False is the operator opt-out.
    settings.WEB_PUSH_BROWSER_SUBSCRIPTION_LIMITS_ENABLED = enforce_limit
    space, member = space_with_staff("browser-subscription-limit")
    on(space, browser_alerts.FEATURE)
    monkeypatch.setattr("apps.notifications.views_browser_alerts.configured", lambda: True)
    url = reverse("notifications:browser-alert-subscriptions", kwargs={"makerspace_id": space.pk})
    client = authenticated_client(member)

    def endpoint(number):
        return f"https://fcm.googleapis.com/endpoint-{number}"

    def subscribe(number):
        return client.post(url, {"endpoint": endpoint(number), "keys": {"p256dh": "a" * 80, "auth": "a" * 16}},
                           format="json")

    for number in range(20):
        row = BrowserAlertSubscription(makerspace=space, user=member, p256dh="a" * 80,
                                       endpoint_sha256=browser_alerts.endpoint_hash(endpoint(number)))
        row.set_secrets(endpoint(number), "a" * 16)
        row.save()

    assert subscribe(3).data == {"subscribed_browsers": 20}
    response = subscribe(20)
    if enforce_limit:
        assert (response.status_code, response.data["endpoint"].code) == (400, "invalid")
        assert client.delete(url, {"endpoint": endpoint(3)}, format="json").status_code == 200
        retry = subscribe(20)
        assert (retry.status_code, retry.data) == (200, {"subscribed_browsers": 20})
        blocked_reactivation = subscribe(3)
        assert (blocked_reactivation.status_code, blocked_reactivation.data["endpoint"].code) == (400, "invalid")
    else:
        assert (response.status_code, response.data) == (200, {"subscribed_browsers": 21})
