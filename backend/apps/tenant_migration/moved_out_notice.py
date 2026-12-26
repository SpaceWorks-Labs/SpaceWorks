"""What a superadmin is told before deleting a space that moved to another server (backend-B07-r8 F1).

The old server cannot ask the new one whether the space runs there, so it names that server and asks the person.
After a finished move the copy here is meant to go, so it only has to be confirmed (``require_confirmed``), also by a
dialog that was opened before the move and by a direct API call.
"""
from django.core.exceptions import ValidationError
from django.utils.translation import gettext

from .models_protocol import MigratedOutHandoff


class MovedSpaceUnconfirmed(ValidationError):
    """Typed 409 `space_moved_unconfirmed`; ``moved_out`` says where the space went, so a dialog can show it and ask."""

    code = "space_moved_unconfirmed"

    def __init__(self, told):
        self.moved_out = {**told, "moved_at": told["moved_at"].isoformat()}
        super().__init__(gettext("This space moved to another server: %(server)s, fingerprint %(fingerprint)s. Nothing was "
                                 "deleted or scheduled. First make sure that it is switched on there, then confirm that.")
                         % told, code=self.code)


def require_confirmed(space, confirmed):
    """Refuse to delete, or to plan to delete, a moved space until the person says that they know. `space`: the locked row."""
    told = None if confirmed else moved_out(space)
    if told is not None:
        raise MovedSpaceUnconfirmed(told)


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
