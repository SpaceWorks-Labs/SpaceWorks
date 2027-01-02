"""Scheduled coordination for audit batch sealing and anchoring."""
from apps.operations.cloud_jobs import bounded


import logging

from django.conf import settings
from django.db import connection

from apps.audit.anchors import configured_sink
from apps.audit.models import AuditMacKey
from apps.backup.managed.audit_guard import guarded_anchor_sink


logger = logging.getLogger(__name__)
MAX_BATCHES_PER_SCOPE = 4


def is_writable_primary():
    if connection.vendor != "postgresql":
        return False
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT NOT pg_is_in_recovery(), "
            "current_setting('transaction_read_only') = 'off'"
        )
        primary, writable = cursor.fetchone()
    return bool(primary and writable)


def _scope_keys():
    rows = AuditMacKey.objects.order_by("makerspace_id")
    if bounded.active():
        yield from bounded.page(rows, "audit-scopes")
        return
    # A failed retained-session operation discards its connection. Finish each
    # discovery query before entering it, so no server cursor spans that session.
    last_space = 0
    while True:
        page = list(rows.filter(makerspace_id__gt=last_space)[:100])
        if not page:
            break
        yield from page
        last_space = page[-1].makerspace_id
    yield from list(rows.filter(makerspace_id__isnull=True))


def run_audit_attestation():
    # Blank by default: a dormant installation must not fail every scheduled cycle.
    if not getattr(settings, "AUDIT_ATTESTATION_ANCHOR_BACKEND", ""):
        return None
    if not is_writable_primary():
        logger.info("audit_attestation_skipped_non_writable_primary")
        return {"sealed": 0, "failed": 0, "skipped": "non_writable_primary"}
    try:
        sink = guarded_anchor_sink(configured_sink())
    except Exception as exc:  # noqa: BLE001 - scheduled retry handles provider recovery
        logger.exception("audit_attestation_sink_unavailable", extra={"error_class": type(exc).__name__})
        return {"sealed": 0, "failed": 1}
    from apps.audit.batches import (
        AuditSigningKeyRotationPending,
        activate_scope,
        batch_envelope,
        seal_scope,
        scope_session_lock,
        synchronize_anchors,
    )

    result = {"sealed": 0, "failed": 0}
    for scope_key in _scope_keys():
        makerspace_id = scope_key.makerspace_id
        try:
            # Lane D publication takes this same per-scope lock while proving that
            # no immutable anchor exists. Keep activation, synchronization, sealing,
            # and publication inside one serialization window so neither side can
            # win a proof/publish race.
            with scope_session_lock(makerspace_id):
                key = activate_scope(makerspace_id, sink)
                synchronize_anchors(makerspace_id, sink, key)
                for _ in bounded.items(range(MAX_BATCHES_PER_SCOPE)):
                    batch = seal_scope(makerspace_id, key)
                    if batch is None:
                        break
                    sink.publish(batch_envelope(batch))
                    result["sealed"] += 1
                else:
                    bounded.defer()
        except AuditSigningKeyRotationPending:
            logger.info("audit_attestation_rotation_pending", extra={"makerspace_id": makerspace_id})
        except Exception as exc:  # noqa: BLE001 - one failed scope must not stop others
            result["failed"] += 1
            logger.exception(
                "audit_attestation_scope_failed",
                extra={"makerspace_id": makerspace_id, "error_class": type(exc).__name__},
            )
    return result
