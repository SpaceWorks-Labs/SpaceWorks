"""Give up on technician messages that never left, so staff are not told "waiting" for ever.

A row without a provider id that is still "queued" was never claimed (``dispatch._claim``), so no
provider has seen it: marking it failed cannot hide a message that arrived, and a late job finds
nothing left to claim. A claimed row stays "Not confirmed"; a mail in the outbox has an id and waits
for the outbox. Runs with the reminder sweep.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit

from . import history

# Longer than all six attempts of the send job with their waits (about 16 minutes).
GIVE_UP_AFTER = timedelta(hours=1)


def _unsent(cutoff):
    from apps.maintenance.models import TechnicianDispatch
    return TechnicianDispatch.objects.filter(status="queued", provider_message_id="", sent_at__lt=cutoff)


def _give_up(row, cutoff):
    with transaction.atomic():
        issue = history.lock(row.issue)
        if _unsent(cutoff).filter(pk=row.pk).update(status="failed", failure_code="not_sent"):
            audit.record(None, "dispatch.not_sent", makerspace=issue.makerspace, target=issue,
                         meta={"issue_id": issue.pk})


def fail_unsent_messages(*, now=None):
    from apps.integrations.broadcasts_worker import recover_for_tenant, recovery_rows
    cutoff = (now or timezone.now()) - GIVE_UP_AFTER
    counts = {"skipped": 0}
    rows = _unsent(cutoff).select_related("issue")
    for row in recovery_rows(rows, "issue__makerspace_id", "repair-messages"):
        recover_for_tenant(row.issue.makerspace_id, operation="repair_message_give_up", counts=counts,
                           callback=_give_up, args=(row, cutoff))
    return counts
