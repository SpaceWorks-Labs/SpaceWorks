"""Event ID-card reconcile sweep (release 2 L3): issue to new confirmed registrants and
revoke cards whose registration ended, for events with a published card design."""
import logging

from celery import shared_task

from apps.operations.cloud_jobs import bounded
from apps.operations.sweep_isolation import note_failure

logger = logging.getLogger(__name__)


@shared_task
def reconcile_event_id_cards_task(limit=50):
    from .id_cards import reconcile_due, reconcile_event
    from .models import Event
    from .notice_admission import run_admitted
    done = 0
    for event_id in reconcile_due(limit=bounded.rows(limit)):
        try:
            # Issuing reads registration names: a worker has to be admitted to the event first.
            event = Event.objects.get(pk=event_id)
            run_admitted(event, lambda: reconcile_event(event_id))
            done += 1
        except Exception as exc:
            note_failure("events.reconcile_event_id_cards_task", exc)
            logger.exception("event_id_card_reconcile_failed", extra={"event_id": event_id})
    return done
