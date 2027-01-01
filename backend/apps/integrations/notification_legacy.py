"""Compatibility bridge while Phase-2 lanes migrate domain audience adapters."""
import json
from dataclasses import asdict, replace

from django.db import transaction

from apps.core.lock_order import enter_pii_fence, lock_makerspaces

from .models_contract import NotificationEnvelope
from .notification_cutover import guarded, sending_allowed


@transaction.atomic
def persist(makerspace, feature, event, payload, event_key, occurred_at, *, serialize=False):
    """``serialize``: the caller stores the message body in the same transaction, which needs the stronger space lock.
    Taking the weak lock first and raising it later lets two such events wait for each other forever."""
    enter_pii_fence((makerspace.pk,))
    lock_makerspaces((makerspace.pk,), role="write", serialize=serialize, for_pii=True)
    # get_or_create: a retried fan-out job reaches the SAME shell (stable event key) and its leg markers.
    return NotificationEnvelope.objects.get_or_create(dedup_key=f"legacy:{event_key}", defaults=dict(
        makerspace=makerspace, feature=feature,
        stream="hardware" if feature == "hardware_requests" else feature, event=event,
        audience="staff", source_kind="legacy.lifecycle",
        context={"occurred_at": occurred_at}, revision="1"))[0]


@transaction.atomic
def snapshot(envelope, payload, *, freeze_chat=False):
    # Rendered legacy bodies are PII, so they use the scoped encrypted field. Redacted
    # security mail cannot be persisted or reconstructed; those callers remain sync.
    emails = [asdict(email) for email in payload.emails if email.persist_body]
    if freeze_chat:
        from .chat_templates import render_chat_text
        chat_text = render_chat_text(envelope.makerspace, envelope.feature, envelope.event, payload.text, payload.context)
        payload = replace(payload, chat_text=chat_text, context=None)
    content = {"text": payload.text, "emails": emails, "data": payload.data,
               "source": payload.source,
               "chat_text": payload.chat_text,
               "staff_channels_enabled": payload.staff_channels_enabled,
               "inbox": [asdict(item) for item in payload.inbox]}
    envelope.scope = payload.scope.as_dict() if payload.scope else {}
    from .notification_cloud_fanout import free, UnsupportedFanout
    if free():
        pieces, size = [], 0
        for piece in json.JSONEncoder(default=str).iterencode(content):
            size += len(piece.encode())
            if size > 131072:
                raise UnsupportedFanout("Legacy notification snapshot exceeds the free 128 KiB limit.")
            pieces.append(piece)
        envelope.message_body = "".join(pieces)
    else:
        envelope.message_body = json.dumps(content, default=str)
    enter_pii_fence((envelope.makerspace_id,))
    lock_makerspaces((envelope.makerspace_id,), role="write", serialize=True, for_pii=True)
    envelope.save(update_fields=["scope", "message_body"])
    return payload


@guarded()
def dispatch(envelope, build, sync, occurred_at, event_key, *, snapshotted=False):
    from .notify import _run_guarded
    from .notification_cloud_fanout import free, check, preflight
    from .notification_outbox import mark_processed
    if free():
        payload = build()
        preflight(envelope.makerspace, payload)
        if not snapshotted:
            snapshot(envelope, payload)
        build = lambda: payload
        from apps.operations.cloud_jobs.contracts import GuardLost
        with transaction.atomic():
            lock_makerspaces((envelope.makerspace_id,), role="write", pii_tenants=())
            locked = NotificationEnvelope.objects.select_for_update().get(
                pk=envelope.pk, makerspace_id=envelope.makerspace_id)
            if locked.context.get("free_fanout_state") in {"started", "uncertain"}:
                raise GuardLost("legacy_fanout_requires_reconciliation")
            if locked.processed_at is not None:
                from .notify import NotificationResult
                return NotificationResult(False)
            locked.context = {**locked.context, "free_fanout_state": "started"}
            locked.save(update_fields=["context"])
    def materialize():
        payload = build()
        if not free() and not snapshotted:
            snapshot(envelope, payload)
        return payload
    if not sending_allowed():
        # Freeze the closure's content durably; no inbox, quota or transport writer
        # runs while the compatibility ingress/conversion barrier is active.
        materialize()
        from .notify import NotificationResult
        return NotificationResult(True)
    result = _run_guarded(envelope.makerspace, envelope.feature, envelope.event,
                          materialize, sync, occurred_at, event_key, envelope=envelope)
    if free():
        check()
        if result.failed_counts:
            raise GuardLost("legacy_fanout_reported_failure")
    mark_processed(envelope)
    return result


def recover(envelope):
    if envelope.context.get("fanout"):
        # A deferred fan-out job (fanout_jobs): re-run the registered entry point by ids.
        from .fanout_jobs import run
        return run(envelope)
    if not envelope.message_body:
        # Legacy closures cannot be serialized. Phase-2 adapters replace these shells
        # with source-backed emit() calls, whose content is durable before commit.
        return
    from uuid import UUID
    from .destinations import NotificationScope
    from .notify import EmailDelivery, LifecyclePayload
    from types import SimpleNamespace as InboxDelivery
    content = json.loads(envelope.message_body)
    payload = LifecyclePayload(text=content["text"], emails=tuple(EmailDelivery(**v) for v in content["emails"]),
        scope=NotificationScope.from_dict(envelope.scope), data=content["data"],
        source=content.get("source", {}), chat_text=content.get("chat_text"),
        staff_channels_enabled=content["staff_channels_enabled"], inbox=tuple(InboxDelivery(**v) for v in content["inbox"]))

    def send():
        return dispatch(envelope, lambda: payload, False, envelope.context["occurred_at"],
                        UUID(envelope.dedup_key.removeprefix("legacy:")), snapshotted=True)

    if payload.source.get("source_kind") == "events.lifecycle":
        from apps.separability.registry import runtime_active

        result = None
        if runtime_active("events"):
            from apps.events.models import Event
            from apps.events.notifications import dispatch_event_room
            from apps.tenant_rls.context import capability_context

            with capability_context("notification_fanout", label="events.lifecycle_room_recovery"):
                event = Event.objects.filter(pk=payload.source["context"].get("event_id")).first()
            if event is not None:
                result = dispatch_event_room(event, envelope.makerspace_id, send)
        if result is None:
            from .notification_outbox import mark_processed
            mark_processed(envelope)
        return result
    return send()
