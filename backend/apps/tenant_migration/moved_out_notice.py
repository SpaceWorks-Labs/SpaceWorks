"""What a superadmin is told before deleting a space that moved to another server (backend-B07-r8 F1).

The old server cannot ask the new one whether the space runs there, so it names that server and asks the person.
It never blocks: after a finished move the copy here is meant to go.
"""
from django.utils.translation import gettext

from .models_protocol import MigratedOutHandoff


def moved_out(space):
    """Where the space went and when, or None when no move is open."""
    row = MigratedOutHandoff.objects.filter(
        source_tenant=space, state=MigratedOutHandoff.State.MIGRATED_OUT, reopened_at__isnull=True,
    ).select_related("pairing").first()
    if row is None:
        return None
    return {"server": row.target_deployment_id, "fingerprint": row.pairing.target_fingerprint, "moved_at": row.migrated_out_at}


def moved_out_lines(space):
    """The same as sentences, for the Django admin."""
    told = moved_out(space)
    if told is None:
        return []
    return [gettext("This space moved to another server: %(server)s, fingerprint %(fingerprint)s.") % told,
            gettext("First make sure that it is switched on there. Until then this may be the only complete copy.")]
