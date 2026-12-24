"""Starting a space move needs the same open personal-data window as exporting it (decision 2235).

The archive holds everyone's data and the superadmin supplies the key that opens it. The window is
checked when the move is started and again by the worker, before the space is frozen, so a window
that closes in the queue leaves nothing to undo. Once the archive is being built the window is not
asked for again, so the later steps of a move, and its recovery, never depend on it.
"""
from django.utils.translation import gettext

from apps.accounts.pii_presentation import pii_visible
from apps.data_export.pii_window import require_export_window

from .gate_runtime import http_boundary_tenant_write


class MoveWindowClosed(RuntimeError):
    """The window closed while the export waited for a worker."""

    code = "pii_access_required"

    def __init__(self):
        super().__init__(gettext("Open personal data access for this space first."))


def require_move_window(actor, move):
    """Refuse and audit. The self-host route names no space, so the refusal row passes its gate here."""
    if not pii_visible(actor, move.makerspace_id):
        with http_boundary_tenant_write(move.makerspace_id):
            require_export_window(actor, move.makerspace, "move", move)


def require_window_still_open(actor, makerspace_id):
    if not pii_visible(actor, makerspace_id):
        raise MoveWindowClosed()
