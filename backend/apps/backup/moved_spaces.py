"""A space frozen for a move, or moved out, is not backed up here (decision 2465).

A backup's own short pause is not a move. Paused, read-only and archived spaces stay backable.
"""

from django.db.models import Q
from django.utils import timezone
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
    if _moves().filter(_goes_on(), pk=gate.pk).exists():
        return gettext("This space is being moved to another server, so it is not backed up here.")
    return gettext("A move of this space stopped and it is still paused, so it is not backed up here. "
                   "Finish the move, or reopen the space on its Move a space page.")


def leaving_ids():
    """The spaces a nightly tick passes over: closed to changes for now or for good."""
    return _closed().values("makerspace_id")


def _moves():
    """Frozen for a move, not for a restore (which freezes the same way)."""
    restores = MakerspaceRestoreOperation.objects.values("pk")
    return _closed().filter(purpose=Gate.Purpose.MIGRATION).exclude(owner_id__in=restores)


def _goes_on():
    """The space has moved out, or somebody is still renewing its freeze."""
    return Q(state=Gate.State.MIGRATED_OUT) | Q(lease_expires_at__gt=timezone.now())


def moving_ids():
    """The spaces being moved or moved out: not backed up here, and no missed night."""
    return set(_moves().filter(_goes_on()).values_list("makerspace_id", flat=True))


def stopped_move_ids():
    """The spaces whose move stopped with the freeze still on: no backup, and somebody has to act."""
    return set(_moves().exclude(_goes_on()).values_list("makerspace_id", flat=True))
