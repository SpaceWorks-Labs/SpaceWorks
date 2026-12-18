"""Atomic lifecycle transitions reserved for tenant import orchestration."""

from django.utils.translation import gettext
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.core.lock_order import lock_makerspace
from apps.makerspaces.models import Makerspace


@transaction.atomic
def activate_imported_makerspace(makerspace_id: int) -> Makerspace:
    """Publish a fully materialized import as one locked state transition."""
    makerspace = lock_makerspace(makerspace_id, role="lock_only")
    if makerspace.lifecycle_state != Makerspace.LifecycleState.IMPORTING:
        raise ValidationError(gettext("Only an importing makerspace can be activated."))
    makerspace.lifecycle_state = Makerspace.LifecycleState.ACTIVE
    makerspace.save(update_fields=["lifecycle_state", "updated_at"])
    return makerspace
