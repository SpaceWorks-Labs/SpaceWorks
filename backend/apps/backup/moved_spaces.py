"""A space frozen for a move, or moved out, is not backed up here (decision 2465).

A backup's own short pause is not a move. Paused, read-only and archived spaces stay backable.
"""

from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.tenant_migration.models_source_gate import SourceMigrationGate as Gate


def _closed_by_a_move():
    return Gate.objects.exclude(state=Gate.State.OPEN).exclude(purpose=Gate.Purpose.BACKUP)


def backed_up_here(makerspace):
    """The locked space, or a refusal before any archive row or audit entry exists."""
    if _closed_by_a_move().filter(makerspace_id=makerspace.pk).exists():
        raise ValidationError(gettext(
            "This space is being moved to another server or has already moved, so it is not backed up here."))
    return makerspace


def leaving_ids():
    """The spaces the nightly schedule passes over."""
    return _closed_by_a_move().values("makerspace_id")
