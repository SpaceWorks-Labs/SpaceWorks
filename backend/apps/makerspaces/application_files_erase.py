"""Decision 989: removing application-file bytes (replace, erasure, retention, abandoned uploads).

A row is first MARKED `deleting` inside the caller's transaction, then its objects are deleted and the row removed. A
storage outage between the two leaves the marked row behind, and the hourly sweep finishes it, so bytes never outlive
the row that names them and a row never disappears while its bytes remain. Audit entries carry the question key and a
count only, never a file or a hash.
"""
import logging
from contextlib import suppress
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.core.lock_order import lock_audited_rows, makerspace_write_boundary
from apps.audit import services as audit
from apps.evidence import storage
from apps.makerspaces.limits_usage import free_storage
from apps.makerspaces.models import MembershipApplicationFile as File
from apps.space_controls.write_policy import require_open_space
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from apps.tenant_rls.context import tenant_context
from apps.operations.sweep_isolation import keep_going, note_failure

logger = logging.getLogger(__name__)
TERMINAL = ("expired", "canceled", "revoked")  # a request that never became (or no longer is) a membership


def retention_days():
    return int(getattr(settings, "APPLICATION_FILE_RETENTION_DAYS", 90))


def mark(row, *, reason="replaced", actor=None):
    """Caller holds the row lock. The bytes go after the surrounding transaction commits."""
    if row.state != File.State.DELETING:
        row.state = File.State.DELETING
        row.save(update_fields=["state"])
        audit.record(actor, "membership.application_file_removed", makerspace=row.makerspace,
                     target=row.request, meta={"question": row.question_id, "reason": reason})
    transaction.on_commit(lambda: purge_pending(makerspace_id=row.makerspace_id), robust=True)


def _delete_row(file_id, makerspace_id):
    with require_open_space(), makerspace_write_boundary((makerspace_id,), role="write") as spaces:
        with tenant_context(makerspace_id, label="application_file_delete"):
            row = File.objects.select_for_update().filter(
                pk=file_id, makerspace_id=makerspace_id, state=File.State.DELETING,
            ).first()
            if row is None:
                return False
            final_ok = storage.delete_object(row.object_key)
            staged_ok = storage.delete_object(storage.staging_key(row.object_key))
            if not (final_ok and staged_ok):
                return False
            free_storage(spaces[makerspace_id], row.actual_bytes)
            row.delete()
            return True


def purge_pending(*, makerspace_id=None, limit=200):
    """Delete the objects of every `deleting` row (one space or all); returns how many rows went."""
    rows = File.objects.filter(state=File.State.DELETING).order_by("pk")
    if makerspace_id is not None:
        rows = rows.filter(makerspace_id=makerspace_id)
    else:
        # Frozen tenants cannot be processed by a cross-tenant sweep. Leave their
        # receipts in custody and let the locked delete recheck admission as usual.
        frozen = SourceMigrationGate.objects.exclude(state=SourceMigrationGate.State.OPEN)
        rows = rows.exclude(makerspace_id__in=frozen.values("makerspace_id"))
    done = 0
    for file_id, tenant_id in list(rows.values_list("pk", "makerspace_id")[:limit]):
        try:
            done += bool(_delete_row(file_id, tenant_id))
        except (SourceMigrationGateClosed, NotFound):
            continue
        except Exception as exc:  # noqa: BLE001 -- storage trouble is retried by the sweep; it never fails the request
            note_failure("makerspaces.purge_pending", exc)
            logger.warning("application_file_delete_failed", extra={"file_id": file_id})
    return done


def erase(rows, *, reason, actor=None):
    """Mark every given row (any state) and delete now. Returns the number of rows marked."""
    marked = 0
    with transaction.atomic():
        for row in list(lock_audited_rows(rows, role="write")):
            mark(row, reason=reason, actor=actor)
            marked += 1
    return marked


def erase_for_request(request, *, reason):
    return erase(File.objects.filter(request=request), reason=reason)


def erase_for_user(makerspace_id, user, *, reason):
    """Every file this person uploaded in the space (attached, ready or half-finished)."""
    return erase(File.objects.filter(makerspace_id=makerspace_id, owner=user), reason=reason)


def run_sweep(now=None):
    """Hourly: drop abandoned uploads, drop files of applications that ended, finish pending deletions."""
    now = now or timezone.now()
    stale = File.objects.filter(state=File.State.READY, request__isnull=True, expires_at__lt=now)
    ended = File.objects.filter(state=File.State.ATTACHED, request__state__in=TERMINAL,
                                request__updated_at__lt=now - timedelta(days=retention_days()))
    tenants = list((stale | ended).order_by("makerspace_id").values_list("makerspace_id", flat=True).distinct())
    marked = 0
    for tenant_id in tenants:
        # One space that fails never keeps the files of the others, nor the pending deletions below.
        with (keep_going("makerspaces.application_file_sweep", makerspace_id=tenant_id),
              suppress(SourceMigrationGateClosed, NotFound),
              require_open_space(), makerspace_write_boundary((tenant_id,), role="write"),
              tenant_context(tenant_id, label="application_file_sweep")):
            found = 0
            for rows, reason in ((stale, "abandoned"), (ended, "retention")):
                for row in rows.filter(makerspace_id=tenant_id).order_by("pk").select_for_update(of=("self",)):
                    mark(row, reason=reason)
                    found += 1
            marked += found
    return {"marked": marked, "deleted": purge_pending()}
