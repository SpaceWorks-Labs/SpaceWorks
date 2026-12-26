"""Since when a space's own rows describe what happened here.

After a move or a restore the rows of a space tell what happened on another server or before a backup, and
steps taken there may be missing. A sweep that repeats a lost step asks this first and leaves older work alone.
"""
from django.db.models import Max


def here_since(space):
    """When the space last came from another server or a backup, or None when it never did."""
    from apps.backup.models import DeploymentRecoveryState, MakerspaceRestoreOperation

    from .models import TenantImportJob

    moments = [
        TenantImportJob.objects.filter(
            target_makerspace=space, status=TenantImportJob.Status.COMPLETED).aggregate(at=Max("terminal_at"))["at"],
        MakerspaceRestoreOperation.objects.filter(
            makerspace=space, stage=MakerspaceRestoreOperation.Stage.COMPLETED).aggregate(at=Max("finished_at"))["at"],
    ]
    for row in DeploymentRecoveryState.objects.values_list("quarantined_at", "acknowledged_at"):
        moments += row
    return max((moment for moment in moments if moment is not None), default=None)
