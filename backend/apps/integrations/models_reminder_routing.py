"""Per-space reminder routing and wording (FEAT-MESSAGING, decision 960 item 6).

Two small tables, both optional: no row means today's defaults, and deleting a row reverts
cleanly. Wording is stored as plain text with `{placeholder}` tokens from a fixed allow-list
(`reminder_wording.ALLOWED_PLACEHOLDERS`) and is never handed to a template engine.
"""
from django.conf import settings
from django.db import models


class ReminderRoutingSettings(models.Model):
    makerspace = models.OneToOneField("makerspaces.Makerspace", on_delete=models.CASCADE,
                                      related_name="reminder_routing")
    # Ordered personal channels tried after the member's own preference; email is always last.
    fallback_order = models.JSONField(default=list, blank=True)
    grace_ending_enabled = models.BooleanField(default=True)
    # 0 switches the nudge off; the unit is part of the field name.
    payment_pending_after_hours = models.PositiveSmallIntegerField(default=48)
    application_waiting_after_days = models.PositiveSmallIntegerField(default=3)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)


class ReminderWording(models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE,
                                   related_name="reminder_wordings")
    kind = models.CharField(max_length=32)
    email_subject = models.CharField(max_length=200, blank=True)
    email_body = models.TextField(blank=True)
    # SMS, personal chat and push. WhatsApp keeps its approved template (variable parts only).
    short_text = models.CharField(max_length=480, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["makerspace", "kind"], name="uniq_reminder_wording_kind")]
