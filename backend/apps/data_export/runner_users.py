"""Bounded account closure reads; retired shells carry no exportable identity."""

from itertools import batched

from django.apps import apps

from .errors import ExportIntegrityError
from apps.backup.capture_managers import every_row

def _read_users(dataset, closure, page_size, deadline, monotonic):
    from .runner import _check_deadline
    model = apps.get_model("accounts.User")
    rows = []
    if dataset.keyset != ("id",):
        raise ExportIntegrityError("global/users.csv must be ordered by id.")
    queryset = every_row(model).filter(retired_at__isnull=True)
    for ids in batched(sorted(closure), page_size):
        _check_deadline(dataset.path, len(rows), deadline, monotonic)
        page = list(queryset.filter(pk__in=ids).order_by("pk"))
        rows.extend(scrub_shell_identities(page))
    _check_deadline(dataset.path, len(rows), deadline, monotonic)
    return rows, len(rows)


def staff_track_user_ids(makerspace_id):
    """People holding a staff-track row in this space, in any status: their roster rows
    travel with the space, so their identities join the export's user closure."""
    from apps.accounts.staff_identity import person_q
    from apps.makerspaces.models import MakerspaceMembership

    return set(every_row(MakerspaceMembership).filter(
        person_q("user__"), makerspace_id=makerspace_id, track=MakerspaceMembership.Track.STAFF,
    ).values_list("user_id", flat=True))


SHELL_BLANKED = ("email", "first_name", "last_name", "display_name", "phone")


def scrub_shell_identities(rows):
    """A merged shell travels with no personal data: an inert id kept for history."""
    from apps.accounts.staff_identity import is_shell

    for row in rows:
        if is_shell(row):
            for name in SHELL_BLANKED:
                setattr(row, name, "")
            row.username = f"merged-account-{row.pk}"
    return rows


def write_user_sidecars(root, user_rows):
    """PORTABLE side files about the user closure: lifecycle and merged-shell aliases."""
    from apps.tenant_migration.portable_shells import write_user_aliases

    from .user_lifecycle import write_user_lifecycle

    write_user_lifecycle(root, user_rows)
    write_user_aliases(root, user_rows)
