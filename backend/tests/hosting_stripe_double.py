"""A Stripe client whose calls go to whatever `stripe.checkout.Session` has been patched to."""
from types import SimpleNamespace

import stripe


def forwarding_client(api_key):
    def session(name):
        return lambda session_id: getattr(stripe.checkout.Session, name)(session_id, api_key=api_key)

    def create(params, options=None):
        return stripe.checkout.Session.create(api_key=api_key, **params)

    return SimpleNamespace(v1=SimpleNamespace(
        checkout=SimpleNamespace(sessions=SimpleNamespace(
            create=create, retrieve=session("retrieve"), expire=session("expire"))),
        payment_intents=SimpleNamespace(
            retrieve=lambda intent_id: stripe.PaymentIntent.retrieve(intent_id, api_key=api_key)),
    ))
