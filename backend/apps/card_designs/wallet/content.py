"""What a wallet pass shows (SPEC §8.2): issuer, holder name, number, plan/programme/
event, valid-until and the QR. Never a photo, never the sensitive extras.

The QR is the desk QR for member cards and the public check link otherwise. A digest
of this content tells the refresh sweep when a pass must be updated.
"""
import hashlib
import json

from django.contrib.auth import get_user_model
from django.db.models import Q

from ..holders import spec_for

LABELS = {"member_card": "Plan", "programme_card": "Programme", "event_card": "Event", "staff_card": "Roles"}


def holder_departed(kind, card):
    """True once the holder's account is being deleted: nothing may carry the person out again."""
    account_id = spec_for(kind).account_id(card)
    return account_id is not None and get_user_model().objects.filter(
        pk=account_id, deletion_requested_at__isnull=False).exists()


def space_closed(space):
    """Archived here. An import or a space that moved away keeps its passes: the other server sends those."""
    return space.archived_at is not None and space.lifecycle_state == space.LifecycleState.ACTIVE


def closed_space_q():
    """`space_closed` for the passes of a query."""
    return Q(makerspace__archived_at__isnull=False, makerspace__lifecycle_state="active")


def pass_content(kind, card):
    from .. import tokens
    spec = spec_for(kind)
    values = spec.snapshot(card)
    issuer = spec.issuer(card)
    token = tokens.live(kind, card)
    qr = spec.desk_payload(card) if kind == "member_card" else (tokens.url(token.token) if token else "")
    label_value = {"member_card": values.get("plan"), "programme_card": values.get("programme"),
                   "event_card": values.get("event"), "staff_card": values.get("roles")}[kind] or ""
    return {
        "issuer": issuer["name"], "name": "" if holder_departed(kind, card) else values.get("name", ""),
        "number": values.get("number", ""),
        "label": LABELS[kind], "label_value": label_value, "valid_until": values.get("valid_until", ""),
        "qr": qr or "", # A closed space's pass is void. Nothing is stored, so it is valid again when the space reopens.
        "standing": "revoked" if space_closed(card.makerspace) else spec.standing(card) or "revoked",
    }


def content_digest(content):
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()
