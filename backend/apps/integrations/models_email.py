from django.utils.translation import gettext_noop
from django.conf import settings
from django.db import models

from apps.integrations.email_templates_registry import validate_email_template_strings
from apps.makerspaces.secrets import decrypt_value, encrypt_value
from apps.encryption.mappers import ScopedPiiModelMixin
from .operational_notice_settings import validate as validate_operational_notices

class EmailTemplate(models.Model):
    class Stream(models.TextChoices):
        HARDWARE = "hardware", "Hardware"
        PRINTING = "printing", "Printing"
        EVENTS = "events", "Events"
        BOOKINGS = "bookings", "Bookings"
        MAINTENANCE = "maintenance", "Maintenance"
        # `membership`, not `members`: the feature key and the stream name genuinely
        # differ here, and existing EmailLog rows already carry `membership`.
        MEMBERSHIP = "membership", "Membership"
        DEVICES = "devices", "Devices"
        PAYMENTS = "payments", "Payments"
        STOCK = "stock", gettext_noop("Stock and procurement")
        CERTIFICATIONS = "certifications", "Certifications"
        ACCOUNTS = "accounts", gettext_noop("Staff authority")

    class Audience(models.TextChoices):
        REQUESTER = "requester", "Requester"
        STAFF = "staff", "Staff"

    stream = models.CharField(max_length=16, choices=Stream.choices)
    audience = models.CharField(max_length=16, choices=Audience.choices)
    key = models.CharField(max_length=32)
    makerspace = models.ForeignKey(
        "makerspaces.Makerspace",
        on_delete=models.CASCADE,
        related_name="email_templates",
    )
    subject = models.CharField(max_length=200)
    text_body = models.TextField()
    html_body = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["makerspace", "stream", "audience", "key"],
                name="uniq_email_template_per_space",
            )
        ]
        ordering = ["makerspace__name", "stream", "audience", "key"]

    def clean(self):
        validate_email_template_strings(
            self.stream,
            self.audience,
            self.key,
            self.subject,
            self.text_body,
            self.html_body,
        )

    def __str__(self):
        return f"{self.makerspace}:{self.stream}/{self.audience}/{self.key}"

class PlatformEmailSettings(models.Model):
    class Meta:
        # #188: plain-language admin name (the default plural was broken English).
        verbose_name = "platform email settings"
        verbose_name_plural = "platform email settings"

    # Blank preserves the legacy environment/SMTP contract until migration/writes.
    email_provider = models.CharField(max_length=16, blank=True, choices=[
        ("", "Environment / legacy"), ("smtp", "SMTP"), ("resend", "Resend"),
        ("postmark", "Postmark"), ("ses", "Amazon SES"), ("brevo", "Brevo"),
        ("mailgun", "Mailgun"), ("sendgrid", "SendGrid")], default="", db_default="")
    email_provider_config = models.TextField(blank=True, default="", db_default="")
    smtp_host = models.CharField(max_length=200, blank=True)
    smtp_port = models.PositiveIntegerField(default=587)
    smtp_username = models.CharField(max_length=200, blank=True)
    smtp_password = models.CharField(max_length=255, blank=True)
    smtp_use_tls = models.BooleanField(default=True)
    smtp_use_ssl = models.BooleanField(default=False)
    from_email = models.EmailField(blank=True)
    operational_notices = models.JSONField(db_default={}, default=dict, blank=True, validators=[validate_operational_notices])
    updated_at = models.DateTimeField(auto_now=True)

    def set_smtp_password(self, raw):
        self.smtp_password = encrypt_value(raw) if raw else ""

    def get_smtp_password(self):
        return decrypt_value(self.smtp_password) if self.smtp_password else ""

    def set_email_provider_config(self, values):
        from .mail_providers.config import encode_config
        self.email_provider_config = encrypt_value(encode_config(values)) if values else ""

    def get_email_provider_config(self):
        import json
        return json.loads(decrypt_value(self.email_provider_config)) if self.email_provider_config else {}

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return "Platform email settings"

