"""Already-fenced ordinary queue locking, with no downstream account row locks."""
from apps.core.lock_order import lock_makerspace
from .programme_locks import lock_admission_sources


def _fence(event):
    lock_admission_sources(event, event.registrations.values_list("member_id", flat=True))
    event.makerspace = lock_makerspace(event.makerspace_id, role="lock_only")
