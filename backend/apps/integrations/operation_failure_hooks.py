"""Adapters translate durable outcomes to redacted incidents, never provider errors."""
from .mail_retry_policy import HANDED_OVER
from .operation_failure_policy import safely


def delivery(row):
    if row.historical or row.envelope.source_kind in {"migration.history", "operations.attention"}:
        return
    if row.channel in {"email", "in_app"}:
        return  # EmailLog owns email failures; inbox is not an external integration.
    if row.state not in {"failed", "accepted", "sent", "delivered", "read"}:
        return  # Held/unknown outcomes are never treated as proven failures.
    if row.state == "failed" and row.retryable:
        return
    if row.last_error == "quota_exceeded":
        return  # the separate 80/100 out-of-band quota receipt owns this warning
    safely(space=row.makerspace, integration=f"{row.channel}:{row.integration_identity}:{row.integration_generation}",
        kind="delivery", source=row, recovered=row.state != "failed")


def email(log):
    if log.source_kind == "notification.envelope" and log.source_metadata.get("canonical_acceptance") in {"sending", "unknown"}:
        return  # Unknown acceptance is reconciliation work, never a proven failure/recovery.
    if log.source_kind == "operations.attention":
        return
    if log.source_kind == "notification.envelope":
        from .models_contract import NotificationEnvelope
        if NotificationEnvelope.objects.filter(pk=log.source_id, source_kind="operations.attention").exists():
            return
    if log.status not in {"failed", "sent"}:
        return
    # The broken provider is identified without its credentials, mailbox or error.
    safely(space=log.makerspace, integration=f"email:{log.connection_kind}", kind="delivery",
        source=log, recovered=log.status == "sent",
        cause="mail_unconfirmed" if log.error == HANDED_OVER else "")


def room(log):
    if log.status not in {"failed", "sent"}:
        return
    safely(space=log.makerspace, integration=f"room:{log.channel}:{log.destination_id or 0}", kind="delivery",
        source=log, recovered=log.status == "sent")


def fanout(envelope):
    state = envelope.context.get("fanout", {}).get("state")
    if state not in {"dead", "done"}:
        return
    safely(space=envelope.makerspace, integration="notification_fanout", kind="fanout",
        event="fanout_dead", source=envelope, recovered=state == "done")


def backup(run):
    if run.status not in {"failed", "complete", "available"}:
        return
    recovered = run.status != "failed"
    one_space = getattr(run, "scope", "deployment") == "makerspace"
    # Two incidents: a good backup of one space must not close the alert for the whole
    # platform's failed backup, nor for another space whose backups still fail.
    if one_space and recovered and _space_backups_still_failing():
        return
    if one_space:
        safely(integration="space_backups", kind="backup", event="space_backup_failed", source=run,
            recovered=recovered, about_space=run.makerspace_id)
    else:
        safely(integration="deployment_backup", kind="backup", event="backup_failed", source=run, recovered=recovered)


def _space_backups_still_failing():
    from django.db.models import Exists, OuterRef
    from apps.backup.models import BackupArchive
    from apps.makerspaces.servability import servable_queryset
    later = BackupArchive.objects.filter(makerspace_id=OuterRef("makerspace_id"), scope="makerspace",
        status="available", created_at__gt=OuterRef("created_at"))
    return BackupArchive.objects.filter(~Exists(later), scope="makerspace", status="failed",
        makerspace__in=servable_queryset()).exists()


def scheduled_backup_not_started(cause):
    """The nightly run could not even open, so there is no failed run row to report: ``cause`` says why."""
    safely(integration="deployment_backup", kind="backup", event="backup_failed", cause=cause)


def tenant_import(job):
    if job.status not in {"failed", "completed"}:
        return
    safely(integration="tenant_import", kind="import", event="tenant_import_failed", source=job,
        recovered=job.status == "completed")


def evidence(state, space, *, recovered=False):
    from apps.makerspaces.servability import is_servable
    # An archived space finishes a started expiry, so its alert opens and closes too.
    safely(space=space, integration="evidence_storage", kind="cleanup", event="evidence_cleanup_failed",
        source=state, recovered=recovered, archived_cleanup=not is_servable(space))


def evidence_receipt(receipt, *, recovered=False):
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.servability import is_servable
    space = Makerspace.objects.filter(pk=receipt.source_makerspace_id_snapshot).first()
    if space and not is_servable(space):
        space = None
    safely(space=space, integration="evidence_receipt_storage", kind="cleanup", event="evidence_cleanup_failed",
        source=receipt, recovered=recovered)