class EmailLog(ScopedPiiModelMixin, models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        # Terminal and deliberate: the `email` module is off for this makerspace, so the
        # message was never attempted. Distinct from FAILED because nothing went wrong
        # and there is nothing to retry -- `retry_email_log` refuses it, and callers
        # reading `.status` must not report it as a delivery.
        SKIPPED = "skipped", "Skipped"

    makerspace = models.ForeignKey(
        "makerspaces.Makerspace",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="email_logs",
    )
    to_email = models.TextField()
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="notification_email_logs",
    )
    # Family key independent of template stream/event aliases.
    feature = models.CharField(max_length=32, blank=True)
    # Durable source identity contains identifiers/window snapshots only, never credentials.
    source_kind = models.CharField(max_length=48, blank=True, default="", db_default="")
    source_id = models.PositiveBigIntegerField(null=True, blank=True)
    source_metadata = models.JSONField(db_default={}, default=dict, blank=True)
    subject = models.TextField()
    text_body = models.TextField(blank=True)
    html_body = models.TextField(blank=True)
    stream = models.CharField(max_length=32, blank=True)
    event = models.CharField(max_length=64, blank=True)
    audience = models.CharField(max_length=16, blank=True)
    provider_source = models.CharField(max_length=8, blank=True, choices=[("platform", "Platform"), ("own", "Own")], default="", db_default="")
    provider_message_id = models.CharField(max_length=255, blank=True, db_index=True, default="", db_default="")
    bounced_at = models.DateTimeField(null=True, blank=True)
    complained_at = models.DateTimeField(null=True, blank=True)
    connection_kind = models.CharField(max_length=16, default="makerspace")
    status = models.CharField(
        max_length=8,
        choices=Status.choices,
        default=Status.PENDING,
    )
    error = models.TextField(blank=True)
    attempts = models.PositiveIntegerField(default=0)
    retry_generation = models.PositiveIntegerField(default=0)
    # Deferred free mail stays pending; this timestamp prevents a retry storm.
    email_retry_at = models.DateTimeField(null=True, blank=True, db_index=True)
    email_retryable = models.BooleanField(db_default=True, default=True)
    provider_name = models.CharField(max_length=16, blank=True, default="", db_default="")
    # provider_message_id is declared once above (mobile delivery analytics, max 255);
    # the cloud transports store their accepted ID in that same column.
    provider_recipient_hash = models.CharField(max_length=64, blank=True, default="", db_default="")
    provider_delivery_status = models.CharField(max_length=16, blank=True, default="", db_default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    # Rotated by every claim/takeover; worker writes are conditional on it (delivery_lease.py).
    lease_token = models.CharField(max_length=32, blank=True, default="", db_default="")

    class Meta:
        constraints = [models.UniqueConstraint(models.F("source_metadata__delivery_id"),
            condition=models.Q(source_kind="notification.envelope", source_metadata__has_key="delivery_id"),
            name="uniq_canonical_email_delivery")]
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["makerspace", "-created_at"]),
            models.Index(fields=["status"]),
            models.Index(fields=["makerspace", "status", "-created_at"]),
        ]

    def __str__(self):
        return f"EmailLog#{self.pk} [{self.status}]"

class EmailProviderWebhookReceipt(models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE)
    log = models.ForeignKey(EmailLog, on_delete=models.CASCADE)
    event_key = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)


class DailyEmailCounter(models.Model):
    makerspace = models.ForeignKey(
        "makerspaces.Makerspace",
        on_delete=models.CASCADE,
        related_name="daily_email_counters",
    )
    day = models.DateField()
    count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["makerspace", "day"],
                name="uniq_daily_email_counter",
            )
        ]


class EmailNotificationMute(models.Model):
    makerspace = models.ForeignKey(
        "makerspaces.Makerspace",
        on_delete=models.CASCADE,
        related_name="email_mutes",
    )
    target = models.CharField(max_length=32)
    stream = models.CharField(max_length=16)
    event = models.CharField(max_length=64)
    audience = models.CharField(max_length=16)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["makerspace", "target", "stream", "event"],
                name="uniq_email_mute_row",
            )
        ]
        ordering = ["makerspace__name", "stream", "event"]
        indexes = [
            models.Index(fields=["makerspace", "stream", "audience"]),
        ]

    def __str__(self):
        return f"{self.makerspace}:{self.target}:{self.stream}/{self.event} muted"
