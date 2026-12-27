"""Event ID cards: automatic issue to confirmed registrants, revoke, role (SPEC §4.4).

Q-I8: every confirmed registrant gets a card once the event has a PUBLISHED event-card
design. Issuance reconciles rather than hooking registration internals: on publish,
from the "issue now" action, and every 15 minutes (`reconcile_event`). A registration
that is no longer confirmed loses its live card (revoked, reason "registration ended").
Valid until the event's end + 1 day (Q-I6). Never charged (C-20).
"""
from django.utils.translation import gettext
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.audit import services as audit

from apps.events.services_core import lock_event_parent
from .models import Event, EventIdCard, EventRegistration

CONFIRMED = (EventRegistration.Status.REGISTERED, EventRegistration.Status.ATTENDED)
VALID_AFTER_END = timedelta(days=1)
LIVE_EVENT_STATUSES = (Event.Status.PUBLISHED, Event.Status.COMPLETED)


def require_live_output(event):
    if event.status not in LIVE_EVENT_STATUSES:
        raise NotFound()


def valid_until(event):
    return event.ends_at + VALID_AFTER_END


def has_published_design(event):
    from apps.card_designs.models import CardDesign
    # E-B2: a role variant alone never makes the event "ready"; the attendee design (card_role null) does.
    return CardDesign.objects.filter(event=event, domain="event_card", published_document__isnull=False,
                                     card_role__isnull=True, archived_at__isnull=True).exists() or \
        CardDesign.objects.filter(makerspace_id=event.makerspace_id, domain="event_card", event__isnull=True,
                                  card_role__isnull=True, archived_at__isnull=True, published_document__isnull=False).exists()


#: Revocations the system makes. Any other reason was given by a person, and that card stays
#: revoked until staff press Reissue (decision 2197).
SYSTEM_REVOKE_REASONS = ("Registration ended.", "Ticket transferred.", "event_cancelled")


def _held_back(event):
    """(registration, holder) pairs whose latest card a person revoked."""
    latest = {}
    for registration_id, person_id, status, reason in EventIdCard.objects.filter(event=event).order_by("pk").values_list(
            "registration_id", "person_id", "status", "revoked_reason"):
        latest[registration_id, person_id] = status == EventIdCard.Status.REVOKED and reason not in SYSTEM_REVOKE_REASONS
    return {key for key, held in latest.items() if held}


def _role(event, registration, facts=None):
    from .id_cards_roles import detect_role
    return detect_role(event, registration, facts)


def _issue_locked(actor, event, registration, facts=None):
    from apps.card_designs.lifecycle import on_issue
    from apps.card_designs.notifications import card_issued
    card = EventIdCard.objects.create(event=event, makerspace_id=event.makerspace_id, registration=registration,
                                      person_id=registration.member_id, role=_role(event, registration, facts),
                                      printed_name=registration.name or "", valid_until=valid_until(event))
    on_issue("event_card", card)
    audit.record(actor, "event_card.issued", makerspace=event.makerspace, target=card,
                 meta={"card_id": card.pk, "event_id": event.pk, "registration_id": registration.pk})
    # One mail per person and event: a card issued again (role, transfer back, reissue) is in My cards already.
    if registration.member_id is None or not EventIdCard.objects.filter(
            event=event, person_id=registration.member_id).exclude(pk=card.pk).exists():
        transaction.on_commit(lambda pk=card.pk: card_issued("event_card", pk), robust=True)
    return card


@transaction.atomic
def reconcile_event(event_id, actor=None, issue_limit=None):
    """Issue missing cards and revoke cards of registrations that ended. -> (issued, revoked).

    ``issue_limit`` bounds the new cards (each one sends a mail); the rest are issued by a later run."""
    from apps.card_designs.lifecycle import on_revoke
    from apps.card_designs.switches import event_cards_on
    seed = Event.objects.only("makerspace_id", "series_id").filter(pk=event_id).first()
    if seed is None:
        return 0, 0
    from apps.core.lock_order import enter_pii_fence

    enter_pii_fence((seed.makerspace_id,))
    event = lock_event_parent(seed).first()
    if (event is None or event.status not in LIVE_EVENT_STATUSES
            or not event_cards_on(event.makerspace) or not has_published_design(event)):
        return 0, 0
    live = {card.registration_id: card for card in EventIdCard.objects.select_for_update().filter(
        event=event, status=EventIdCard.Status.ACTIVE)}
    confirmed = EventRegistration.objects.filter(event=event, status__in=CONFIRMED)
    held = _held_back(event)
    missing = [row for row in confirmed.exclude(pk__in=list(live)) if (row.pk, row.member_id) not in held]
    missing = missing[:issue_limit]
    issued = 0
    if missing:
        from .id_cards_role_facts import RoleFacts
        from .id_cards_roles import role_badges_enabled
        facts = RoleFacts(event, missing, badges=role_badges_enabled(event))
        for registration in missing:
            _issue_locked(actor, event, registration, facts)
            issued += 1
    still_confirmed = set(confirmed.filter(pk__in=live).values_list('pk', flat=True)) if live else set()
    ended = [card for registration_id, card in live.items() if registration_id not in still_confirmed]
    for card in ended:
        _revoke_locked(actor, card, "Registration ended.")
        on_revoke("event_card", card)
    from .id_cards_roles import redetect  # E-B2: a card keeps its place when its holder's role changes
    redetect(event, actor)
    return issued, len(ended)


