"""Account erasure of event ID cards (registered even while `events` is tombstoned)."""
from django.db.models import Q

from apps.card_designs.holders import register_erasure

from .models import EventIdCard


def owned(user_id, makerspace_id):
    return EventIdCard.objects.filter(Q(person_id=user_id) | Q(registration__member_id=user_id),
                                      makerspace_id=makerspace_id)


def redact(card):
    """Blank the holder; `card_designs.erasure` has already deleted the photo bytes."""
    card.printed_name = card.revoked_reason = ""
    card.photo_object_key = card.photo_content_type = card.photo_consent_version = ""
    card.photo_size_bytes = card.photo_consent_at = card.verify_consent_at = None
    card.verify_show_name = card.verify_show_photo = False
    card.save(update_fields=[
        "printed_name", "revoked_reason", "photo_object_key", "photo_content_type", "photo_consent_version",
        "photo_size_bytes", "photo_consent_at", "verify_consent_at", "verify_show_name", "verify_show_photo",
        "updated_at"])


def register():
    register_erasure("event_card", owned=owned, redact=redact)
