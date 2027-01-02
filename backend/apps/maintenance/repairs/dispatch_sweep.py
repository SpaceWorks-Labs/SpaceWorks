"""Give up on technician messages that never left, so staff are not told "waiting" for ever.

An answer that arrived while the space could not be written is kept in the cache and recorded here once the
space takes changes again; nothing is sent again.

A row without a provider id that is still "queued" was never claimed (``dispatch._claim``), so no
provider has seen it: marking it failed cannot hide a message that arrived, and a late job finds
nothing left to claim. A claimed row stays "Not confirmed"; a mail in the outbox has an id and waits
for the outbox. Runs with the reminder sweep.
"""

from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.audit import services as audit

from . import history

# Longer than all six attempts of the send job with their waits (about 16 minutes).
GIVE_UP_AFTER = timedelta(hours=1)
KEEP_ANSWER_FOR = timedelta(days=7)
_ANSWER_KEY = "repairs:dispatch-answer:{}"


def keep_answer(pk, status, failure_code, message_id):
    cache.set(_ANSWER_KEY.format(pk), (status, failure_code, message_id), KEEP_ANSWER_FOR.total_seconds())


def _record_answer(row, answer):
    from apps.maintenance.models import TechnicianDispatch
    status, failure_code, message_id = answer
    with transaction.atomic():
        history.lock(row.issue)
        TechnicianDispatch.objects.filter(pk=row.pk, status="sending", provider_message_id="").update(
            status=status, failure_code=failure_code, provider_message_id=message_id)
        transaction.on_commit(lambda: cache.delete(_ANSWER_KEY.format(row.pk)))


def _record_kept_answers(now, counts):
    from apps.integrations.broadcasts_worker import recover_for_tenant, recovery_rows
    from apps.maintenance.models import TechnicianDispatch
    rows = TechnicianDispatch.objects.filter(
        status="sending", provider_message_id="", sent_at__gt=now - KEEP_ANSWER_FOR).select_related("issue")
    for row in recovery_rows(rows, "issue__makerspace_id", "repair-answers"):
        answer = cache.get(_ANSWER_KEY.format(row.pk))
        if answer is not None:
            recover_for_tenant(row.issue.makerspace_id, operation="repair_message_answer", counts=counts,
                               callback=_record_answer, args=(row, answer))


def _unsent(cutoff):
    from apps.maintenance.models import TechnicianDispatch
    return TechnicianDispatch.objects.filter(status="queued", provider_message_id="", sent_at__lt=cutoff)


def _give_up(row, cutoff):
    with transaction.atomic():
        issue = history.lock(row.issue)
        if _unsent(cutoff).filter(pk=row.pk).update(status="failed", failure_code="not_sent"):
            audit.record(None, "dispatch.not_sent", makerspace=issue.makerspace, target=issue,
                         meta={"issue_id": issue.pk})
            transaction.on_commit(lambda: _tell_not_sent(issue), robust=True)


def _tell_not_sent(issue):
    """Somebody is waiting for the technician's answer: tell those who may send it again, and nobody else."""
    from apps.integrations.notification_links import local_link
    from apps.notifications.emit import emit_notification
    from config.locale_resolution import override_for

    from . import areas, authority
    from .notify import FAMILY

    space = issue.makerspace
    if not areas.on(space, areas.REPAIRS[issue.area]):
        return
    with override_for(makerspace=space):  # one text for every reader
        emit_notification(
            space, event="maintenance.message_not_sent", level="warning",
            title=gettext("A repair message was not sent"),
            body=gettext("The message to a technician about issue #%(id)s never left. Send it again or call them.")
            % {"id": issue.pk},
            url_path=local_link(space, "admin", "repairs"),
            readers=lambda user: authority.manages_issue(user, issue), family=FAMILY[issue.area][0])


def fail_unsent_messages(*, now=None):
    from apps.integrations.broadcasts_worker import recover_for_tenant, recovery_rows
    now = now or timezone.now()
    cutoff = now - GIVE_UP_AFTER
    counts = {"skipped": 0}
    _record_kept_answers(now, counts)
    rows = _unsent(cutoff).select_related("issue")
    for row in recovery_rows(rows, "issue__makerspace_id", "repair-messages"):
        recover_for_tenant(row.issue.makerspace_id, operation="repair_message_give_up", counts=counts,
                           callback=_give_up, args=(row, cutoff))
    return counts
