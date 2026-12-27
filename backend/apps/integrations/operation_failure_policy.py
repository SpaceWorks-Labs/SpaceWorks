"""Append-only incident receipts: first failure, six-hour cooldown, 24-hour escalation.

The incident lock is independent of the broken integration. Recovery closes the
incident; an old failed delivery cannot start a new incident when replayed.
"""
import logging
from datetime import timedelta
from hashlib import sha256
from django.db import connection, transaction
from django.utils import timezone
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.core.lock_order import enter_pii_fence, lock_makerspace_rows, lock_makerspaces
from apps.operations.sweep_isolation import note_failure

logger = logging.getLogger(__name__)
COOLDOWN = timedelta(hours=6)
ESCALATE = timedelta(hours=24)
SOURCE = "operations.attention"


def _lock(space, key, *, archived_cleanup=False):
    # The audit FK needs level 2 before the per-incident serialization.
    tenant_ids = (space.pk,) if space is not None else ()
    enter_pii_fence(tenant_ids)
    if archived_cleanup:
        list(lock_makerspace_rows(tenant_ids, role="write", no_key=True, archived_cleanup=tenant_ids))
    else:
        lock_makerspaces(tenant_ids, role="write", for_pii=True)
    digest = sha256(f"attention:{space.pk if space else 'platform'}:{key}".encode()).digest()
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [int.from_bytes(digest[:8], "big", signed=True)])


def _rows(space, key):
    from apps.accounts import rbac
    rows = (rbac.scope_notification_policy(AuditLog.objects.all(), makerspace_id=space.pk)
            if space else AuditLog.objects.filter(makerspace__isnull=True))
    return rows.filter(meta__incident_key=key)


def _queue(incident, *, escalation=False, cause=""):
    from .operation_failure_notifications import queue
    receipt = audit.record(None, "operations.failure_alerted", makerspace=incident.makerspace,
        meta={**incident.meta, "incident_id": incident.pk, "escalation": escalation,
              **({"cause": cause} if cause else {})})
    queue(receipt)
    return receipt


@transaction.atomic
def observe(*, space=None, integration, kind, event="delivery_attention_required", source=None, recovered=False,
            about_space=None, cause="", archived_cleanup=False, closed_reason=""):
    """``about_space`` names the space a platform alert is about; the space itself is not told.

    ``cause`` is a key of ``operational_notice_settings.CAUSES``: why it happened, when no failed row says so.
    ``archived_cleanup`` is for work an archived space still has to finish; the caller holds that space already.
    """
    from .notification_catalog_operations import EVENTS, PLATFORM_EVENTS
    if event not in EVENTS + PLATFORM_EVENTS or event == "quota_warning":
        raise ValueError("Unknown operational failure event")
    key = sha256(f"{integration}:{kind}".encode()).hexdigest()
    _lock(space, key, archived_cleanup=archived_cleanup)
    rows = _rows(space, key)
    latest = rows.filter(action__in=["operations.failure_opened", "operations.failure_recovered"]).order_by("-pk").first()
    opened = latest if latest and latest.action == "operations.failure_opened" else None
    if recovered:
        if opened:
            return audit.record(None, "operations.failure_recovered", makerspace=space,
                meta={"incident_key": key, "incident_id": opened.pk, "closed_reason": closed_reason})
        return None
    identity = (f"{source._meta.label_lower}:{source.pk}:" + str(getattr(source, "attempt_count",
        getattr(source, "attempts", getattr(source, "run_attempt", ""))))) if source is not None else ""
    if identity and rows.filter(action="operations.failure_observed", meta__source_identity=identity).exists():
        return opened
    if opened is None:
        # A replay of already handled terminal work must not reopen a recovered incident.
        if identity and rows.filter(action="operations.failure_opened", meta__source_identity=identity).exists():
            return None
        opened = audit.record(None, "operations.failure_opened", makerspace=space,
            meta={"incident_key": key, "event": event, "source_identity": identity,
                  **({"about_space_id": about_space} if about_space else {})})
    if identity:
        audit.record(None, "operations.failure_observed", makerspace=space,
            meta={"incident_key": key, "incident_id": opened.pk, "source_identity": identity})
    notices = rows.filter(action="operations.failure_alerted", meta__incident_id=opened.pk)
    previous = notices.filter(meta__escalation=False).order_by("-pk").first()
    now = timezone.now()
    from .operational_notice_settings import timing
    cooldown, escalation = timing()
    if previous is None or now - previous.created_at >= cooldown:
        _queue(opened, cause=cause)
    if now - opened.created_at >= escalation and not notices.filter(meta__escalation=True).exists():
        _queue(opened, escalation=True)
    return opened


