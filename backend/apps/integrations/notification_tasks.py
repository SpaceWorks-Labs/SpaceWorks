"""Recoverable outbox worker; the periodic sweeper also recovers broker outages."""
import logging
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.db.models import CharField, Exists, OuterRef, Q
from django.db.models.functions import Cast, Coalesce
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.core.lock_order import lock_makerspaces
from apps.core.makerspace_admission import paused_outbox_retry_write
from apps.makerspaces.models import Makerspace
from apps.operations.cloud_jobs import bounded
from apps.operations.cloud_jobs.contracts import BudgetExpired, GuardLost
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed, SourceMigrationGateUnavailable
from apps.tenant_migration.models_source_gate import SourceMigrationGate

from .models_contract import NotificationDelivery, NotificationEnvelope
from .notification_cutover import guarded
from .notification_wa_callback_apply import (
    WHATSAPP_FALLBACK_PENDING,
    reserve_pending_fallback,
)

logger = logging.getLogger(__name__)
REFUSAL_DELAY = timedelta(minutes=5)


@shared_task
@guarded(sending=True)
def deliver_envelope(envelope_id):
    bounded.check()
    from apps.tenant_migration.gate_runtime import http_boundary_tenant_write
    envelope = NotificationEnvelope.objects.filter(pk=envelope_id).first()
    if envelope is None:
        return
    if envelope.available_at and envelope.available_at > timezone.now():
        return
    try:
        # Refuse an already-published freeze before waiting for its lock.
        with http_boundary_tenant_write(envelope.makerspace_id):
            from apps.separability.registry import runtime_active

            if runtime_active("events"):
                from apps.events.paused_host import hold

                if hold(envelope):
                    return
            if envelope.source_kind in {"events.lifecycle", "events.grant_staff", "event.stage_form"}:
                if runtime_active("events"):
                    from apps.events.notification_sources import deliver_addressed

                    return deliver_addressed(envelope, lambda: _deliver_ready_envelope(envelope))
            return _deliver_ready_envelope(envelope)
    except (BudgetExpired, GuardLost):
        raise
    except Exception as exc:
        _defer_failed_envelope(envelope, exc)


def _deliver_ready_envelope(envelope):
    from .notification_delivery import ensure_deliveries, fallback_if_exhausted, send
    from .notification_outbox import mark_processed, ready
    if envelope.source_kind == "legacy.lifecycle":
        if envelope.processed_at is None:
            from .notification_legacy import recover
            recover(envelope)
        return
    if envelope.routing_snapshot.get(WHATSAPP_FALLBACK_PENDING) is True:
        reserve_pending_fallback(envelope)
    if envelope.processed_at and not runnable_deliveries(envelope.deliveries.all()).exists():
        return
    if not ready(envelope):
        return
    if envelope.timing_policy == "digest":
        from .notification_digest import collect_digest
        collect_digest(envelope)
        return
    ensure_deliveries(envelope)
    for row in bounded.items(envelope.deliveries.all()):
        send(row.pk)
    fallback_if_exhausted(envelope)
    from .reminder_routing import is_single_route
    if is_single_route(envelope):
        fresh = envelope.deliveries.filter(attempt_count=0, state="retrying")
    else:
        fresh = envelope.deliveries.filter(channel="email", attempt_count=0)
    for row in bounded.items(fresh):
        send(row.pk)
    bounded.check()
    mark_processed(envelope)


def _defer_failed_envelope(envelope, exc):
    logger.warning("notification_contract_delivery_failed",
                   extra={"envelope_id": envelope.pk, "error_class": type(exc).__name__})
    # The delivery transaction has unwound. Update only scheduler metadata and
    # preserve any newer schedule or completion set by another worker.
    try:
        with paused_outbox_retry_write(envelope.makerspace_id), transaction.atomic():
            lock_makerspaces((envelope.makerspace_id,), role="write", pii_tenants=())
            NotificationEnvelope.objects.filter(
                pk=envelope.pk, makerspace_id=envelope.makerspace_id,
                available_at=envelope.available_at, processed_at=envelope.processed_at,
            ).update(available_at=timezone.now() + REFUSAL_DELAY)
    except (SourceMigrationGateClosed, SourceMigrationGateUnavailable, NotFound):
        # The sweep will reconsider the unchanged schedule when the source can admit writes.
        return


