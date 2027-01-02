"""Versioned names shared by archive producers and offline recovery tools.

These are continuity keys, never provider credentials or scheduling authority.

Version 3 (line-messages-01-r4 F1) adds the STOP-suppression hash key and Django's
``SECRET_KEY_FALLBACKS``: a restore must keep matching every opt-out the source recorded.
``SECRET_KEY_FALLBACKS`` is stored exactly as it sits in ``.env``: one comma-separated string
(django-environ's list form), so it obeys the same printable, no-backslash rule as every other
value. A version-2 archive (the set without those two names) is still accepted: its rows were
hashed under the restored ``SECRET_KEY``, so the target keeps its own values for the two names.

Version 4 (persona-fx-backup-r2 F1) adds ``MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS``: old ``SECRET_KEY``
values that only find opt-outs, in the same comma-separated form. A version-3 archive leaves the
target's own value in place.

Version 5 (P4-installer-keys L5) adds ``EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION``, the number of the key in
``EVENT_REGISTRATION_CREDENTIAL_KEYS`` that is in use. Without it a server on key 2 could not be restored on a new
one: that starts with 1, and the settings check of the restore refuses another number. For an older archive the
restore takes the highest number of the archived keys.
"""
CONTINUITY_SCHEMA_VERSION = 5
CONTINUITY_KEYS = (
    "SECRET_KEY", "API_CLIENT_ENC_KEY", "PII_MASTER_KEY", "PII_MASTER_KEY_PREVIOUS",
    "PII_SEARCH_HASH_KEY", "HMAC_SECRET", "PUSH_TOKEN_HMAC_KEY", "CRON_SECRET",
    "AUDIT_MAC_MASTER_KEY", "EVENT_STATION_PIN_PEPPER",
    # Events programme: account-scoped PII and registration-credential keys.
    "ACCOUNT_PII_MASTER_KEY", "ACCOUNT_PII_MASTER_KEY_PREVIOUS",
    "EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY", "EVENT_REGISTRATION_CREDENTIAL_KEYS",
    # Version 3: STOP opt-outs are keyed by these (apps.integrations.messaging.protections._keys).
    "MESSAGING_RECIPIENT_HASH_KEY", "SECRET_KEY_FALLBACKS",
    "MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS",  # version 4
    "EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION",  # version 5
)
# Names a version-3 archive adds; a version-2 archive carries exactly the rest.
CONTINUITY_KEYS_ADDED_IN_V3 = ("MESSAGING_RECIPIENT_HASH_KEY", "SECRET_KEY_FALLBACKS")
CONTINUITY_KEYS_V4 = tuple(name for name in CONTINUITY_KEYS if name != "EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION")
CONTINUITY_KEYS_V3 = tuple(name for name in CONTINUITY_KEYS_V4 if name != "MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS")
CONTINUITY_KEYS_V2 = tuple(name for name in CONTINUITY_KEYS_V3 if name not in CONTINUITY_KEYS_ADDED_IN_V3)
ACCEPTED_CONTINUITY_KEY_SETS = (
    frozenset(CONTINUITY_KEYS), frozenset(CONTINUITY_KEYS_V4), frozenset(CONTINUITY_KEYS_V3), frozenset(CONTINUITY_KEYS_V2))