def is_open(space, integration, kind):
    """Whether this incident is still open."""
    key = sha256(f"{integration}:{kind}".encode()).hexdigest()
    latest = _rows(space, key).filter(
        action__in=["operations.failure_opened", "operations.failure_recovered"]).order_by("-pk").first()
    return bool(latest and latest.action == "operations.failure_opened")


def safely(**kwargs):
    # Savepoint keeps an alert failure from poisoning the owning workflow transaction.
    try:
        with transaction.atomic():
            return observe(**kwargs)
    except Exception as exc:
        logger.warning("operation_attention_unavailable", extra={"failure_type": type(exc).__name__})


def sweep(limit=100):
    """Escalation does not depend on another failing send arriving after 24 hours."""
    from apps.accounts import rbac
    from .operational_notice_settings import timing
    _, escalation = timing()
    from django.db.models import CharField, Exists, OuterRef
    from django.db.models.fields.json import KeyTextTransform
    from django.db.models.functions import Cast
    # Compare text to text: PostgreSQL cannot compare a JSONB scalar to bigint.
    related = AuditLog.objects.alias(incident_id_text=KeyTextTransform("incident_id", "meta")).filter(
        incident_id_text=Cast(OuterRef("pk"), CharField()))
    settled = related.filter(action="operations.failure_recovered")
    escalated = related.filter(action="operations.failure_alerted", meta__escalation=True)
    tenant_rows = rbac.scope_for_scheduled_work(AuditLog.objects.all())
    from django.db.models import Q
    rows = AuditLog.objects.filter(Q(pk__in=tenant_rows.values("pk")) | Q(makerspace__isnull=True)).filter(
        action="operations.failure_opened", created_at__lte=timezone.now() - escalation).order_by("pk")
    rows = rows.alias(recovered=Exists(settled), escalated=Exists(escalated)).filter(recovered=False, escalated=False)
    from apps.operations.cloud_jobs import bounded, rotation
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    counts = {"skipped": 0}
    # In turn: an incident whose alert keeps failing stays open and must not hold back the later ones.
    for incident in bounded.items(rotation.batch(rows, "operation-escalation", limit)):
        try:
            if incident.makerspace_id is None:
                _escalate(incident)
                continue
            with fanout_tenant_write(incident.makerspace_id, operation="notification_failure_escalation", counts=counts) as allowed:
                if not allowed:
                    continue
                _escalate(incident)
        except Exception as exc:
            note_failure("integrations.escalation_sweep", exc)
            logger.warning("operation_escalation_unavailable", extra={"failure_type": type(exc).__name__})
    return counts


@transaction.atomic
def _escalate(incident):
    _lock(incident.makerspace, incident.meta["incident_key"])
    related = _rows(incident.makerspace, incident.meta["incident_key"])
    if related.filter(action="operations.failure_recovered", meta__incident_id=incident.pk).exists():
        return
    if not related.filter(action="operations.failure_alerted", meta__incident_id=incident.pk,
            meta__escalation=True).exists():
        _queue(incident, escalation=True)


def quota_warning(space, key, period, used, limit):
    try:
        with transaction.atomic():
            return _quota_warning(space, key, period, used, limit)
    except Exception as exc:
        logger.warning("quota_attention_unavailable", extra={"failure_type": type(exc).__name__})


def _quota_warning(space, key, period, used, limit):
    if limit is None or limit < 0:
        return
    incident_key = sha256(f"quota:{key}:{period}".encode()).hexdigest()
    _lock(space, incident_key)
    for threshold in (80, 100):
        if limit == 0 and threshold == 80:
            continue
        if used * 100 < limit * threshold or _rows(space, incident_key).filter(
            action="operations.quota_warning", meta__threshold=threshold).exists():
            continue
        receipt = audit.record(None, "operations.quota_warning", makerspace=space,
            meta={"incident_key": incident_key, "event": "quota_warning", "threshold": threshold,
                  "period": str(period), "quota_key": key})
        from .operation_failure_notifications import queue
        queue(receipt)
