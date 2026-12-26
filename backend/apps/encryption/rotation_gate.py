"""A space's keys do not change while its data is being copied, or once it has moved away.

A copy would otherwise hold rows sealed under two keys. A suspended, archived, paused or
read-only space is not refused: a leaked key matters most where nobody is working.
"""

from django.core.exceptions import ValidationError
from django.utils.translation import gettext

from apps.makerspaces.models import Makerspace
from apps.tenant_migration.gate_locks import acquire_shared, holds_shared
from apps.tenant_migration.gate_runtime import has_held_tenant_boundary
from apps.tenant_migration.models_source_gate import SourceMigrationGate


def hold_for_key_change(makerspace_id):
    """Call first in the key change's transaction: no copy can start until it commits."""
    if not (has_held_tenant_boundary(makerspace_id) or holds_shared(makerspace_id)):  # the request holds it
        acquire_shared(makerspace_id)
    state = SourceMigrationGate.objects.filter(makerspace_id=makerspace_id).values_list("state", flat=True).first()
    if state == SourceMigrationGate.State.MIGRATED_OUT:
        raise ValidationError(gettext(
            "This space has moved to another server. Change its keys there."))
    copying = state not in (None, SourceMigrationGate.State.OPEN) or Makerspace.objects.filter(
        pk=makerspace_id, lifecycle_state=Makerspace.LifecycleState.IMPORTING).exists()
    if copying:
        raise ValidationError(gettext(
            "This space's data is being copied, so its keys cannot be changed now. Try again when the copy "
            "has finished."))
