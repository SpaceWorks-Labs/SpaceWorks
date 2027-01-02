"""System checks for the STOP-suppression hash key (line-messages-01-r2 R2-F1, line-messages-01-r5 F1)."""
from django.conf import settings
from django.core.checks import Error, Tags, register

from .hash_key import recipient_hash_key_problem


@register(Tags.security, deploy=True)
def check_recipient_hash_key(app_configs=None, **kwargs):
    """Suppressions are stored as keyed hashes. Without a pinned key they follow SECRET_KEY, and a
    rotation that does not keep the old key in MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS would let
    opted-out numbers be messaged."""
    if settings.DEBUG or getattr(settings, "MESSAGING_RECIPIENT_HASH_KEY", ""):
        return []
    return [Error(
        "MESSAGING_RECIPIENT_HASH_KEY is not set and DEBUG is False.",
        hint="Set it once to a new random value (the installer and cloud wizard generate one) and never "
             "rotate it. Keep every SECRET_KEY used before it in MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS "
             "permanently; see docs/how-to/rotate-keys.md.",
        id="integrations.E001",
    )]


@register(Tags.security)
def check_recipient_hash_key_shape(app_configs=None, **kwargs):
    """Not deploy-only, whatever DEBUG says: the backup archive writer refuses a malformed key, so a
    host that stores STOPs under one could never back up, and the key can never be changed after."""
    if not recipient_hash_key_problem(getattr(settings, "MESSAGING_RECIPIENT_HASH_KEY", "")):
        return []
    return [Error(
        "MESSAGING_RECIPIENT_HASH_KEY is malformed.",
        hint="Use at least 32 ASCII characters without a backslash. Set it before any STOP is recorded; "
             "afterwards it can never be changed.",
        id="integrations.E002",
    )]
