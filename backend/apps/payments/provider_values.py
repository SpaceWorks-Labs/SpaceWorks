"""The one way to read a payment provider's answer.

A Stripe SDK object (``StripeObject``) is NOT a dict: it has no ``.get`` and fails
``isinstance(value, dict)``. Razorpay answers are plain JSON dicts. Read both through
these two functions and never call a dict method on a provider answer.
"""


def provider_value(value, key, default=None):
    if isinstance(value, dict):
        return value.get(key, default)
    return getattr(value, key, default)


def provider_dict(value):
    """A Stripe object and everything nested in it as plain dicts; anything else unchanged."""
    to_dict = getattr(value, "to_dict", None)
    return to_dict() if callable(to_dict) else value
