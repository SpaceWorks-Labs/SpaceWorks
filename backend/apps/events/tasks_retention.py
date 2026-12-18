"""Narrow byte-retention boundary; never grants workflow or publication authority.

Only expiry/cleanup callers use this boundary. It deliberately doesn't install a
source-gate override: ordinary commands continue to refuse frozen sources. The
shared source lock still serializes migration state changes with cleanup, while
recovery quarantine always refuses retention mutations.
"""
from contextlib import contextmanager

from django.db import transaction

from apps.backup.models import DeploymentRecoveryState
from apps.events.services_core import lock_event_parent
from apps.events.models_event import Event
from apps.events.programme_locks import fences
from apps.tenant_migration.gate_locks import shared_boundary


def require_retention_ready(makerspace_id):
    if not DeploymentRecoveryState.objects.filter(pk=1, mode=DeploymentRecoveryState.Mode.NORMAL).exists():
        raise RuntimeError("Retention is unavailable during deployment recovery.")


@contextmanager
def _retention_event(event_id):
    """Internal cleanup primitive. No actor, permissions, callback or bypass token."""
    seed = Event.objects.only("makerspace_id", "series_id").get(pk=event_id)
    host_id = seed.makerspace_id
    with shared_boundary(host_id):
        require_retention_ready(host_id)
        with transaction.atomic(), fences(tenant_ids=(host_id,), account_ids=()):
            event = lock_event_parent(seed, strength="update", role="lock_only").first()
            if event is None:
                raise RuntimeError("Retention scope changed; retry.")
            require_retention_ready(host_id)
            yield event