def runnable_deliveries(rows):
    now = timezone.now()
    return rows.exclude(state="held").filter(
        Q(claim_until__isnull=True) | Q(claim_until__lte=now),
    ).filter(
        Q(state="retrying", next_attempt_at__isnull=True)
        | Q(state="retrying", next_attempt_at__lte=now) | Q(claim_until__lte=now))


@shared_task
def sweep_notification_outbox():
    from .operation_failure_policy import sweep as sweep_attention
    try:
        sweep_attention()
    except (BudgetExpired, GuardLost):
        raise
    except Exception as exc:
        logger.warning("operation_attention_sweep_unavailable", extra={"failure_type": type(exc).__name__})
    from django.apps import apps
    if apps.is_installed("apps.notifications"):
        from apps.notifications.browser_firebase_delivery import sweep_pending
        try:
            sweep_pending()
        except (BudgetExpired, GuardLost):
            raise
        except Exception:
            logger.exception("browser_firebase_recovery_failed")
    from .notification_ingress import recover
    try:
        recover()
    except (BudgetExpired, GuardLost):
        raise
    except Exception as exc:
        logger.warning("notification_ingress_recovery_unavailable", extra={"failure_type": type(exc).__name__})
    from .stale_pending import recover as recover_waiting
    try:
        if timezone.now().minute % 10 == 0:  # these rows are 20 minutes old at least: no need to look each minute
            recover_waiting()
    except (BudgetExpired, GuardLost):
        raise
    except Exception as exc:
        logger.warning("stale_delivery_recovery_unavailable", extra={"failure_type": type(exc).__name__})
    from .notification_media import cleanup_grants
    try:
        cleanup_grants()
    except (BudgetExpired, GuardLost):
        raise
    except Exception as exc:
        logger.warning("notification_media_cleanup_unavailable", extra={"failure_type": type(exc).__name__})
    now = timezone.now()
    legs = NotificationDelivery.objects.filter(envelope_id=OuterRef("pk"))
    from .models_document_email import DocumentEmailIntent
    # Only persisted initial/approved permission admits held-only document work.
    # This schedules a worker; reservation still enters the common locked decision.
    pending_documents = DocumentEmailIntent.objects.filter(
        makerspace_id=OuterRef("makerspace_id"), recipient_id=OuterRef("recipient_id"),
        intent_key=OuterRef("dedup_key"), state__in=["initial_pending", "recovery_approved"],
    ).annotate(document_source_id=Cast("document_id", CharField())).filter(
        document_source_id=OuterRef("source_id"))
    # Oldest due work wins even if a sweep runs after the retry delay elapsed.
    due = NotificationEnvelope.objects.filter(
        Q(available_at=None) | Q(available_at__lte=now),
        makerspace__lifecycle_state=Makerspace.LifecycleState.ACTIVE,
        makerspace__archived_at__isnull=True,
    ).exclude(
        makerspace__source_migration_gate__state__in=[
            SourceMigrationGate.State.DRAINING, SourceMigrationGate.State.QUIESCED,
            SourceMigrationGate.State.MIGRATED_OUT,
        ],
    ).exclude(Q(source_kind="legacy.lifecycle", message_body="") & ~Q(context__has_key="fanout")).alias(
        has_legs=Exists(legs), has_unheld_legs=Exists(legs.exclude(state="held")),
        runnable=Exists(runnable_deliveries(legs)),
        pending_document=Exists(pending_documents),
    ).filter(
        Q(processed_at=None, has_legs=False) | Q(processed_at=None, has_unheld_legs=True) | Q(runnable=True)
        | Q(**{f"routing_snapshot__{WHATSAPP_FALLBACK_PENDING}": True})
        | Q(processed_at=None, source_kind="payments.document", event="document_issued", pending_document=True),
    ).order_by(Coalesce("available_at", "created_at"), "pk")[:200]
    for envelope in due:
        try:
            if envelope.source_kind == "payments.document" and envelope.event == "document_issued":
                from .document_email_state import decide, envelope_identity
                decide(**envelope_identity(envelope), event="inspect")
            deliver_envelope.delay(envelope.pk)
        except (BudgetExpired, GuardLost):
            raise
        except Exception as exc:
            _defer_failed_envelope(envelope, exc)
