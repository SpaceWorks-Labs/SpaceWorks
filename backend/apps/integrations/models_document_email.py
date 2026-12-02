"""One durable reservation identity shared by both document email owners."""
from django.conf import settings
from django.db import models


class DocumentEmailIntent(models.Model):
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE)
    document = models.ForeignKey("payments.PaymentDocument", on_delete=models.CASCADE)
    # Like the document's payer and envelope recipient, this identity stays on a merge shell.
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    intent_key = models.CharField(max_length=200)
    state = models.CharField(max_length=32, default="unknown_legacy", choices=[(v, v) for v in (
        "initial_pending", "sent", "skipped_disabled", "skipped_permanent", "recovery_approved", "unknown_legacy",
    )])
    generation = models.PositiveIntegerField(default=0)
    reason = models.CharField(max_length=255, blank=True)
    owner_kind = models.CharField(max_length=16, blank=True)
    owner_id = models.PositiveBigIntegerField(null=True)
    email_log = models.ForeignKey("integrations.EmailLog", null=True, on_delete=models.SET_NULL)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["makerspace", "document", "recipient", "intent_key"], name="unique_document_email_intent",
        )]
