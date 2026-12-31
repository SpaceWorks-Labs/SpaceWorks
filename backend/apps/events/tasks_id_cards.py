"""Event ID-card reconcile sweep (release 2 L3): issue to new confirmed registrants and
revoke cards whose registration ended, for events with a published card design."""
import logging

from celery import shared_task

from apps.operations.cloud_jobs import bounded
from apps.operations.sweep_isolation import note_failure

logger = logging.getLogger(__name__)

# Card mails of one pass over all events: the holders of a big event are told over several passes.
MAILS_PER_PASS = 50


def _mail_holders(events):
    """Share the mails of one pass: every event gets its part, the one that starts first leads, and what an
    event does not need goes to the others."""
    from .id_cards_mail import send_card_mails
    from .notice_admission import run_admitted

    budget, waiting = MAILS_PER_PASS, sorted(events, key=lambda event: (event.starts_at, event.pk))
    while waiting and budget > 0:
        share, more = max(1, budget // len(waiting)), []
        for event in waiting:
            part = min(share, budget)
            if part <= 0:
                break
            try:
                written = run_admitted(event, lambda: send_card_mails(event.pk, part)) or 0
            except Exception as exc:
                note_failure("events.reconcile_event_id_cards_task", exc)
                logger.exception("event_id_card_mails_failed", extra={"event_id": event.pk})
                continue
            budget -= written
            if written == part:
                more.append(event)
        waiting = more


@shared_task
def reconcile_event_id_cards_task(limit=50):
    from .id_cards import reconcile_due, reconcile_event
    from .models import Event
    from .notice_admission import run_admitted
    ready = []
    for event_id in reconcile_due(limit=bounded.rows(limit)):
        try:
            # Issuing reads registration names: a worker has to be admitted to the event first.
            event = Event.objects.get(pk=event_id)
            run_admitted(event, lambda: reconcile_event(event_id, mails=0))
            ready.append(event)
        except Exception as exc:
            note_failure("events.reconcile_event_id_cards_task", exc)
            logger.exception("event_id_card_reconcile_failed", extra={"event_id": event_id})
    # All cards first: an event with many holders must not keep a later one waiting for its cards or its mails.
    _mail_holders(ready)
    return len(ready)
