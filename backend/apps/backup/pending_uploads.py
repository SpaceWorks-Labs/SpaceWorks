"""Uploads whose file arrived but is still being checked (decision 2468).

A backup does not capture them and says how many there were; a move waits for the fresh ones and names the rest.
"""
from django.apps import apps

#: model -> (states in which the file is being checked, path to its space; None: held by an account)
CHECKING = {
    "events.StageFormAsset": (("uploaded", "validating"), "event__makerspace_id"),
    "payments.FinanceAttachment": (("uploaded", "validating"), "makerspace_id"),
    "events.SubmissionAsset": (("uploaded", "validating", "promoting", "copying"), "event__makerspace_id"),
    "events.HackathonParticipantAsset": (("uploaded", "validating", "promoting", "copying"), "event__makerspace_id"),
    "accounts.MemberSavedAsset": (("validating",), None),
}


def being_checked(makerspace_id=None):
    """Querysets of the rows being checked, of one space or of the whole server."""
    for label, (states, space) in CHECKING.items():
        rows = apps.get_model(label)._base_manager.filter(state__in=states)
        if makerspace_id is None:
            yield rows
        elif space:
            yield rows.filter(**{space: makerspace_id})


def count(makerspace_id=None):
    return sum(rows.count() for rows in being_checked(makerspace_id))
