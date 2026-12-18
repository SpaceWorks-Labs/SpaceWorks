"""The holder's own cards, across every space, programme and event (#132 "My cards").

A card belongs to its holder's account: the member's membership, the linked programme
account, or the registrant. Nothing here takes a makerspace from the client; the card
row names it, and its switch must be on.
"""
from itertools import batched

from django.db.models.functions import Coalesce
from rest_framework.exceptions import NotFound

from apps.core.lock_order import lock_makerspaces

from . import batch_cards
from .holders import registered

MAX_CARDS = 50


def own_card(user, kind, card_id, *, staff_ok=False, write=False):
    """The caller's own card. Staff cards (O-B4) have no photo upload, e-mail or extras, so only the views that
    pass `staff_ok=True` (face, download, check link, wallet) reach one; the rest answer 404."""
    if kind == "staff_card" and not staff_ok:
        raise NotFound()
    spec = registered().get(kind)
    card = spec.model().objects.filter(pk=card_id).first() if spec else None
    if card is None or spec.account_id(card) != user.pk or not spec.switched_on(card):
        raise NotFound()
    if write:
        lock_makerspaces((card.makerspace_id,), role="write", for_pii=True)
        card = spec.model().objects.select_for_update().filter(pk=card_id, makerspace_id=card.makerspace_id).first()
        if card is None or spec.account_id(card) != user.pk or not spec.switched_on(card):
            raise NotFound()
    standing = spec.standing(card)
    if standing is None or (write and standing != "valid"):
        raise NotFound()
    return spec, card


def _member_cards(user):
    from apps.makerspaces.models import MemberCard
    return MemberCard.objects.filter(membership__user=user).select_related(
        *batch_cards.RELATIONS["member_card"]).order_by("-issued_at", "-pk")


def _programme_cards(user):
    try:
        from apps.id_programmes.models import IdProgrammeCard
    except (ImportError, LookupError):
        return None
    return IdProgrammeCard.objects.filter(user=user, status__in=("approved", "revoked")).select_related(
        *batch_cards.RELATIONS["programme_card"]).order_by(Coalesce("issued_at", "created_at").desc(), "-pk")


def _event_cards(user):
    from apps.events.models import EventIdCard
    return EventIdCard.objects.filter(person=user).select_related(*batch_cards.RELATIONS["event_card"]).order_by("-issued_at", "-pk")


def _staff_cards(user):
    from .models_staff_cards import StaffCard
    return StaffCard.objects.filter(membership__user=user, revoked_at__isnull=True).select_related(
        *batch_cards.RELATIONS["staff_card"]).order_by("-issued_at", "-pk")


def my_cards(user):
    sources = {"member_card": _member_cards, "programme_card": _programme_cards, "event_card": _event_cards,
               "staff_card": _staff_cards}
    rows = []
    for kind, source in sources.items():
        spec = registered().get(kind)
        if spec is None:
            continue
        cards = source(user)
        if cards is None:
            continue
        visible = []
        for chunk in batched(cards.iterator(chunk_size=MAX_CARDS), MAX_CARDS):
            live = [card for card in chunk if spec.switched_on(card)]
            batch_cards.prepare(kind, live, for_list=True)
            visible.extend((kind, spec, card, state) for card in live if (state := spec.standing(card)) is not None)
            if len(visible) >= MAX_CARDS:
                break
        rows.extend(visible[:MAX_CARDS])
    rows.sort(key=lambda row: getattr(row[2], "issued_at", None) or getattr(row[2], "created_at"), reverse=True)
    return rows[:MAX_CARDS]
