"""Category and per-event controls retain mandatory source purpose and channel gates."""
import pytest
from rest_framework.test import APIClient
from django.apps import apps

from apps.audit.models import AuditLog
from apps.integrations.notification_api_serializers import PreferencesSerializer
from apps.integrations.notification_catalog import PLATFORM_EVENTS
from apps.notifications.models_preferences import NotificationPreference
from apps.notifications.preferences import personal_enabled
from tests.accounts.account_factories import make_membership
from apps.accounts.models import User
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


def world():
    space = make_space("notice-event-choices")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"member_accounts", "email", "notifications"})
    space.save(update_fields=["enabled_modules"])
    user = User.objects.create_user("notice-choice-owner")
    make_membership(user, space)
    client = APIClient()
    client.force_authenticate(user)
    url = f"/api/v1/integrations/makerspace/{space.pk}/personal/preferences"
    return space, user, client, url


def test_optional_event_roundtrip_and_locked_platform_reasons():
    space, user, client, url = world()
    response = client.put(url, {"preferences": [{"category": "api_access", "channels": ["email"],
        "email_fallback": False, "event_overrides": {"staff_role_granted": False}}],
        "platform_preferences": {"organization.authority_granted": False}}, format="json")
    assert response.status_code == 200, response.data
    saved = NotificationPreference.objects.get(makerspace=space, user=user, category="api_access")
    assert saved.event_overrides == {"staff_role_granted": False}
    assert personal_enabled(space, user.pk, "api_access", "email", event="staff_role_granted") is False
    assert personal_enabled(space, user.pk, "api_access", "email", event="staff_role_changed") is True
    platform = {row["key"]: row for row in response.data["platform_events"]}
    assert {key for key, row in platform.items() if row["mandatory"]} == set(PLATFORM_EVENTS)
    assert all(platform[key]["enabled"] is True and bool(platform[key]["reason"]) for key in PLATFORM_EVENTS)
    assert platform["organization.authority_granted"]["enabled"] is False
    assert AuditLog.objects.filter(action="notification.channel_preferences_updated", actor=user, makerspace=space).count() == 1
    # Omitting overrides preserves them, rather than silently opting the person back in.
    again = client.put(url, {"preferences": [{"category": "api_access", "channels": ["email"], "email_fallback": False}]}, format="json")
    assert again.status_code == 200
    saved.refresh_from_db()
    assert saved.event_overrides == {"staff_role_granted": False}


@pytest.mark.parametrize("body", [
    {"preferences": [], "platform_preferences": {"account.access_restored": False}},
    {"preferences": [{"category": "api_access", "channels": [], "event_overrides": {"reimbursement.decision": False}}]},
    {"preferences": [{"category": "payments", "channels": [], "event_overrides": {"made.up": False}}]},
])
def test_hostile_or_mandatory_event_edits_are_refused(body):
    _, _, client, url = world()
    response = client.put(url, body, format="json")
    assert response.status_code == 400
    error = response.data["platform_preferences"][0] if "platform_preferences" in body else response.data["preferences"][0]["non_field_errors"][0]
    assert error.code == "invalid"
    assert NotificationPreference.objects.count() == 0


def test_event_optout_survives_inbox_tombstone(monkeypatch):
    space, user, _, _ = world()
    NotificationPreference.objects.create(makerspace=space, user=user, category="payments", channels=["email"],
        event_overrides={"event_payout.approved": False})
    original = apps.get_model
    def absent(label, name=None, *args, **kwargs):
        if label == "notifications":
            raise LookupError("notifications tombstoned")
        return original(label, name, *args, **kwargs)
    monkeypatch.setattr(apps, "get_model", absent)
    assert personal_enabled(space, user.pk, "payments", "email", event="event_payout.approved") is False
    assert personal_enabled(space, user.pk, "payments", "email", event="event_payout.payment_recorded") is True
