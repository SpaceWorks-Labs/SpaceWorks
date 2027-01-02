"""Blockers in a space that neither the person nor its staff can change now (decision 2350).

The text names the operator only where the operator really ends the block; the steps are in
docs/privacy-account-deletion.md, "When a closed space blocks a deletion".
"""

from django.utils.translation import gettext

from apps.makerspaces.models import Makerspace
from apps.tenant_migration.models_source_gate import SourceMigrationGate

MOVED, CANCELLED, ARCHIVED = "moved", "cancelled", "archived"
#: The operator ends these two when they like, so nothing in the space can be finished until then.
PAUSED, READ_ONLY = "paused", "read_only"
#: The person still sees and pays these at ``/member/archived``; refunds settle by themselves.
STILL_OPEN = {"unpaid_charges", "refund_in_progress"}


def closed_spaces(ids):
    """``{makerspace id: why it is closed}``; an importing space is only waiting, not closed."""
    moved = set(SourceMigrationGate.objects.filter(
        makerspace_id__in=ids, state=SourceMigrationGate.State.MIGRATED_OUT).values_list("makerspace_id", flat=True))
    result = {}
    for pk, state, archived_at, read_only_at in Makerspace.objects.filter(pk__in=ids).values_list(
            "pk", "lifecycle_state", "archived_at", "control_state__read_only_at"):
        if pk in moved:
            result[pk] = MOVED
        elif state == Makerspace.LifecycleState.ABORTED:
            result[pk] = CANCELLED
        elif archived_at is not None:
            result[pk] = ARCHIVED
        elif state == Makerspace.LifecycleState.SUSPENDED:
            result[pk] = PAUSED
        elif read_only_at is not None:
            result[pk] = READ_ONLY
    return result


def _whole_space(why):
    if why == MOVED:
        return gettext("This space has moved to another server and is closed here. "
                       "Ask the operator of this platform to delete what is left of it here.")
    if why == CANCELLED:
        return gettext("The move of this space to this server was cancelled. "
                       "Ask the operator of this platform to delete what is left of it here.")
    return gettext("This space is closed. Ask the operator of this platform to open it again or to delete it.")


def name_the_operator(rows):
    """The same blockers, with the way out of a closed space. No space loses its last blocker here.

    What is open in a moved or cancelled copy is settled on the other server, so only the space itself is named.
    """
    closed = closed_spaces({row["makerspace_id"] for row in rows} - {None})
    gated = {row["makerspace_id"] for row in rows if row["code"] == "makerspace_gated"}
    result = []
    for row in rows:
        why = closed.get(row["makerspace_id"])
        row = {**row, "makerspace_paused": why == PAUSED}
        if why is None or (why in (PAUSED, READ_ONLY)
                           and row["code"] in ("makerspace_gated", "refund_in_progress")):  # these end by themselves
            result.append(row)
        elif why in (PAUSED, READ_ONLY):
            # A paused space has no pages for the person; a read-only one can still be opened.
            more = gettext("This space is paused, so its staff cannot do this now. Ask the operator of this platform."
                           ) if why == PAUSED else gettext(
                "This space is read-only at the moment, so its staff cannot do this now. "
                "Ask the operator of this platform.")
            result.append({**row, "makerspace_closed": why == PAUSED and row["code"] not in STILL_OPEN,
                           "detail": f"{row['detail']} {more}"})
        elif row["code"] == "makerspace_gated":
            result.append({**row, "makerspace_closed": True, "detail": _whole_space(why)})
        elif why == ARCHIVED or row["makerspace_id"] not in gated:
            more = gettext("This space is closed, but you can still see and pay its charges. "
                           "If that does not end it, ask the operator of this platform."
                           ) if row["code"] in STILL_OPEN else gettext(
                "This space is closed, so its staff cannot do this now. "
                "Ask the operator of this platform to open it again.")
            result.append({**row, "makerspace_closed": True, "detail": f"{row['detail']} {more}"})
    return result
