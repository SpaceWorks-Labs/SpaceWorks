"""Reviewed D03 reasons for the two provider calls of a checkout (read on 2 January, at c04d384a7)."""

EXEMPTIONS = {
    'apps/payments/stripe_client.py::create_checkout_session::create#1': (
        '58098632e9940ae235e091725037b08199cfbb194eb684e0312d99a7927f3bd7',
        'Not a database write: a Stripe API call. Both callers pass an idempotency key (the parameter itself is optional), and Stripe answers the same key with the same checkout page.',
    ),
    'apps/payments/stripe_client.py::create_checkout_session::create#2': (
        '58098632e9940ae235e091725037b08199cfbb194eb684e0312d99a7927f3bd7',
        'Not a database write: the Stripe call repeated once, under the same idempotency key, in the form sent before the charge carried metadata, so it returns the held page and cannot open a second one.',
    ),
}
