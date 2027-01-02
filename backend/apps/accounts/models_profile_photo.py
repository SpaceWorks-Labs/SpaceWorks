"""The account-level profile photo (JOIN-D, decisions 11-13): one private face photo per person.

It belongs to the PERSON, not to a space: no tenant export or dump carries it, a space only ever receives a
COPY on a member card (with that space's own consent, `member_card_storage`), and it travels with the account
(erasure, merge, subject export) instead. The object lives in the private bucket under `account/<user_id>/profile/`
-- the account namespace the storage reservations already exempt from every tenant budget.

The crop box is the client's own crop as fractions of the ORIGINAL picture (0..1), kept so a later crop dialog can
reopen where the member left off; the server never trusts it to cut anything -- it re-encodes and normalises the
bytes it was given.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q


class AccountProfilePhoto(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile_photo")
    object_key = models.CharField(max_length=300)
    content_type = models.CharField(max_length=64)
    size_bytes = models.PositiveBigIntegerField()
    width_px = models.PositiveIntegerField(default=0)
    height_px = models.PositiveIntegerField(default=0)
    # The person's own consent to keep the picture, stamped on every (re)upload and versioned.
    consent_at = models.DateTimeField()
    consent_version = models.CharField(max_length=32)
    # Decision 2099: the language the consent text was shown in ("" for a photo stored before it was recorded).
    consent_locale = models.CharField(max_length=16, blank=True, default="", db_default="")
    crop_x = models.FloatField(null=True, blank=True)
    crop_y = models.FloatField(null=True, blank=True)
    crop_width = models.FloatField(null=True, blank=True)
    crop_height = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                name="account_profile_photo_crop_all_or_nothing",
                condition=(
                    Q(crop_x__isnull=True, crop_y__isnull=True, crop_width__isnull=True, crop_height__isnull=True)
                    | Q(crop_x__isnull=False, crop_y__isnull=False, crop_width__isnull=False,
                        crop_height__isnull=False, crop_x__gte=0, crop_y__gte=0, crop_width__gt=0,
                        crop_height__gt=0, crop_x__lte=1, crop_y__lte=1, crop_width__lte=1, crop_height__lte=1)
                ),
            ),
        ]

    def __str__(self):
        return f"profile photo of account {self.user_id}"
