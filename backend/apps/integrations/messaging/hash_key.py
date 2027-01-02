"""The shape a set MESSAGING_RECIPIENT_HASH_KEY must have (line-messages-01-r5 F1).

One rule for every place that accepts the key: the backup archive writer and restore preflight
(``apps.backup.continuity``), the system check ``integrations.E002`` (``checks.py``), and the VPS
installer, which mirrors it as ``recipient_hash_key_problem`` in
``scripts/setup-write-environment.sh`` (pinned by ``tests/integrations/test_line_messages_01_r5.py``).
Empty is allowed: a DEBUG host never sets it, and its STOPs are hashed under ``SECRET_KEY``.
No Django import: ``import-backup.sh`` loads ``apps.backup.continuity`` without settings.
"""
RECIPIENT_HASH_KEY_MIN_LENGTH = 32
NOT_ASCII = "is not ASCII"
TOO_SHORT = f"is shorter than {RECIPIENT_HASH_KEY_MIN_LENGTH} characters"
HAS_BACKSLASH = "contains a backslash"


def recipient_hash_key_problem(value):
    """Why a non-empty key is unusable, or None. Checked in this order, as the installer does."""
    if not value:
        return None
    if not value.isascii():
        return NOT_ASCII
    if len(value) < RECIPIENT_HASH_KEY_MIN_LENGTH:
        return TOO_SHORT
    if "\\" in value:
        return HAS_BACKSLASH
    return None
