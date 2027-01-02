"""The one place an event ID card is mailed, for all ways a card is issued (publish, "issue now", the sweep).

One mail per person and event, only while the event is neither over nor cancelled, and only a few at a time: the
cards are issued and visible at once, and the 15-minute sweep sends what one pass left over.
"""
import random
from datetime import timedelta

from django.utils import timezone

MAILS_PER_REQUEST = 10
# Holders tried beyond ``limit`` in one call, for those whose notice cannot be written.
SPARE_TRIES = 20
# A card older than this was told, or cannot be any more. Shorter than any notice retention, so none is told twice.
MAIL_WINDOW = timedelta(days=7)


def send_card_mails(event_id, limit=MAILS_PER_REQUEST):
    """Mail up to ``limit`` card holders of the event who were not told yet. -> how many notices were written."""
    from apps.card_designs.notifications import CARD_SOURCE, card_issued
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.tenant_migration.space_history import only_from_here
    from .id_cards import LIVE_EVENT_STATUSES
    from .models import Event, EventIdCard

    now = timezone.now()
    event = Event.objects.filter(pk=event_id, ends_at__gt=now, status__in=LIVE_EVENT_STATUSES).first()
    if event is None or limit <= 0:
        return 0
    cards = EventIdCard.objects.filter(event=event, makerspace_id=event.makerspace_id, person_id__isnull=False)
    # A card from before the space was moved or restored here was told there: its notice did not come along.
    from_here = only_from_here(cards, "issued_at")
    fresh = from_here.filter(status=EventIdCard.Status.ACTIVE, issued_at__gte=now - MAIL_WINDOW)
    pending = dict(fresh.order_by("pk").values_list("person_id", "pk"))
    if not pending:
        return 0
    told = set(NotificationEnvelope.objects.filter(
        makerspace_id=event.makerspace_id, source_kind=CARD_SOURCE, event="event_card_issued",
        source_id__in=[str(pk) for pk in cards.values_list("pk", flat=True)],
    ).values_list("recipient_id", flat=True))
    told.update(cards.exclude(pk__in=from_here.values("pk")).values_list("person_id", flat=True))
    waiting = [pk for person_id, pk in pending.items() if person_id not in told]
    # A random share: a holder whom no notice can reach must not keep the same places in every pass.
    written = 0
    for pk in random.sample(waiting, min(len(waiting), limit + SPARE_TRIES)):
        result = card_issued("event_card", pk)
        if result is not None and result.scheduled:
            written += 1
            if written >= limit:
                break
        elif result is not None and not result.failed_counts:
            break  # the space chose not to tell holders about their cards: the same answer for every holder
    return written
