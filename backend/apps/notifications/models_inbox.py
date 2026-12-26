"""Personal delivery state, separate from the legacy makerspace-wide feed."""

from django.conf import settings
from django.db import models

from apps.encryption.mappers import ScopedPiiModelMixin
from apps.integrations.notification_written_for import CHOICES as WRITTEN_FOR
from .inbox_scope import validate_notification_scope


class NotificationInboxRow(ScopedPiiModelMixin, models.Model):
    class Audience(models.TextChoices):
        STAFF = "staff", "Staff"
        MEMBER = "member", "Member"

    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    feature = models.CharField(max_length=32)
    event = models.CharField(max_length=64)
    # One lifecycle fan-out has one identity, even when a user has several roles.
    event_key = models.UUIDField()
    audience = models.CharField(max_length=8, choices=Audience.choices, db_default=Audience.STAFF, default=Audience.STAFF)
    # Who the text was written for; blank on rows from before this column.
    written_for = models.CharField(max_length=9, choices=WRITTEN_FOR, blank=True, default="", db_default="")
    scope = models.JSONField(db_default={}, default=dict, blank=True, validators=[validate_notification_scope])
    title = models.TextField()
    summary = models.TextField(blank=True)
    link = models.CharField(max_length=300, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    # R2 L2 (`notifications.inbox_snooze`): hidden from the list until then / until restored.
    snoozed_until = models.DateTimeField(null=True, blank=True)
    archived_on = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [models.UniqueConstraint(
            fields=["makerspace", "user", "event_key"], name="uniq_personal_inbox_event",
        )]
        indexes = [models.Index(
            fields=["makerspace", "user", "read_at", "-created_at"],
            name="personal_inbox_unread_idx",
        )]


class MemberNotificationPreference(models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    feature = models.CharField(max_length=32)
    channel = models.CharField(max_length=16, choices=[(key, key) for key in ("email", "in_app", "native_push", "sms", "whatsapp")])
    enabled = models.BooleanField(default=True)
    daily_digest = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["makerspace", "user", "feature", "channel"],
            name="uniq_member_notify_pref",
        )]
