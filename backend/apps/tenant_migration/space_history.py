"""Since when a space's own rows describe what happened here.

After a move or a restore the rows of a space tell what happened on another server or before a backup, and
steps taken there may be missing. A sweep that repeats a lost step asks this first and leaves older work alone.
"""
from datetime import datetime, timezone

from django.db.models import DateTimeField, Exists, Max, OuterRef, Value
from django.db.models.functions import Coalesce

LONG_AGO = datetime(1970, 1, 1, tzinfo=timezone.utc)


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


def only_from_here(rows, field):
    """`rows` of many spaces (each with a `makerspace_id`) without those whose `field` is from before their space
    came here. A row without that time counts as older."""
    from apps.backup.models import DeploymentRecoveryState, MakerspaceRestoreOperation

    from .models import TenantImportJob

    when = Coalesce(OuterRef(field), Value(LONG_AGO, output_field=DateTimeField()))
    space = OuterRef("makerspace_id")
    rows = rows.exclude(Exists(TenantImportJob.objects.filter(
        target_makerspace=space, status=TenantImportJob.Status.COMPLETED, terminal_at__gt=when))).exclude(
        Exists(MakerspaceRestoreOperation.objects.filter(
            makerspace=space, stage=MakerspaceRestoreOperation.Stage.COMPLETED, finished_at__gt=when)))
    for column in ("quarantined_at", "acknowledged_at"):
        rows = rows.exclude(Exists(DeploymentRecoveryState.objects.filter(**{f"{column}__gt": when})))
    return rows
