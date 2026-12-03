"""Real holders a design can be previewed with (the designer's "Preview as" picker).

Only live cards that this very design would print are offered: member cards in the
design's space, approved cards of the design's programme, active cards of the design's
event. A ticket design (EVENT-DESIGNS) is previewed with the event's confirmed registrations: a person holds a ticket,
not a card, so those rows are registrations of the design's event (and ticket type when the design is a type's own).
The preview never shows the opt-in sensitive extras, and a superadmin needs an open PII window (it shows a person's data).
"""
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.accounts.pii_presentation import require_pii_access

from .holders import spec_for

DOMAIN_KIND = {"member_cards": "member_card", "id_programme": "programme_card", "event_card": "event_card",
               "staff_cards": "staff_card"}
LIMIT = 30
TICKET_KIND = "event_ticket"


def _ticket_rows(design):
    """Registrations a ticket design may be previewed with: this event's confirmed (or already checked-in) attendees."""
    from apps.events.models import EventRegistration
    if not design.event_id:
        return EventRegistration.objects.none()
    rows = EventRegistration.objects.filter(event_id=design.event_id, status__in=("registered", "attended"))
    if design.ticket_type_id:
        rows = rows.filter(ticket_type_id=design.ticket_type_id)
    return rows.select_related("event__makerspace", "ticket_type")


def _queryset(design, actor):
    if design.domain == "event_ticket":
        return TICKET_KIND, _ticket_rows(design)
    kind = DOMAIN_KIND.get(design.domain)
    if kind is None:
        return None, None
    try:
        model = spec_for(kind).model()
    except NotFound:
        return None, None
    if kind == "member_card":
        rows = model.objects.filter(makerspace_id=design.makerspace_id, revoked_at__isnull=True,
                                    membership__isnull=False)
        from .job_targets_filter import narrow_cards
        rows = narrow_cards(rows, actor, design.makerspace_id)
    elif kind == "staff_card":
        rows = model.objects.filter(makerspace_id=design.makerspace_id, revoked_at__isnull=True,
                                    membership__isnull=False)
    elif kind == "programme_card":
        rows = model.objects.filter(programme_id=design.programme_id, status="approved")
    else:
        rows = model.objects.filter(event_id=design.event_id, status="active")
    return kind, rows


def holders(design, actor=None):
    kind, rows = _queryset(design, actor)
    if rows is None:
        return kind, []
    return kind, list(rows.order_by("-pk")[:LIMIT])


def holder(actor, design, holder_id):
    require_pii_access(actor, design.makerspace_id)
    kind, rows = _queryset(design, actor)
    card = rows.filter(pk=holder_id).first() if rows is not None else None
    if card is None:
        raise NotFound(gettext("That person has no live card for this design."))
    return kind, card


def _ticket_values(registration):
    from apps.events.id_cards_tickets import ticket_values
    return ticket_values(registration)


def row(kind, card):
    if kind == TICKET_KIND:
        values = _ticket_values(card)
        return {"id": card.pk, "kind": kind, "name": str(values.get("name") or ""), "number": str(values.get("number") or ""),
                "label": card.event.title, "cutout": {"available": False, "use_cutout": False}}
    spec = spec_for(kind)
    values = spec.snapshot(card)
    from .cards import cutout_flags
    return {"id": card.pk, "kind": kind, "name": str(values.get("name") or ""), "number": str(values.get("number") or ""),
            "label": spec.label(card) or "", "cutout": cutout_flags(kind, card)}


def values_row(actor, design, holder_id):
    """One holder's printable tag values for the live canvas (the studio's "Preview as" fills every field, not just the name).

    Read-only and scoped exactly like the picker: `holder` raises 404 for a person who has no live card for THIS design (another
    space, programme or event) and refuses a superadmin with no PII window. The opt-in sensitive extras are never returned (they
    are not in the snapshot, and are filtered here as well so a future snapshot key cannot leak one).
    """
    from .data_fields import SENSITIVE_TAGS, valid_tag
    kind, card = holder(actor, design, holder_id)
    data = row(kind, card)
    snapshot = _ticket_values(card) if kind == TICKET_KIND else spec_for(kind).snapshot(card)
    data["values"] = {key: str(value) for key, value in snapshot.items()
                      if value is not None and key not in SENSITIVE_TAGS and valid_tag(key)}
    data["values"].update(_live_event_values(kind, card))
    return data


def _live_event_values(kind, card):
    """A badge's live event fields (date, venue, ticket type, seat, zone) for a DRAFT that prints them: a card's snapshot only
    carries the tags its PUBLISHED design prints, so the studio's preview computes them all (none is sensitive)."""
    if kind != "event_card":
        return {}
    from apps.events.badge_live_fields import LIVE_TAGS, live_values
    return live_values(card.event, card.registration, LIVE_TAGS)


def preview_context(kind, card, document):
    """The holder's real values, photo and codes, with the sensitive extras withheld."""
    if kind == TICKET_KIND:  # a real attendee's ticket text, but never their live check-in code: a proof carries no credential
        from .rendering import RenderContext
        return RenderContext(values=_ticket_values(card), allow_sensitive=False, preview=True, preview_label="PREVIEW")
    from .cards import context_for
    context = context_for(kind, card, document, preview=True, preview_label="PREVIEW")
    context.values.update(_live_event_values(kind, card))
    context.allow_sensitive = False
    return context
