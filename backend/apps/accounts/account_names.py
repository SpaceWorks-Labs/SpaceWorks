"""Account names and phones that start like an encrypted value (backend-B22-r5 F2).

An account's name is copied into records that staff or the system write: a direct handout, a booking,
a certificate. Those columns refuse such text, so somebody else's action would fail on a name they
cannot change. Forms therefore refuse it, and any other source (a sign-in provider, an import, an
account from before the rule) gets an apostrophe in front. Not a space, as in ``look_alikes.neutral``:
many places strip a name when they copy it, and that would bring the refused beginning back.
"""
from rest_framework import serializers

from apps.encryption.crypto import is_envelope

COPIED_FIELDS = ("display_name", "first_name", "last_name", "phone")


def refuse_reserved_text(value):
    """A serializer validator: the person who typed the text can change it here."""
    from apps.encryption.look_alikes import ReservedText

    if is_envelope(value.strip()):
        raise serializers.ValidationError(ReservedText("name").messages[0], code=ReservedText.code)


def settle_account_names(user):
    """Put an apostrophe in front of such text, in memory; a deferred column is left alone."""
    state = user.__dict__
    for name in COPIED_FIELDS:
        value = state.get(name)
        if isinstance(value, str) and is_envelope(value.strip()):
            state[name] = f"'{value.strip()}"[:user._meta.get_field(name).max_length]
