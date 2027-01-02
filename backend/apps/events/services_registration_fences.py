"""Already-fenced ordinary queue locking, with no downstream account row locks."""
from django.utils.translation import gettext

from apps.core.lock_order import lock_makerspace
from .programme_locks import lock_admission_sources


def _fence(event):
    lock_admission_sources(event, event.registrations.values_list("member_id", flat=True))
    event.makerspace = lock_makerspace(event.makerspace_id, role="lock_only")


def require_seen_version(registration, expected):
    """A decision names the registration as staff saw it; answers changed since then are read first (decision 2331)."""
    if expected not in (None, registration.version):
        from .programme.commands import ProgrammeConflict
        raise ProgrammeConflict("stale_version", gettext(
            "This registration changed after you opened the list. Read the answers again, then approve."),
                                current_version=registration.version)
