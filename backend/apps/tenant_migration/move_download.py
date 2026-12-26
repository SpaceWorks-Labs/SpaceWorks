"""Which downloads pass a gate or pause that refuses writes (reviews G2-10 and G2-12).

The finished archive of a console move is fetched while the move's own freeze holds the space: handing it out
writes only the export row and its audit. Nothing else is admitted.
"""
from contextlib import nullcontext

from apps.data_export.models import DataExportJob
from apps.space_controls.write_policy import BOTH, permitted
from apps.tenant_migration.models_source_gate import SourceMigrationGate


def holds_own_freeze(job):
    """Whether this is a move archive whose own claim still holds its space."""
    return job.fidelity == "PORTABLE" and SourceMigrationGate.objects.filter(
        makerspace_id=job.makerspace_id, owner_id=job.pk, state=SourceMigrationGate.State.QUIESCED,
    ).exists()


def move_download(match):
    """The download route of a move archive during its own freeze: the gate is held, not refused."""
    if match.view_name != "data-export-download":
        return False
    job = DataExportJob.objects.filter(pk=match.kwargs["job_id"]).first()
    return job is not None and holds_own_freeze(job)


def download_permit(match):
    """A paused space is still backed up, so the backup's download passes the pause."""
    return permitted(BOTH) if match.view_name == "backup-archive-download" else nullcontext()
