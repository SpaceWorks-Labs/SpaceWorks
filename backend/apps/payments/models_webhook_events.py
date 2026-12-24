from django.db import models

from apps.payments.models_payment import Payment


class ProcessedStripeEvent(models.Model):
    """Webhook idempotency, for every provider.

    Kept under its original name and table: renaming a model whose rows are the only
    defence against double-settling a real charge is a migration risk with no payoff.
    The `provider` column is what generalises it -- two vendors can emit the same event
    id, and without it the second one would be silently swallowed as a duplicate.
    """

    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.PROTECT, related_name="processed_stripe_events")
    provider = models.CharField(max_length=16, default=Payment.Provider.STRIPE)
    stripe_event_id = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["makerspace", "provider", "stripe_event_id"],
                name="webhook_event_once_per_makerspace_provider",
            )
        ]
