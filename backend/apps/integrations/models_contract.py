"""Transactional notification intent and personal delivery telemetry."""

from django.conf import settings
from django.db import models

from apps.encryption.mappers import ScopedPiiModelMixin
from .notification_enums import NotificationChannel
from .notification_written_for import CHOICES as WRITTEN_FOR


class NotificationEnvelope(ScopedPiiModelMixin, models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE)
    feature = models.CharField(max_length=32)
    stream = models.CharField(max_length=32, blank=True)
    event = models.CharField(max_length=64)
    audience = models.CharField(max_length=16, choices=[(v, v) for v in ("staff", "requester", "member")])
    # Who the text was written for; blank on rows from before this column.
    written_for = models.CharField(max_length=9, choices=WRITTEN_FOR, blank=True, default="", db_default="")
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE)
    subject_type = models.ForeignKey("contenttypes.ContentType", null=True, on_delete=models.SET_NULL)
    subject_id = models.CharField(max_length=64, blank=True)
    scope = models.JSONField(default=dict)
    context = models.JSONField(default=dict)
    routing_snapshot = models.JSONField(default=dict)
    # Rendered content is private and separate from the safe, secret-free context.
    message_body = models.TextField(blank=True)
    source_kind = models.CharField(max_length=64)
    source_id = models.CharField(max_length=64, blank=True)
    revision = models.CharField(max_length=64, default="1")
    dedup_key = models.CharField(max_length=200, unique=True)
    timing_policy = models.CharField(max_length=16, default="immediate", choices=[(v, v) for v in ("immediate", "deferred", "digest")])
    mandatory = models.BooleanField(default=False)
    available_at = models.DateTimeField(null=True)
    processed_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["processed_at", "available_at"], name="envelope_due_idx")]


class NotificationDelivery(models.Model):
    class State(models.TextChoices):
        ACCEPTED = "accepted"
        SENT = "sent"
        DELIVERED = "delivered"
        READ = "read"
        FAILED = "failed"
        SKIPPED = "skipped"
        RETRYING = "retrying"
        HELD = "held"

    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE)
    envelope = models.ForeignKey(NotificationEnvelope, on_delete=models.CASCADE, related_name="deliveries")
    channel = models.CharField(max_length=16, choices=NotificationChannel.choices)
    endpoint = models.ForeignKey("integrations.NotificationEndpoint", null=True, on_delete=models.SET_NULL)
    # Stable identity survives endpoint deletion; null-endpoint email/inbox also dedup.
    target_key = models.CharField(max_length=80)
    provider = models.CharField(max_length=32)
    integration_generation = models.PositiveIntegerField(default=0)
    integration_identity = models.CharField(max_length=255, blank=True)
    sender_key = models.CharField(max_length=255, blank=True)
    provider_source = models.CharField(max_length=16, blank=True)
    credential_version = models.PositiveIntegerField(default=0)
    recipient_phone_hash = models.CharField(max_length=64, blank=True)
    recipient_alias_hash = models.CharField(max_length=64, blank=True)
    estimated_segments = models.PositiveSmallIntegerField(default=0)
    billed_segments = models.PositiveSmallIntegerField(null=True)
    quota_reserved_at = models.DateTimeField(null=True)
    historical = models.BooleanField(default=False)
    # Reminder routing sends ONE message: while one live (not failed/skipped) personal leg exists, no
    # other channel may open for the envelope. The partial unique index below is the DB-level guard.
    single_route = models.BooleanField(default=False, db_default=False)
    accepted_at = models.DateTimeField(null=True)
    sent_at = models.DateTimeField(null=True)
    delivered_at = models.DateTimeField(null=True)
    read_at = models.DateTimeField(null=True)
    failed_at = models.DateTimeField(null=True)
    state = models.CharField(max_length=16, choices=State.choices, default=State.RETRYING)
    provider_id = models.CharField(max_length=255, blank=True)
    attempt_count = models.PositiveSmallIntegerField(default=0)
    ambiguous_count = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True)
    last_error = models.CharField(max_length=100, blank=True)
    retryable = models.BooleanField(default=False)
    claim_until = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["envelope", "channel", "target_key"], name="uniq_envelope_delivery"),
            models.UniqueConstraint(fields=["envelope", "channel"], name="uniq_envelope_channel"),
            models.UniqueConstraint(fields=["envelope"], name="uniq_single_route_live_leg",
                condition=models.Q(single_route=True) & ~models.Q(state__in=["failed", "skipped"])),
        ]
        indexes = [models.Index(fields=["state", "next_attempt_at"], name="delivery_due_idx")]
