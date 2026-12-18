"""A3 composer draft/send/schedule/self-test use actual immutable previews."""
from datetime import timedelta

import pytest
from django.apps import apps
from django.utils import timezone

from apps.integrations.dispatch_outbox import email_skip_reason
from apps.integrations.space_smtp_gate import mark_verified, own_smtp_active
from tests.events.route_helpers_cx11a_a3 import (
    audit, command, cycle, missing_event, model, send, staff_world,
)
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", ["detail", "schedule", "send", "test"])
def test_broadcast_commands_retain_real_preview_outbox_schedule_and_gate_before_receipts(operation, native, settings):
    space, client, foreign, rows = staff_world(native)
    actor, campaign, event = rows["role"].member, rows["campaign"], rows["event"]
    actor.email = "a3-broadcast-manager@example.test"
    actor.save(update_fields=["email"])
    # User.save clears verification on an address change; verify the saved address.
    actor.email_verified_at = timezone.now()
    actor.save(update_fields=["email_verified_at"])
    actor.refresh_from_db()
    assert actor.email_verified_at is not None
    if operation == "test":
        # Give the enabled queue path its own verified sender and explicit quota.
        # Keep dispatch, source policy and persistence real; no delivery is faked.
        settings.MANAGED_PLANS_ENABLED = False
        space.smtp_host = "smtp.example.test"
        space.smtp_from_email = "events@example.test"
        space.resource_limit_overrides = {**(space.resource_limit_overrides or {}), "email": -1}
        space.save(update_fields=["smtp_host", "smtp_from_email", "resource_limit_overrides"])
        mark_verified(space, timezone.now())
        assert own_smtp_active(space) is True
        assert email_skip_reason(space, actor.email, user_id=actor.pk,
            feature="events", stream="events", event="broadcast") == ""
    kwargs = {"pk": event.pk, "campaign_id": campaign.pk}
    body, method = command(), "post"
    preview_id = None
    if operation == "detail":
        method = "patch"
        body["draft"] = {"subject": "A3 edited campaign", "body": "A3 reviewed message",
            "statuses": ["registered"], "attendance": "any", "design": "classic", "ctas": []}
    else:
        preview = send(client, "admin-broadcasts-preview", kwargs, command())
        assert response_pair(preview) == (200, None)
        preview_id = preview.data["preview_id"]
        proof = model("EventBroadcastPreview").objects.get(pk=preview_id, campaign=campaign, created_by=actor)
        assert (proof.revision, proof.recipient_count) == (preview.data["revision"], 1)
        assert len(proof.content_sha256) == 64
        assert audit(rows, "event.broadcast.previewed", campaign).count() == 1
        body["preview_id"] = preview_id
        if operation != "test":
            body.update(revision=preview.data["revision"], recipient_count=preview.data["recipient_count"], confirm=True)
            if operation == "schedule":
                body["available_at"] = (timezone.now() + timedelta(hours=1)).isoformat()

    started = timezone.now()
    def inspect(response):
        campaign.refresh_from_db()
        assert model("EventCommandReceipt").objects.filter(event=event, actor=actor,
            operation_uuid=body["operation_id"]).count() == 1
        if operation == "detail":
            from apps.events.programme.broadcast_content import unpack
            assert (campaign.subject, campaign.version, campaign.status, unpack(campaign)["markdown"]) == (
                "A3 edited campaign", 2, "draft", "A3 reviewed message")
            assert (response.data["id"], response.data["body"]) == (campaign.pk, "A3 reviewed message")
            assert audit(rows, "event.broadcast_draft_saved", campaign).get().meta == {"version": 2}
        elif operation == "test":
            logs = apps.get_model("integrations", "EmailLog").objects.filter(
                makerspace=space, recipient=actor, source_kind="events.broadcast_test", source_id=preview_id)
            assert logs.count() == 1
            log = logs.get()
            assert response.data["id"] == log.pk
            assert (log.status, log.error) == ("pending", "")
            assert (log.to_email, log.recipient_id, log.makerspace_id, log.source_kind, log.source_id) == (
                actor.email, actor.pk, space.pk, "events.broadcast_test", preview_id)
            assert response.data["recipient"] == "self"
            assert response.data["state"] == "queued"
            queued = audit(rows, "event.broadcast.test_queued", campaign)
            assert queued.count() == 1
            assert queued.get().meta == {
                "preview_id": preview_id, "outbox_id": log.pk}
            assert (campaign.status, campaign.version) == ("draft", 1)
        else:
            assert (response.data["id"], campaign.status, campaign.version, campaign.confirmed_preview_id, campaign.undo_hold) == (
                campaign.pk, "scheduled", 2, preview_id, operation == "send")
            if operation == "send":
                assert started + timedelta(seconds=5) <= campaign.available_at <= timezone.now() + timedelta(seconds=5)
            else:
                assert campaign.available_at.isoformat() == body["available_at"]
            action = "event.broadcast_held" if operation == "send" else "event.broadcast.scheduled"
            assert audit(rows, action, campaign).get().meta == {"count": 1, "preview_id": preview_id, "version": 2}
        assert model("EventBroadcastDelivery").objects.filter(campaign=campaign).count() == 0

    gates = (("events", (404, "module_disabled")), ("events.broadcasts", (404, "feature_disabled")),
             # Decision 673 (a6109364c): a parent module that is off answers before the child feature.
             ("notifications", (404, "module_disabled")), ("email", (404, "module_disabled")))
    cycle(space, client, "admin-broadcasts-" + operation, kwargs, body, inspect, gates=gates,
        method=method, foreign=foreign, missing=missing_event(kwargs))
