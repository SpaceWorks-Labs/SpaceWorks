"""Staff erase the person from a card that has no account (decision 2231).

A card linked to an account is erased with that account; this is only for imported or
staff-added rows. The card is revoked first; its number, dates and status stay.
"""
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext, gettext_lazy
from rest_framework.exceptions import APIException

from apps.card_designs.erasure import erase_card
from apps.card_designs.holders import erasures
from apps.encryption.write_fence import lock_shared_pii_fences

from . import cards


class LinkedAccount(APIException):
    status_code = 409
    default_code = "linked_account"
    default_detail = {"code": "linked_account",
                      "detail": gettext_lazy("This card belongs to an account. Deleting that account erases it.")}


@transaction.atomic
def erase_unlinked(actor, card):
    lock_shared_pii_fences((card.makerspace_id,))
    card = cards._lock_card(card)
    if card.user_id is not None:
        raise LinkedAccount()
    if card.status == "approved":
        cards.decide(actor, card.programme, "revoke", [card.pk], gettext("Erased on the person's request."))
        card = cards._lock_card(card)
    elif card.status != "revoked":
        card.status, card.revoked_at = "revoked", timezone.now()
        card.save(update_fields=["status", "revoked_at", "updated_at"])
    erase_card("programme_card", erasures()["programme_card"], card, actor=actor)
    return card
