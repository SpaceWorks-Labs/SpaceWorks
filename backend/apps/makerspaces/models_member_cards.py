"""Member ID cards: a durable, revocable QR credential over one membership.

Design: docs/plans/2026-09-02-codex-plans/ev_artifacts.md §2 (reviewed), built in forward-plan
phase 5. The card is `membership`-module behaviour with no module key of its own; its QR is
a core `qr_management` `QrCode` with target type `member_card`, so revocation, active-target
uniqueness and the immutable scan history are the ones every other QR already has.

Privacy shape: `printed_name` is scoped source PII (encrypted at rest, registered in
`apps/encryption/registry.py`); the photo is a PRIVATE object (`apps/backup/
object_ownership_registry.py`) readable only through short-lived signed GETs. Revocation
deletes the photo bytes and blanks the name immediately (`member_card_services.redact`);
only the redacted row, the revoked QR, the scans and the audit entries remain.
"""
from django.db import models
from django.utils import timezone

from apps.encryption.mappers import ScopedPiiModelMixin

# Closed vocabulary for `MemberCard.revoked_reason`, as decision 2059 for staff cards; the words go in `revoked_note`.
MEMBER_REVOKE_REASONS = ("left", "lost", "stolen", "damaged", "renewed", "revoked", "other", "membership_revoked")


class MemberCard(ScopedPiiModelMixin, models.Model):
    makerspace = models.ForeignKey(
        "makerspaces.Makerspace", on_delete=models.CASCADE, related_name="member_cards"
    )
    # SET_NULL so a redacted card target survives membership deletion and historic
    # immutable scans keep pointing at a row, never at a reused integer.
    #
    # A ForeignKey, not a OneToOne: a membership holds at most ONE LIVE card (the partial
    # constraint below), but its revoked cards stay as the redacted record behind their
    # revoked QRs. As a OneToOne, the first revocation -- a lost card, or the membership
    # being revoked and later reactivated -- stranded the member: issue refused because a
    # card row existed, and reissue refused because that card was revoked.
    membership = models.ForeignKey(
        "makerspaces.MakerspaceMembership",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="member_cards",
    )
    # Printed on the card; per-makerspace sequence, never the QR payload.
    card_number = models.PositiveIntegerField()
    # O-B4: the number printed from the space's numbering scheme, frozen at issue (blank = legacy display).
    number_text = models.CharField(max_length=32, blank=True, db_default="", default="")
    printed_name = models.TextField(blank=True, default="")
    photo_object_key = models.CharField(max_length=300, blank=True, default="")
    photo_content_type = models.CharField(max_length=64, blank=True, default="")
    photo_size_bytes = models.PositiveBigIntegerField(null=True, blank=True)
    photo_consent_at = models.DateTimeField(null=True, blank=True)
    photo_consent_version = models.CharField(max_length=32, blank=True, default="")
    # Decision 2099: the language the consent text was shown in (a locale_registry code; "" = not sent).
    photo_consent_locale = models.CharField(max_length=16, blank=True, default="", db_default="")
    # JOIN-D (decisions 12-13). With the space switch `cards.photo_approval` on, a photo the holder (or the join
    # form) supplied waits as `pending`: it is never printed until staff approve it. `rejected` removes the bytes
    # and keeps the staff note for the holder. `none` = nothing to review (no photo, or staff supplied it).
    photo_review_state = models.CharField(
        max_length=10, default="none", db_default="none",
        choices=(("none", "No review"), ("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")))
    photo_review_note = models.TextField(blank=True, default="", db_default="")
    photo_reviewed_at = models.DateTimeField(null=True, blank=True)
    # A photo change after the card was printed: the QR is NOT rotated, the desk just reprints the face.
    photo_reprint_needed = models.BooleanField(default=False, db_default=False)
    photo_reprint_marked_at = models.DateTimeField(null=True, blank=True)
    template_version_at_issue = models.PositiveIntegerField(default=1)
    print_count = models.PositiveIntegerField(default=0)
    last_printed_at = models.DateTimeField(null=True, blank=True)
    issued_at = models.DateTimeField(default=timezone.now)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.CharField(max_length=32, blank=True, default="")
    # Release 2 L3: the staff reason for a revocation (scoped PII, never in audit meta),
    # the holder's public-check opt-ins, and the email cooldown stamp.
    revoked_note = models.TextField(blank=True, db_default="", default="")
    last_emailed_at = models.DateTimeField(null=True, blank=True)
    verify_show_name = models.BooleanField(db_default=False, default=False)
    verify_show_photo = models.BooleanField(db_default=False, default=False)
    verify_consent_at = models.DateTimeField(null=True, blank=True)
    verify_consent_version = models.CharField(max_length=16, blank=True, db_default="", default="")
    # The holder's choice of attachment for "your card" email: the PDF, or PNG images of each side.
    email_format = models.CharField(max_length=3, choices=(("pdf", "PDF"), ("png", "PNG")), db_default="pdf", default="pdf")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["makerspace", "card_number"], name="uniq_member_card_number"
            ),
            models.UniqueConstraint(
                fields=["membership"],
                condition=models.Q(revoked_at__isnull=True, membership__isnull=False),
                name="uniq_live_member_card_per_membership",
            ),
            models.UniqueConstraint(
                fields=["makerspace", "number_text"], condition=~models.Q(number_text=""),
                name="uniq_member_card_number_text",
            ),
            # Photo fields travel as a set: all present (with consent) or all absent.
            models.CheckConstraint(
                condition=(
                    models.Q(
                        photo_object_key="", photo_content_type="", photo_size_bytes__isnull=True,
                        photo_consent_at__isnull=True, photo_consent_version="",
                    )
                    | models.Q(
                        photo_size_bytes__isnull=False, photo_consent_at__isnull=False,
                    )
                    & ~models.Q(photo_object_key="")
                    & ~models.Q(photo_content_type="")
                    & ~models.Q(photo_consent_version="")
                ),
                name="member_card_photo_all_or_nothing",
            ),
        ]
        indexes = [
            models.Index(fields=["makerspace", "revoked_at"], name="membercard_ms_revoked_idx"),
            models.Index(fields=["makerspace", "photo_review_state"], name="membercard_photo_review_idx"),
        ]
        ordering = ["makerspace_id", "card_number"]

    @property
    def is_active(self):
        return self.revoked_at is None and self.membership_id is not None

    def __str__(self):
        return f"card #{self.card_number} ({self.makerspace_id})"
