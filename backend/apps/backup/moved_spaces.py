"""A space frozen for a move, or moved out, is not backed up here (decision 2465).

A backup's own short pause is not a move. Paused, read-only and archived spaces stay backable.
"""

from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.backup.models import MakerspaceRestoreOperation
from apps.tenant_migration.models_source_gate import SourceMigrationGate as Gate


def _closed():
    """Frozen by anything but a backup's own short pause."""
    return Gate.objects.exclude(state=Gate.State.OPEN).exclude(purpose=Gate.Purpose.BACKUP)


def backed_up_here(makerspace):
    """The locked space, or a refusal naming its reason, before any archive row or audit entry exists."""
    gate = _closed().filter(makerspace_id=makerspace.pk).first()
    if gate is not None:
        raise ValidationError(_why_not(gate))
    return makerspace


def _why_not(gate):
    if gate.purpose == Gate.Purpose.COPY_CAPTURE:
        return gettext("A copy of this space is being made, so it cannot be backed up until that has finished.")
    if MakerspaceRestoreOperation.objects.filter(pk=gate.owner_id).exists():  # a restore freezes as a move does
        return gettext("This space is being restored from a backup, so it cannot be backed up until that has "
                       "finished.")
    if gate.state == Gate.State.MIGRATED_OUT:
        return gettext("This space has moved to another server, so it is not backed up here.")
    return gettext("This space is being moved to another server, so it is not backed up here.")


def leaving_ids():
    """The spaces a nightly tick passes over: closed to changes for now or for good."""
    return _closed().values("makerspace_id")


def moving_ids():
    """The spaces being moved or moved out: not backed up here, and no missed night."""
    restores = MakerspaceRestoreOperation.objects.values("pk")
    return set(_closed().filter(purpose=Gate.Purpose.MIGRATION).exclude(owner_id__in=restores)
               .values_list("makerspace_id", flat=True))
