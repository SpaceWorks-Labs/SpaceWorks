from django.utils.translation import gettext, gettext_noop
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVectorField
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from apps.forms_schema.validation import validate_form_schema
from .programme.accent_presets import ACCENT_CHOICES
from .venue import validate_map_url
from apps.payments.money_model import MoneyDecimalField


class Event(models.Model):
    ACCENT_CHOICES = ACCENT_CHOICES
    version = models.PositiveIntegerField(db_default=1, default=1)
    event_date_revision = models.PositiveIntegerField(db_default=1, default=1)
    accent_preset = models.CharField(max_length=24, choices=ACCENT_CHOICES, blank=True, db_default="", default="")
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        CANCELLED = "cancelled", "Cancelled"
        COMPLETED = "completed", "Completed"

    class RegistrationAudience(models.TextChoices):
        MEMBERS = "members", "Members"
        ACCOUNTS = "accounts", gettext_noop("Authenticated accounts")
        INVITE = "invite", gettext_noop("Invited accounts")
        PARTICIPATING_ORGANIZATIONS = "participating_organizations", gettext_noop("Participating organizations")

    organization_admission_blocked = models.BooleanField(db_default=False, default=False, editable=False)
    registration_audience = models.CharField(max_length=32, choices=RegistrationAudience.choices, default=RegistrationAudience.MEMBERS)
    category = models.ForeignKey("events.EventCategory", on_delete=models.SET_NULL, null=True, blank=True, related_name="events")
    tags = models.JSONField(default=list, blank=True)

    class Listing(models.TextChoices):
        LISTED = "listed", "Listed"
        UNLISTED = "unlisted", "Unlisted"

    class PageState(models.TextChoices):
        LIVE = "live", "Live"
        OFFLINE = "offline", "Offline"

    class DeliveryMode(models.TextChoices):
        IN_PERSON = "in_person", gettext_noop("In person")
        ONLINE = "online", "Online"
        HYBRID = "hybrid", "Hybrid"

    class LocationKind(models.TextChoices):
        INDOOR = 'indoor', 'Indoor'
        OUTDOOR = 'outdoor', 'Outdoor'
        OTHER = 'other', 'Other'

    public_token = models.UUIDField(
        default=uuid4,
        editable=False,
        unique=True,
        db_index=True,
    )
    calendar_uid = models.UUIDField(default=uuid4, editable=False, unique=True)
    calendar_sequence = models.PositiveIntegerField(default=0)
    calendar_updated_at = models.DateTimeField(default=timezone.now)
    timezone_name = models.CharField(max_length=64, default=settings.TIME_ZONE)
    badge_template = models.JSONField(default=dict, blank=True)
    makerspace = models.ForeignKey(
        "makerspaces.Makerspace",
        on_delete=models.CASCADE,
        related_name="events",
    )
    series = models.ForeignKey(
        "events.EventSeries",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="occurrences",
    )
    series_occurrence_key = models.CharField(max_length=48, null=True, blank=True)
    series_revision = models.PositiveIntegerField(null=True, blank=True)
    series_override_fields = models.JSONField(default=list, blank=True)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    location = models.CharField(max_length=255, blank=True)
    venue_address = models.CharField(max_length=500, blank=True, db_default="", default="")
    venue_map_url = models.CharField(max_length=500, blank=True, db_default="", default="", validators=[validate_map_url])
    location_kind = models.CharField(
        max_length=8,
        choices=LocationKind.choices,
        default=LocationKind.OTHER,
    )
    custom_form = models.JSONField(
        null=True,
        blank=True,
        default=None,
        validators=[validate_form_schema],
    )
    capacity = models.PositiveIntegerField(default=0)
    payment_amount = MoneyDecimalField(
        max_digits=13,
        decimal_places=3,
        default=0,
        validators=[MinValueValidator(0)],
    )
    registration_requires_approval = models.BooleanField(default=False)
    cancellation_cutoff_hours = models.PositiveIntegerField(null=True, blank=True, validators=[MaxValueValidator(8760)])
    registration_cutoff_at = models.DateTimeField(null=True, blank=True)
    registration_cutoff_lead_minutes = models.PositiveIntegerField(
        null=True,
        blank=True,
    )
    is_public = models.BooleanField(default=False)
    # Release 2 L1, the public surface. "Who can find it" (listing) is independent of
    # "who can see it" (is_public); page_state takes a published page down without a
    # lifecycle change; join_url_encrypted is deployment-key ciphertext, released only to
    # confirmed registrants (events/online_delivery.py).
    listing = models.CharField(max_length=10, choices=Listing.choices, db_default=Listing.LISTED, default=Listing.LISTED)
    page_state = models.CharField(max_length=8, choices=PageState.choices, db_default=PageState.LIVE, default=PageState.LIVE)
    delivery_mode = models.CharField(max_length=10, choices=DeliveryMode.choices, db_default=DeliveryMode.IN_PERSON, default=DeliveryMode.IN_PERSON)
    join_url_encrypted = models.TextField(blank=True, db_default="", default="")
    show_registration_count = models.BooleanField(db_default=True, default=True)
    # Public-bucket object key for the event cover image. Managed only by the
    # dedicated image endpoints (never by the generic update path), so it is
    # deliberately absent from services.EVENT_FIELDS.
    image_key = models.CharField(max_length=300, blank=True, default="")
    # Decision 221b: event-linked loans fall due this many hours after the event ends
    # (null = at the end). Owned by the equipment-settings route, not services.EVENT_FIELDS.
    equipment_return_hours = models.PositiveIntegerField(
        null=True, blank=True, validators=[MaxValueValidator(720)])
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # Derived: trigger-maintained (events migration 0022); see apps/inventory/search.py.
    search_vector = SearchVectorField(null=True, editable=False)

    class Meta:
        ordering = ["starts_at", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(accent_preset__in=("", *dict(ACCENT_CHOICES))),
                                   name="event_accent_palette_only"),
            models.CheckConstraint(
                condition=Q(ends_at__gte=F("starts_at")),
                name="event_ends_not_before_start",
            ),
            models.CheckConstraint(
                condition=Q(capacity__gte=0),
                name="event_capacity_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(payment_amount__gte=0),
                name="event_payment_nonnegative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(registration_cutoff_at__isnull=True)
                    | Q(registration_cutoff_lead_minutes__isnull=True)
                ),
                name="event_registration_cutoff_mode_exclusive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(registration_cutoff_at__isnull=True)
                    | Q(registration_cutoff_at__lte=F("starts_at"))
                ),
                name="event_registration_cutoff_not_after_start",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        series__isnull=True,
                        series_occurrence_key__isnull=True,
                        series_revision__isnull=True,
                    )
                    | Q(
                        series__isnull=False,
                        series_occurrence_key__isnull=False,
                        series_revision__isnull=False,
                    )
                ),
                name="event_series_identity_all_or_none",
            ),
            models.CheckConstraint(condition=Q(listing__in=("listed", "unlisted")), name="event_listing_valid"),
            models.CheckConstraint(condition=Q(page_state__in=("live", "offline")), name="event_page_state_valid"),
            models.CheckConstraint(condition=Q(delivery_mode__in=("in_person", "online", "hybrid")),
                                   name="event_delivery_mode_valid"),
            models.UniqueConstraint(
                fields=("series", "series_occurrence_key"),
                name="uniq_event_series_occurrence_key",
            ),
        ]
        indexes = [
            GinIndex(fields=["search_vector"], name="event_search_gin"),
            models.Index(
                fields=["makerspace", "starts_at"],
                name="event_ms_starts_idx",
            ),
            models.Index(
                fields=["makerspace", "status", "starts_at"],
                name="event_ms_status_start_idx",
            ),
            models.Index(
                fields=["makerspace", "is_public", "status", "ends_at"],
                name="event_public_lookup_idx",
            ),
            models.Index(
                fields=["series", "starts_at"], name="event_series_start_idx"
            ),
        ]

    def clean(self):
        super().clean()
        if self.starts_at and self.ends_at:
            from .website_validation import validate_owner_window
            validate_owner_window(self)
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(self.timezone_name)
        except (ZoneInfoNotFoundError, ValueError, TypeError) as exc:
            raise ValidationError({"timezone_name": gettext("Use a valid IANA timezone name.")}) from exc
        if (
            self.registration_cutoff_at is not None
            and self.registration_cutoff_lead_minutes is not None
        ):
            raise ValidationError(
                gettext("Choose either an absolute registration cutoff or lead minutes, not both.")
            )
        if (
            self.registration_cutoff_at is not None
            and self.starts_at is not None
            and self.registration_cutoff_at > self.starts_at
        ):
            raise ValidationError({
                "registration_cutoff_at": gettext("Registration cutoff cannot be after the event starts.")
            })
        if self.category_id and self.category.makerspace_id != self.makerspace_id:
            raise ValidationError({"category": gettext("Category must belong to this makerspace.")})
        if not isinstance(self.tags, list) or len(self.tags) > 20 or any(not isinstance(tag, str) or not tag.strip() or len(tag) > 50 for tag in self.tags):
            raise ValidationError({"tags": gettext("Use at most 20 nonempty tags of at most 50 characters.")})
        identity = (
            self.series_id,
            self.series_occurrence_key,
            self.series_revision,
        )
        if any(value is None for value in identity) and any(value is not None for value in identity):
            raise ValidationError(gettext("Series occurrence identity must be entirely set or entirely empty."))
        if self.series_id and self.makerspace_id != self.series.makerspace_id:
            raise ValidationError({"series": gettext("Series and occurrence must share a makerspace.")})
        if not isinstance(self.series_override_fields, list) or any(
            not isinstance(value, str) for value in self.series_override_fields
        ):
            raise ValidationError({"series_override_fields": gettext("Expected a list of field names.")})
    def save(self, *args, **kwargs):
        self.title = (self.title or "").strip()
        # Asset replay inserts with the PK reserved by its rolled-back first pass.
        # A forced INSERT cannot replace an existing identity; the PK constraint
        # still refuses collisions. Ordinary saves retain the immutable fields.
        if self.pk and not kwargs.get("force_insert"):
            original = type(self).objects.only(
                "public_token", "calendar_uid", "makerspace_id"
            ).get(
                pk=self.pk
            )
            self.public_token = original.public_token
            self.calendar_uid = original.calendar_uid
            self.makerspace_id = original.makerspace_id
        super().save(*args, **kwargs)
