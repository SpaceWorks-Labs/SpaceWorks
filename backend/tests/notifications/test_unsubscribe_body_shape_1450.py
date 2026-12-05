import pytest
from rest_framework.test import APIClient

from apps.integrations.email_preferences import unsubscribe_token
from apps.notifications.models_inbox import MemberNotificationPreference
from tests.notifications.test_broadcasts import world

pytestmark = pytest.mark.django_db


@pytest.fixture
def unsubscribe():
    space, _, member = world("unsubscribe-body-1450")
    preference = MemberNotificationPreference.objects.create(
        makerspace=space, user=member, feature="members", channel="email", enabled=True,
    )
    token = unsubscribe_token(space.pk, member.pk, "members")
    return f"/api/v1/notifications/unsubscribe/{token}", preference


@pytest.mark.parametrize("raw_body", ["[]", '"x"', "1", "null"])
def test_non_object_body_leaves_preferences_unchanged(unsubscribe, raw_body):
    url, _ = unsubscribe
    preferences = MemberNotificationPreference.objects.order_by("pk")
    before = list(preferences.values())
    response = APIClient().post(url, raw_body, content_type="application/json")

    assert response.status_code == 400
    assert response.json() == {"List-Unsubscribe": ["Expected One-Click."]}
    assert response.data["List-Unsubscribe"][0].code == "invalid"
    assert list(preferences.values()) == before


@pytest.mark.parametrize(("body", "content_type"), [
    ('{"List-Unsubscribe": "One-Click"}', "application/json"),
    ("List-Unsubscribe=One-Click", "application/x-www-form-urlencoded"),
])
def test_one_click_still_disables_the_preference(unsubscribe, body, content_type):
    url, preference = unsubscribe
    response = APIClient().post(url, body, content_type=content_type)

    assert response.status_code == 200
    preference.refresh_from_db()
    assert preference.enabled is False
