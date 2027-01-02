"""Role-aware event card design resolution (E-B1; `resolution.py` is O-B4's and stays untouched).

`resolve_event_card` tries the person's ROLE variant at each step of the usual chain (ticket type, event,
each organising organisation's library default, the space default) and then tries the same chain for
the attendee design. A role variant only exists, and is only read, while `events.role_badges` is on.
"""
from django.db import IntegrityError, transaction

from apps.makerspaces.servability import servable_q, servable_queryset

from .default_templates import default_document
from .models import CardDesign
from .render_memo import memoized
from .switches import role_badges_on

DOMAIN = "event_card"
ROLES = tuple(value for value, _label in CardDesign.Role.choices)


def _chain(rows, event_id, ticket_type_id, organization_ids):
    if ticket_type_id:
        yield rows.filter(ticket_type_id=ticket_type_id)
    if event_id:
        yield rows.filter(event_id=event_id, ticket_type__isnull=True)
    for organization_id in organization_ids:
        yield rows.filter(organization_id=organization_id, event__isnull=True)
    yield rows.filter(plan__isnull=True, title__isnull=True, programme__isnull=True, organization__isnull=True,
                      event__isnull=True, ticket_type__isnull=True)


def _first_design(rows, event_id, ticket_type_id, org_ids):
    for queryset in _chain(rows, event_id, ticket_type_id, org_ids):
        design = queryset.first()
        if design is not None:
            return design
    return None


def resolve_event_card(makerspace_id, event_id, ticket_type_id, org_ids, role):
    """-> (document, design or None). Never None: ends at the shipped Event pass template."""
    key = (makerspace_id, event_id, ticket_type_id, tuple(org_ids), role)
    return memoized("event_design", key, lambda: _resolve_event_card(*key))


def _resolve_event_card(makerspace_id, event_id, ticket_type_id, org_ids, role):
    rows = CardDesign.objects.filter(
        servable_q("makerspace"), makerspace_id=makerspace_id, domain=DOMAIN,
        archived_at__isnull=True, published_document__isnull=False,
    )
    target = (event_id, ticket_type_id, org_ids)
    if role in ROLES:
        from apps.makerspaces.models import Makerspace
        space = servable_queryset(Makerspace.objects.filter(pk=makerspace_id)).first()
        if space is None:
            return default_document(DOMAIN), None
        if role_badges_on(space):
            design = _first_design(rows.filter(card_role=role), *target)
            if design is not None:
                return design.published_document, design
    design = memoized(
        "event_attendee_design", (makerspace_id, *target),
        lambda: _first_design(rows.filter(card_role__isnull=True), *target),
    )
    if design is not None:
        return design.published_document, design
    return default_document(DOMAIN), None


def variant(event, role):
    """This event's own variant row for `role`, or None."""
    return CardDesign.objects.filter(event=event, domain=DOMAIN, card_role=role, ticket_type__isnull=True,
                                     archived_at__isnull=True).first()


@transaction.atomic
def get_or_create_variant(event, role, *, document, actor):
    """-> (design, created). The new row starts as a copy of `document` (the attendee design's draft)."""
    existing = CardDesign.objects.filter(event=event, domain=DOMAIN, card_role=role, ticket_type__isnull=True).first()
    if existing is not None:
        if existing.archived_at is not None:
            from .archive import unarchive
            existing = unarchive(actor, existing)
        return existing, False
    from apps.core.lock_order import lock_makerspaces

    lock_makerspaces((event.makerspace_id,), role="write")
    try:
        with transaction.atomic():
            row = CardDesign.objects.create(makerspace=event.makerspace, domain=DOMAIN, event=event, card_role=role,
                                            document=document, updated_by=actor)
    except IntegrityError:
        return CardDesign.objects.get(event=event, domain=DOMAIN, card_role=role, ticket_type__isnull=True), False
    from .models import CardDesignRevision
    CardDesignRevision.objects.create(design=row, revision=row.revision, document=document, created_by=actor)
    from apps.audit import services as audit
    audit.record(actor, "card_design.role_variant_created", makerspace=event.makerspace, target=row,
                 meta={"design_id": row.pk, "domain": DOMAIN, "role": role})
    return row, True
