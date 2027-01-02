"""One-time legacy classification. Never consulted after an intent row exists."""
from django.db.models import Q
from apps.accounts import rbac


def scoped(model, space_id):
    return rbac.scope_notification_policy(model.objects.all(), makerspace_id=space_id)


def legacy_defaults(identity, *, fresh=False, reason=""):
    from .dispatch_outbox import DISABLED_EMAIL_REASONS
    from .models import EmailLog
    from .models_contract import NotificationEnvelope, NotificationDelivery
    envelopes = scoped(NotificationEnvelope, identity["makerspace_id"]).filter(
        source_kind="payments.document", source_id=str(identity["document_id"]), event="document_issued",
        recipient_id=identity["recipient_id"], dedup_key=identity["intent_key"],
    )
    logs = scoped(EmailLog, identity["makerspace_id"]).filter(
        event="document_issued", recipient_id=identity["recipient_id"],
    ).filter(
        Q(source_kind__in=["notification.direct", "notification.envelope"], source_id__in=envelopes.values("pk"))
        | Q(source_kind="payments.document", source_id=identity["document_id"],
            source_metadata__p2_direct=identity["intent_key"]),
    ).order_by("pk")
    permanent = logs.filter(status="skipped").exclude(error__in=["", *DISABLED_EMAIL_REASONS]).first()
    if permanent:
        return {"state": "skipped_permanent", "reason": permanent.error, "email_log": permanent}
    # Failure changes retry authority, never the identity that already reserved mail.
    # In particular a non-retryable timeout can still have uncertain acceptance.
    attempted = logs.filter(status__in=["pending", "sending", "sent", "failed"]).first()
    leg = scoped(NotificationDelivery, identity["makerspace_id"]).filter(envelope__in=envelopes, channel="email").first()
    if attempted or leg:
        return {"state": "sent", "email_log": attempted,
                "owner_kind": "envelope" if leg else "direct", "owner_id": leg.pk if leg else attempted.pk}
    disabled = logs.filter(status="skipped", error__in=DISABLED_EMAIL_REASONS).first()
    marker = next((row.routing_snapshot.get("_disabled_dispatch") for row in envelopes
                   if row.routing_snapshot.get("_disabled_dispatch") in DISABLED_EMAIL_REASONS), "")
    if disabled or marker:
        return {"state": "skipped_disabled", "reason": disabled.error if disabled else marker, "email_log": disabled}
    # Even an unprocessed legacy row is ambiguous. Only document issuance proves initial permission.
    if logs.exists() or envelopes.exists() or not fresh:
        return {"state": "unknown_legacy"}
    if reason:
        return {"state": "skipped_disabled" if reason in DISABLED_EMAIL_REASONS else "skipped_permanent", "reason": reason}
    return {"state": "initial_pending"}
