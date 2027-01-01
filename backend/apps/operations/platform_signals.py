"""Safe deployment summaries: no provider errors, secrets or tenant snapshots."""
from apps.operations.cloud_jobs import bounded


from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_noop

from apps.operations.management.commands.run_scheduled_tasks import SCHEDULED_TASKS
from apps.operations.models_scheduling import PeriodicTaskRun
from apps.operations.sweep_isolation import read_summary


def scheduler_progress_stale(last_run, now, cadence_seconds):
    return last_run is None or (now - last_run).total_seconds() > cadence_seconds * 3


def scheduler_snapshot(now=None):
    now = now or timezone.now()
    runs = {row.name: row for row in PeriodicTaskRun.objects.all()}
    results = []
    for name, path, cadence in SCHEDULED_TASKS:
        row = runs.get(name)
        last_run = row.last_run_at if row else None
        state = "ok"
        if row and row.last_error:
            state = "error"
        elif scheduler_progress_stale(last_run, now, cadence * 60):
            state = "warn"
        results.append({
            "name": name, "task": path, "cadence_minutes": cadence,
            "last_run_at": last_run, "status": state,
            "failure": read_summary(row.last_error) if row else None,
        })
    return results


BACKUP_STATUS_LABELS = {
    "never": gettext_noop("Never run"),
    "pending": gettext_noop("Waiting to start"),
    "running": gettext_noop("Running"),
    "promoting": gettext_noop("Finishing"),
    "available": gettext_noop("Succeeded"),
    "complete": gettext_noop("Succeeded"),
    "failed": gettext_noop("Failed"),
    "expired": gettext_noop("Expired by retention"),
    "deployment_backup_requires_host_supervisor": gettext_noop("Run by whoever runs your server"),
}


def backup_status_label(status):
    """Translated display label for a backup status; an unknown value is sentence-cased."""
    from config.locale_resolution import display

    label = BACKUP_STATUS_LABELS.get(status)
    return display(label) if label else str(status).replace("_", " ").capitalize()


def backup_snapshot():
    snapshot = _backup_snapshot()
    snapshot["status_label"] = backup_status_label(snapshot["status"])
    return snapshot


def _backup_snapshot():
    from django.conf import settings
    if settings.SPACEWORKS_DEPLOYMENT_MODE == "managed":
        return {"automatic_enabled": False, "last_success_at": None,
                "status": "deployment_backup_requires_host_supervisor", "started_at": None,
                "finished_at": None, "has_error": False, "files_missing": 0, "cadence_minutes": 1440}
    from apps.backup.lost_files import files_missing
    from apps.backup.models import BackupArchive, PlatformBackupSettings
    from apps.backup.models_runs import BackupRun
    from apps.backup.operator_notice import bucket_emptied

    latest = BackupArchive.objects.filter(
        scope=BackupArchive.Scope.DEPLOYMENT, status=BackupArchive.Status.AVAILABLE,
    ).order_by("-completed_at", "-pk").only("manifest").first()
    config = PlatformBackupSettings.objects.filter(pk=1).first()
    run = BackupRun.objects.order_by("-started_at").first()
    return {
        "automatic_enabled": bool(config and config.automatic_backups_enabled),
        "last_success_at": config.last_success_at if config else None,
        "status": run.status if run else "never",
        "started_at": run.started_at if run else None,
        "finished_at": run.finished_at if run else None,
        "has_error": bool(config and config.last_error),
        "files_missing": files_missing(latest.manifest) if latest else 0,
        "bucket_emptied": bool(latest and bucket_emptied(latest.manifest)),
        "taken_elsewhere": settings.BACKUPS_TAKEN_ELSEWHERE,
        "cadence_minutes": next(c for n, _, c in SCHEDULED_TASKS
                                if n == "scheduled-deployment-backup"),
    }


def offsite_snapshot(visible_ids):
    from apps.audit.models import AuditLog
    from apps.backup.models_offsite import BackupDestination, BackupDestinationUpload

    results = []
    uploads = BackupDestinationUpload.objects.filter(
        Q(scope_snapshot="deployment", makerspace_id_snapshot__isnull=True)
        | Q(scope_snapshot="makerspace", makerspace_id_snapshot__in=visible_ids),
    )
    for destination in bounded.page(BackupDestination.objects.filter(enabled=True, retired_at=None), "offsite-signals"):
        copies = uploads.filter(destination=destination)
        latest = copies.order_by("-created_at").first()
        failing = copies.exclude(state="deleted").filter(
            Q(state="abandoned") | ~Q(last_error_code=""),
        ).exists()
        # Probe results are deployment-global audit events. Do not use the
        # destination's last_error_code: any tenant's upload can set it.
        probe = AuditLog.objects.filter(
            action="backup.destination_probed", target_type="backup.backupdestination",
            target_id=str(destination.pk), makerspace__isnull=True,
        ).order_by("-created_at", "-pk").values_list("meta", flat=True).first()
        probe_failed = bool(probe and probe.get("ok") is False)
        results.append({
            "name": destination.name,
            "state": latest.state if latest else "never",
            "verified_at": latest.verified_at if latest else None,
            "has_error": failing or probe_failed,
        })
    return results