def _revoke_locked(actor, card, reason):
    card.status, card.revoked_at, card.revoked_by = EventIdCard.Status.REVOKED, timezone.now(), actor
    card.revoked_reason = reason[:300]
    card.save(update_fields=["status", "revoked_at", "revoked_by", "revoked_reason", "updated_at"])
    audit.record(actor, "event_card.revoked", makerspace=card.makerspace, target=card,
                 meta={"card_id": card.pk, "event_id": card.event_id,
                       **({"reason_code": "event_cancelled"} if reason == "event_cancelled" else {})})


@transaction.atomic
def revoke(actor, card, reason):
    from apps.card_designs.lifecycle import on_revoke
    if not (reason or "").strip():
        raise ValidationError({"reason": gettext("Give a reason (it stays private to the organisers).")})
    event = lock_event_parent(card.event).get()
    card = EventIdCard.objects.select_for_update().get(pk=card.pk, event=event)
    if card.status != EventIdCard.Status.ACTIVE:
        return card
    _revoke_locked(actor, card, reason.strip())
    on_revoke("event_card", card)
    return card


@transaction.atomic
def reissue(actor, card):
    """Staff give back a card to someone whose card was revoked (decision 2197)."""
    from apps.card_designs.switches import event_cards_on
    event = lock_event_parent(card.event).get()
    require_live_output(event)
    old = EventIdCard.objects.select_for_update(of=("self",)).select_related("registration").get(pk=card.pk, event=event)
    registration = old.registration
    if (old.status != EventIdCard.Status.REVOKED or registration.status not in CONFIRMED
            or old.person_id != registration.member_id or not has_published_design(event)
            or not event_cards_on(event.makerspace)):
        raise ValidationError({"detail": gettext("This card cannot be issued again."), "code": "card_not_reissuable"})
    live = EventIdCard.objects.filter(registration=registration, status=EventIdCard.Status.ACTIVE).first()
    return live or _issue_locked(actor, event, registration)


def revoke_for_cancellation_locked(event, *, actor):
    from apps.card_designs.lifecycle import on_revoke

    for card in EventIdCard.objects.select_for_update().filter(event=event, status=EventIdCard.Status.ACTIVE):
        _revoke_locked(actor, card, "event_cancelled")
        on_revoke("event_card", card)


def set_role(actor, card, role=None, locked=None):
    from .id_cards_roles import set_role as _set_role
    return _set_role(actor, card, role, locked)


def reconcile_due(limit=50):
    """Events with a published card design that have not ended."""
    from apps.card_designs.models import CardDesign
    from apps.operations.cloud_jobs import bounded
    from .tasks_sweeps import take_ids

    now = timezone.now()
    from apps.makerspaces.scheduled_scope import live_space_ids
    # Event ID cards are their own capability (#183B): no reconcile while it is off.
    events = Event.objects.filter(ends_at__gt=now,
                                  makerspace_id__in=live_space_ids("events.id_cards"),
                                  status__in=LIVE_EVENT_STATUSES)
    designs = CardDesign.objects.filter(
        domain="event_card", published_document__isnull=False, card_role__isnull=True, archived_at__isnull=True)
    spaces = designs.filter(event__isnull=True).values_list("makerspace_id", flat=True)
    with_design = designs.filter(event__isnull=False).values_list("event_id", flat=True)
    rows = events.filter(pk__in=with_design) | events.filter(makerspace_id__in=spaces)
    if bounded.active():
        return bounded.page(rows.values_list("pk", flat=True)[:limit], "event-id-card-events")
    return take_ids("event-id-card-events", rows, limit=min(limit, 500))
