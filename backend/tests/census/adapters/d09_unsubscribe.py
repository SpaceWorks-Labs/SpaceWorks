"""Execute the signed unsubscribe decoder with a persisted recipient."""
from uuid import uuid4

from django.db import transaction
from django.urls import resolve, reverse
from django.utils.translation import override
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.integrations.email_preferences import unsubscribe_token
from apps.notifications.models_inbox import MemberNotificationPreference
from tests.census.assertions_census_D07 import rollback_block
from tests.notifications.test_broadcasts import world


def unsubscribe_outcomes(operation):
    # 1290 sweep: bind the real recipient, and check the exact decoder errors before the only write;
    # backend/apps/integrations/email_preferences.py:55-68, backend/apps/notifications/views_preferences.py:33-43,98-119,
    # backend/apps/admin_api/request_parsing.py:7-11
    outcomes = {}
    formats = {
        "browser": ("List-Unsubscribe=One-Click", "application/x-www-form-urlencoded"),
        "native": ('{"List-Unsubscribe":"One-Click"}', "application/json"),
    }
    for transport, (body, content_type) in formats.items():
        with rollback_block(), override("en"):
            space, _manager, recipient = world(f"d09-unsubscribe-{uuid4().hex[:10]}")
            token = unsubscribe_token(space.pk, recipient.pk, "members")
            path = reverse(operation.name, kwargs={"token": token})
            assert resolve(path).func is operation.callback
            preference = MemberNotificationPreference.objects.create(
                makerspace=space, user=recipient, feature="members", channel="email", enabled=True)
            preferences = MemberNotificationPreference.objects.order_by("pk")
            before = list(preferences.values())
            audit = AuditLog.objects.filter(makerspace=space, action="notification.unsubscribed")
            client = APIClient()
            for raw in ('[]', '"x"', '1', 'null', 'true'):
                response = client.post(path, raw, content_type="application/json")
                assert (response.status_code, response.json()) == (400, {"List-Unsubscribe": ["Expected One-Click."]})
                assert response.data["List-Unsubscribe"][0].code == "invalid"
            for raw in ('{}', '{"List-Unsubscribe":"Other"}'):
                response = client.post(path, raw, content_type="application/json")
                assert (response.status_code, response.json()) == (400, {"List-Unsubscribe": "Expected One-Click."})
                assert response.data["List-Unsubscribe"].code == "invalid"
            tampered = reverse(operation.name, kwargs={"token": token + "invalid"})
            response = client.post(tampered, body, content_type=content_type)
            assert (response.status_code, response.json()) == (400, {"token": "Invalid or expired unsubscribe token."})
            assert response.data["token"].code == "invalid"
            assert list(preferences.values()) == before
            assert audit.count() == 0
            response = client.post(path, body, content_type=content_type)
            assert (response.status_code, response.json()) == (
                200, {"detail": "Optional emails for this family are disabled. Safety emails remain enabled."})
            preference.refresh_from_db()
            assert list(preferences.values()) == [
                {**row, "enabled": False, "updated_at": preference.updated_at}
                if row["id"] == preference.pk else row for row in before]
            assert list(audit.values_list("actor_id", flat=True)) == [recipient.pk]
            outcomes[transport] = {"path": path, "validated": True, "valid": 200, "invalid": 400,
                                   "code": "invalid", "field": "List-Unsubscribe"}
            transaction.set_rollback(True)
    return outcomes
