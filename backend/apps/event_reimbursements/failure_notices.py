"""A deadline step was given up after the last retry: nothing tries it again, so people are told (d15 F5)."""
from apps.operations.notifications_p2 import safe_notification

from .config_models import ReimbursementProgramme


@safe_notification
def gave_up(row, *, key):
    """``row``: the request, award or claim the step was for; ``key`` keeps the notice to one per step."""
    from .notices import coordinates, enqueue_locked as tell_claimant
    from .queue_notices import enqueue_locked as tell_reviewers

    _, event, _ = coordinates(row)
    programme = ReimbursementProgramme.objects.select_related("event__makerspace").filter(event=event).first()
    if programme is not None:  # the people who can settle it by hand
        tell_reviewers(programme, operation_id=key, kind="deadline_failed")
    tell_claimant(row, "deadline_failed", identity=key)
