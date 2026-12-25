"""The holders a bulk photo batch can match against, per card kind, and each kind's staff authority (D314c).

`holders(batch)` -> list of dicts (id, name, number, email, has_photo) for the batch's scope: a space's live member
cards, a space's live staff cards (their photo is their member card's), or one event's active ID cards.
`authorise` answers 404 for another tenant and for an actor without the kind's card authority, exactly like the
single-photo routes it reuses (member cards MANAGE_MEMBER_CARDS, staff cards `staff_card_access`, event cards an
organiser of the event). An organiser limited to one unit matches only that unit's people (decisions 2196, 2242).
"""
from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, ValidationError
from django.utils.translation import gettext

MAX_HOLDERS = 5000


def _user_name(user):
    return (user.display_name or user.get_full_name() or user.username) if user else ""


def authorise(actor, kind, makerspace_id, event_id=None):
    """-> (makerspace, event or None); raises 404 / 403 like the matching single-photo route."""
    from apps.makerspaces.models import Makerspace
    if kind == "member_card":
        from apps.accounts import rbac
        from apps.admin_api.views_member_memberships import _makerspace
        from apps.makerspaces.guards import require_module
        from apps.makerspaces.member_unit_scope import require_space_wide
        space = _makerspace(actor, makerspace_id, rbac.Action.MANAGE_MEMBER_CARDS)
        require_module(space, "membership")
        require_space_wide(actor, space.pk, rbac.Action.MANAGE_MEMBER_CARDS)
        return space, None
    if kind == "staff_card":
        from .staff_card_access import space_for
        return space_for(actor, makerspace_id), None
    if kind == "event_card":
        from apps.events.id_cards_views import organiser_event
        if not event_id:
            raise ValidationError({"event_id": gettext("Choose the event whose cards these photos are for.")})
        event = organiser_event(actor, event_id)
        if event.makerspace_id != int(makerspace_id):
            raise NotFound()
        return get_object_or_404(Makerspace, pk=event.makerspace_id), event
    raise NotFound()


def _member_cards(space):
    from apps.makerspaces.membership_number import display_number
    from apps.makerspaces.models import MemberCard
    rows = MemberCard.objects.filter(makerspace=space, revoked_at__isnull=True, membership__isnull=False
                                     ).select_related("membership__user")[:MAX_HOLDERS]
    for card in rows:
        membership = card.membership
        number = card.number_text or (display_number(membership) if membership.member_number else str(card.card_number))
        yield {"id": card.pk, "name": card.printed_name or _user_name(membership.user), "number": number,
               "email": membership.user.email or "", "has_photo": bool(card.photo_object_key)}


def _staff_cards(space):
    from apps.makerspaces.models import MemberCard
    from .models_staff_cards import StaffCard
    member_photo = MemberCard.objects.filter(
        makerspace=space, revoked_at__isnull=True, membership__user_id=OuterRef("membership__user_id"),
    ).exclude(photo_object_key="")
    rows = StaffCard.objects.filter(makerspace=space, revoked_at__isnull=True, membership__isnull=False
                                    ).select_related("membership__user").annotate(has_member_photo=Exists(member_photo))[:MAX_HOLDERS]
    for card in rows:
        user = card.membership.user
        yield {"id": card.pk, "name": _user_name(user), "number": card.number_text or f"S-{card.card_number:04d}",
               "email": user.email or "", "has_photo": card.has_member_photo}


def authorise_batch(actor, batch):
    """`authorise` for an open batch. A colleague's event batch shows photos and file names of the whole event, so
    an organiser limited to one unit reads only the batches they started themselves (404 otherwise)."""
    space, event = authorise(actor, batch.kind, batch.makerspace_id, batch.event_id)
    if batch.kind == "event_card" and batch.created_by_id != actor.pk:
        from apps.accounts import rbac
        from apps.makerspaces.member_unit_scope import is_narrowed
        if is_narrowed(actor, space.pk, rbac.Action.MANAGE_EVENTS):
            raise NotFound()
    return space, event


def visible_items(items, batch, actor, reached):
    """The batch's files `actor` may see now. A file matched to people outside their unit shows a stranger's photo and
    often a name, also when the batch was started before the role was limited (decision 2312). `reached`: holder ids."""
    from apps.accounts import rbac
    from apps.makerspaces.member_unit_scope import is_narrowed
    items = list(items)
    if batch.kind != "event_card" or not is_narrowed(actor, batch.makerspace_id, rbac.Action.MANAGE_EVENTS):
        return items
    return [item for item in items if (item.holder_id is None or item.holder_id in reached)
            and (not item.candidates or reached.intersection(item.candidates))]


def _event_rows(event, actor):
    from apps.events import unit_scope
    from apps.events.models import EventIdCard
    rows = EventIdCard.objects.filter(event=event, status=EventIdCard.Status.ACTIVE)
    return unit_scope.narrow(rows, actor, event.makerspace_id, "registration__member_id")


def _event_cards(event, actor):
    from .holders import spec_for
    spec = spec_for("event_card")
    rows = _event_rows(event, actor).select_related(
        "person", "registration")[:MAX_HOLDERS]
    for card in rows:
        yield {"id": card.pk, "name": card.printed_name or _user_name(card.person), "number": "",
               "email": spec.email(card) or "", "has_photo": bool(card.photo_object_key)}


def holders(batch, space, event, actor=None):
    """`actor` is who is looking; without one it is the batch's creator."""
    actor = actor or batch.created_by
    source = {"member_card": lambda: _member_cards(space), "staff_card": lambda: _staff_cards(space),
              "event_card": lambda: _event_cards(event, actor)}[batch.kind]
    return list(source())


def load_card(kind, space, holder_id, event=None, actor=None):
    """The card row a holder id names, in this batch's scope (None when it is gone or out of scope)."""
    if kind == "member_card":
        from apps.makerspaces.models import MemberCard
        return MemberCard.objects.filter(pk=holder_id, makerspace=space, revoked_at__isnull=True).first()
    if kind == "staff_card":
        from .models_staff_cards import StaffCard
        return StaffCard.objects.filter(pk=holder_id, makerspace=space, revoked_at__isnull=True).first()
    return _event_rows(event, actor).filter(pk=holder_id).first()
