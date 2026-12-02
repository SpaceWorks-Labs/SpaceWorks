"""EVT-GAP-C: staff broadcast commands in each event state (published, cancelled, completed).

Live proof: `test_broadcast_routes_cx11a_a3.py`. The composer reads the campaign's own status (draft/scheduled), never
`Event.status`, so a cancelled or completed event keeps the same exact effects: a draft edit, a draft delete, the
immutable preview, then a held send, a scheduled send and a self-test (decision 1172).
"""
from datetime import timedelta

import pytest
from django.apps import apps
from django.utils import timezone

from apps.integrations.space_smtp_gate import mark_verified
from tests.events.route_helpers_cx11a_a3 import audit, command, model, send, staff_world
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
STATES = ["published", "cancelled", "completed"]


def _world(status):
    space, client, _foreign, rows = staff_world(False)
    actor, event = rows["role"].member, rows["event"]
    actor.email = "evtgc-broadcast-manager@example.test"
    actor.save(update_fields=["email"])
    actor.email_verified_at = timezone.now()  # User.save clears verification on an address change
    actor.save(update_fields=["email_verified_at"])
    event.status = status
    event.save(update_fields=["status"])
    return space, client, rows, actor, event, rows["campaign"]


@pytest.mark.parametrize("status", STATES)
def test_broadcast_draft_edit_and_delete_apply_in_every_event_state(status):
    from apps.events.programme.broadcast_content import unpack
    space, client, rows, actor, event, campaign = _world(status)
    kwargs = {"pk": event.pk, "campaign_id": campaign.pk}
    body = command()
    body["draft"] = {"subject": "EVTGC edited campaign", "body": "EVTGC reviewed message", "statuses": ["registered"],
                     "attendance": "any", "design": "classic", "ctas": []}
    edited = send(client, "admin-broadcasts-detail", kwargs, body, "patch")
    assert response_pair(edited) == (200, None), edited.data
    campaign.refresh_from_db()
    assert (campaign.subject, campaign.version, campaign.status, unpack(campaign)["markdown"]) == (
        "EVTGC edited campaign", 2, "draft", "EVTGC reviewed message")
    assert audit(rows, "event.broadcast_draft_saved", campaign).get().meta == {"version": 2}
    deleted = send(client, "admin-broadcasts-detail", kwargs, None, "delete")
    assert deleted.status_code == 204
    assert not model("EventBroadcast").objects.filter(pk=campaign.pk).exists()
    assert apps.get_model("audit", "AuditLog").objects.filter(
        makerspace=space, actor=actor, action="event.broadcast_draft_deleted").count() == 1


@pytest.mark.parametrize("status", STATES)
@pytest.mark.parametrize("operation", ["schedule", "send"])
def test_broadcast_schedule_and_send_apply_in_every_event_state(operation, status):
    space, client, rows, actor, event, campaign = _world(status)
    kwargs = {"pk": event.pk, "campaign_id": campaign.pk}
    preview = send(client, "admin-broadcasts-preview", kwargs, command())
    assert response_pair(preview) == (200, None), preview.data
    assert (preview.data["recipient_count"], audit(rows, "event.broadcast.previewed", campaign).count()) == (1, 1)
    body = command(preview_id=preview.data["preview_id"], revision=preview.data["revision"],
                   recipient_count=preview.data["recipient_count"], confirm=True)
    if operation == "schedule":
        body["available_at"] = (timezone.now() + timedelta(hours=1)).isoformat()
    response = send(client, "admin-broadcasts-" + operation, kwargs, body)
    assert response_pair(response) == (200, None), response.data
    campaign.refresh_from_db()
    assert (campaign.status, campaign.version, campaign.confirmed_preview_id, campaign.undo_hold) == (
        "scheduled", 2, preview.data["preview_id"], operation == "send")
    action = "event.broadcast_held" if operation == "send" else "event.broadcast.scheduled"
    assert audit(rows, action, campaign).get().meta == {
        "count": 1, "preview_id": preview.data["preview_id"], "version": 2}
    assert model("EventBroadcastDelivery").objects.filter(campaign=campaign).count() == 0


@pytest.mark.parametrize("status", STATES)
def test_broadcast_self_test_queues_one_email_in_every_event_state(status, settings):
    space, client, rows, actor, event, campaign = _world(status)
    settings.MANAGED_PLANS_ENABLED = False
    space.smtp_host, space.smtp_from_email = "smtp.example.test", "events@example.test"
    space.resource_limit_overrides = {**(space.resource_limit_overrides or {}), "email": -1}
    space.save(update_fields=["smtp_host", "smtp_from_email", "resource_limit_overrides"])
    mark_verified(space, timezone.now())
    kwargs = {"pk": event.pk, "campaign_id": campaign.pk}
    preview = send(client, "admin-broadcasts-preview", kwargs, command())
    assert response_pair(preview) == (200, None), preview.data
    response = send(client, "admin-broadcasts-test", kwargs, command(preview_id=preview.data["preview_id"]))
    assert response_pair(response) == (200, None), response.data
    log = apps.get_model("integrations", "EmailLog").objects.get(
        makerspace=space, recipient=actor, source_kind="events.broadcast_test", source_id=preview.data["preview_id"])
    assert (response.data["id"], response.data["recipient"], response.data["state"], log.status) == (
        log.pk, "self", "queued", "pending")
    campaign.refresh_from_db()
    assert (campaign.status, campaign.version) == ("draft", 1)
