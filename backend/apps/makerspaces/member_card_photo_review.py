"""JOIN-D (decisions 12-13): optional staff approval of member-supplied card photos, and the "reprint needed" flag.

Two independent behaviours share the card's photo columns:

* **Approval** (space switch `cards.photo_approval`, default OFF). With it on, a photo the HOLDER supplies (their own
  upload, a copy of their profile photo, or the join form's photo -- `actor` is the holder or None) waits as
  `pending`: `member_card_storage.photo_bytes` withholds the bytes, so nothing prints and nothing is sent to an
  eraser until staff decide. A photo staff supply themselves needs no review. Approving keeps the photo; rejecting
  deletes the bytes (a face nobody accepted is not kept) and leaves the staff note for the holder. With the switch
  off every row behaves as it did before -- pending rows already waiting are NOT silently released or hidden: the
  withholding follows the row's own state, so turning the switch off never prints an unreviewed photo.
* **Reprint** -- any photo change on a card that was already printed (or replaced an earlier photo) marks
  `photo_reprint_needed`. The QR is never rotated: the printed face is just stale. `record_print` clears the flag
  once a card prints with a photo that is not still pending.

The reviewer's note is scoped PII on the row (`apps/encryption/registry_r2_l3.py`), never audit meta.
"""
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.audit import services as audit
from apps.makerspaces.platform import feature_enabled, module_enabled

APPROVAL = "cards.photo_approval"
PROFILE_COPY = "cards.profile_photo"
REVIEW_FIELDS = ["photo_review_state", "photo_review_note", "photo_reviewed_at", "photo_reprint_needed",
                 "photo_reprint_marked_at"]


def approval_on(makerspace):
    return module_enabled(makerspace, "membership") and feature_enabled(makerspace, APPROVAL)


def profile_copy_on(makerspace):
    return module_enabled(makerspace, "membership") and feature_enabled(makerspace, PROFILE_COPY)


def is_holder(card, actor):
    """The holder, or a system caller acting for the applicant (the join form's photo has no actor)."""
    if actor is None:
        return True
    return bool(card.membership_id and card.membership.user_id == actor.pk)


def withheld(card):
    """True while the photo must not print, preview or reach an eraser."""
    return card.photo_review_state == "pending"


def apply_change(card, actor, *, had_photo, source, review=True):
    """Stamp the review/reprint columns on a card whose photo just changed; returns the fields to save.

    `review=False` is for server-side clean-ups of a photo the holder already agreed to (the eraser's accepted
    clean-up): the review state is left alone but the printed face is still stale.
    """
    now = timezone.now()
    if review:
        if approval_on(card.makerspace) and is_holder(card, actor):
            card.photo_review_state = "pending"
            audit.record(actor, "member_card.photo_submitted", makerspace=card.makerspace, target=card,
                         meta={"source": source})
        else:
            card.photo_review_state = "none"
        card.photo_review_note = ""
        card.photo_reviewed_at = None
    if had_photo or card.print_count:
        card.photo_reprint_needed = True
        card.photo_reprint_marked_at = now
    return list(REVIEW_FIELDS)


def reset_for_removal(card):
    """A removed photo has nothing to review; a printed card still shows the old face, so it needs a reprint."""
    card.photo_review_state = "none"
    card.photo_review_note = ""
    card.photo_reviewed_at = None
    card.photo_reprint_needed = bool(card.print_count)
    card.photo_reprint_marked_at = timezone.now() if card.photo_reprint_needed else None
    return list(REVIEW_FIELDS)


def cleared_by_print(card):
    """After a print: the face on paper is current unless the photo was withheld (still pending)."""
    if card.photo_reprint_needed and not withheld(card):
        card.photo_reprint_needed = False
        card.photo_reprint_marked_at = None
        return ["photo_reprint_needed", "photo_reprint_marked_at"]
    return []


@transaction.atomic
def decide(actor, card, decision, note=""):
    """Staff approve or reject a pending photo. The view has already proven the actor's action and member-unit scope."""
    if decision not in ("approve", "reject"):
        raise ValidationError({"decision": gettext("Unknown decision.")})
    from apps.core.lock_order import lock_makerspaces
    from apps.makerspaces.member_card_storage import delete_photo
    from apps.makerspaces.models import MemberCard
    lock_makerspaces((card.makerspace_id,), role="write", serialize=decision != "approve")
    card = MemberCard.objects.select_for_update().get(pk=card.pk)  # no select_related: FOR UPDATE + a nullable FK is refused
    if card.revoked_at is not None or card.photo_review_state != "pending" or not card.photo_object_key:
        raise ValidationError({"detail": gettext("This card has no photo waiting for approval.")})
    now = timezone.now()
    if decision == "approve":
        card.photo_review_state, card.photo_review_note, card.photo_reviewed_at = "approved", "", now
        card.save(update_fields=[*REVIEW_FIELDS[:3], "updated_at"])
    else:
        note = (note or "").strip()
        if len(note) < 3:
            raise ValidationError({"note": gettext("Say why the photo was not accepted.")})
        delete_photo(card)
        card.photo_object_key, card.photo_content_type, card.photo_size_bytes = "", "", None
        card.photo_consent_at, card.photo_consent_version, card.photo_consent_locale = None, "", ""
        card.photo_review_state, card.photo_review_note, card.photo_reviewed_at = "rejected", note[:300], now
        card.photo_reprint_needed = bool(card.print_count)
        card.photo_reprint_marked_at = now if card.photo_reprint_needed else None
        card.save(update_fields=["photo_object_key", "photo_content_type", "photo_size_bytes", "photo_consent_at",
                                 "photo_consent_version", "photo_consent_locale", *REVIEW_FIELDS, "updated_at"])
        audit.record(actor, "member_card.photo_removed", makerspace=card.makerspace, target=card,
                     meta={"card_id": card.pk})
    audit.record(actor, "member_card.photo_reviewed", makerspace=card.makerspace, target=card,
                 meta={"decision": decision})
    return card
