"""Presentation entries for JOIN-D: the account profile photo and the member card photo review.

``permitted`` lists only reviewed non-personal LEAF paths (no names, free text, secrets or object keys). The
reviewer's note is stored on the card, never in audit meta."""

from django.utils.translation import gettext_noop
from .presentation_catalog_types import P

ENTRIES = (
    P("account.profile_photo_updated", gettext_noop("Profile photo updated"), ("replaced", "consent_version", "consent_locale")),
    P("account.profile_photo_removed", gettext_noop("Profile photo removed")),
    P("member_card.photo_submitted", gettext_noop("Member card photo sent for approval"), ("source",)),
    P("member_card.photo_reviewed", gettext_noop("Member card photo reviewed"), ("decision",)),
)
