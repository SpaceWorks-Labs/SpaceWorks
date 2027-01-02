"""Close a newer hosted page once an earlier one has paid the charge."""
from django.db import transaction

from apps.payments import stripe_client
from apps.payments.resolution import source_for_payment


def close_superseded_checkout(payment, session_id):
    """Best effort after commit; money that still arrives on that page is flagged for refund."""
    def close():
        source = source_for_payment(payment)
        if source is not None:
            stripe_client.expire_checkout_session(source, session_id)

    transaction.on_commit(close, robust=True)
