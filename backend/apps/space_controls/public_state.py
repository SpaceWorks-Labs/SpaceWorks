"""The public lifecycle state of a space, for the SPA's "paused / closed / moved" screens.

A space's slug is already public (it is in every URL), so confirming that a space is archived or
has moved reveals nothing new. What stays concealed is everything that would not otherwise be
public: a missing space, a space that never went live (importing/aborted) and an archived space
that was hidden from the platform directory all answer ``None`` -- the caller raises one
identical 404 for them. Nothing here exposes a destination: no public forwarding URL is recorded
on the migration handoff (only an opaque deployment id), so a ``moved`` answer carries none.
"""

from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import ACTIVE, SUSPENDED

LiveState = Makerspace.LifecycleState


def public_state(slug: str):
    """``active | paused | archived | moved``, or ``None`` for "answer 404"."""
    space = Makerspace.objects.filter(slug=slug).first()
    if space is None or space.lifecycle_state not in (ACTIVE, SUSPENDED):
        return None
    if space.archived_at is None:
        return "paused" if space.lifecycle_state == LiveState.SUSPENDED else "active"
    if space.hidden_from_central_directory:
        return None
    from apps.tenant_migration.models_protocol import MigratedOutHandoff

    moved = MigratedOutHandoff.objects.filter(source_tenant=space, reopened_at__isnull=True).exists()
    return "moved" if moved else "archived"
