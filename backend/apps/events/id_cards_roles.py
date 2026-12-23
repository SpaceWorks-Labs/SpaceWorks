"""Which badge role a registration prints as (parity E-B2, I24) and how a hand-set role sticks.

Precedence, first match wins: an organiser (approved co-organiser, or crew of kind organiser); a contributor
judge, mentor or volunteer; crew (a crew kind of volunteer, mentor or judge keeps that role, any other crew is
`crew`); a speaker; otherwise an attendee. While `events.role_badges` is off only the original three
distinctions are made (crew, mentor, speaker), so switching the feature on or off never changes a card that
nobody asked to change. A role chosen by hand sets `role_locked`; detection never overwrites a locked card.
"""
from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.audit import services as audit

from .id_cards_role_facts import RoleFacts
from .models import EventIdCard

Role = EventIdCard.Role
CONTRIBUTOR_ROLES = {"judge": Role.JUDGE, "mentor": Role.MENTOR, "volunteer": Role.VOLUNTEER}
KIND_ROLES = {"organiser": Role.ORGANISER, "volunteer": Role.VOLUNTEER, "mentor": Role.MENTOR, "judge": Role.JUDGE}


def role_badges_enabled(event):
    from apps.card_designs.switches import role_badges_on
    return role_badges_on(event.makerspace)


def detect_role(event, registration, facts=None):
    """-> an `EventIdCard.Role` value for this registration. `facts` is a preloaded `RoleFacts`."""
    facts = facts or RoleFacts(event, [registration], badges=role_badges_enabled(event))
    crew = facts.crew.get(registration.pk)
    kind = facts.kinds.get(registration.pk, "")
    speaker = registration.member_id in facts.speakers
    if not facts.badges:
        if crew is not None:
            return Role.MENTOR if kind == "mentor" or crew == "Mentor" else Role.CREW
        return Role.SPEAKER if speaker else Role.ATTENDEE
    assigned = facts.assigned.get(registration.member_id, set())
    if "co_organizer" in assigned or kind == "organiser":
        return Role.ORGANISER
    for contributor, role in CONTRIBUTOR_ROLES.items():
        if contributor in assigned:
            return role
    if crew is not None:
        return KIND_ROLES.get(kind) or (Role.MENTOR if crew == "Mentor" else Role.CREW)
    return Role.SPEAKER if speaker else Role.ATTENDEE


def redetect(event, actor=None):
    """Re-run role detection for this event's live cards that were not set by hand. -> number changed."""
    if not role_badges_enabled(event):
        return 0
    live = EventIdCard.objects.filter(event=event, status=EventIdCard.Status.ACTIVE, role_locked=False)
    cards = list(live.select_related("registration"))
    facts = RoleFacts(event, [card.registration for card in cards], badges=True)
    wanted = {card.pk: detect_role(event, card.registration, facts) for card in cards}
    stale = [card.pk for card in cards if wanted[card.pk] != card.role]
    if not stale:
        return 0
    changed = list(live.select_for_update().filter(pk__in=stale))  # lock only the cards that change
    for card in changed:
        _change(actor, card, wanted[card.pk])
    return len(changed)


def _change(actor, card, role):
    card.role = role
    card.save(update_fields=["role", "updated_at"])
    audit.record(actor, "event_card.role_changed", makerspace=card.makerspace, target=card,
                 meta={"card_id": card.pk, "event_id": card.event_id, "role": role})


@transaction.atomic
def set_role(actor, card, role=None, locked=None):
    """Staff set a card's role by hand (locking it) or release the lock (`locked=False`) to re-detect it."""
    from .services_core import lock_event_parent
    event = lock_event_parent(card.event).get()
    card = EventIdCard.objects.select_for_update(of=("self", "registration")).select_related(
        "registration", "event__makerspace",
    ).get(pk=card.pk, event=event)
    if role is not None and role not in Role.values:
        raise ValidationError({"role": gettext(
            "Choose attendee, speaker, mentor, judge, volunteer, crew or organiser.")})
    if locked is not None and type(locked) is not bool:
        raise ValidationError({"role_locked": gettext("Use true or false.")})
    if role is None and locked is None:
        raise ValidationError({"role": gettext("Choose a role, or release the lock.")})
    if locked is False and role is None:
        role = detect_role(card.event, card.registration)
    if role is not None and card.role != role:
        _change(actor, card, role)
    want_lock = (role is not None) if locked is None else bool(locked)
    if card.role_locked != want_lock:
        card.role_locked = want_lock
        card.save(update_fields=["role_locked", "updated_at"])
        audit.record(actor, "event_card.role_locked", makerspace=card.makerspace, target=card,
                     meta={"card_id": card.pk, "event_id": card.event_id, "role": card.role, "locked": want_lock})
    return card
