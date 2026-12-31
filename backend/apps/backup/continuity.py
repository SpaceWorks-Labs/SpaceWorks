"""Query-free continuity contract shared by archive preflight and host import."""

import base64

from apps.integrations.messaging.hash_key import recipient_hash_key_problem
from cloud_contracts.continuity import ACCEPTED_CONTINUITY_KEY_SETS


def accepted_continuity_names(payload):
    """The set of this release, or the smaller set (version 4, 3 or 2) of an older archive."""
    return isinstance(payload, dict) and frozenset(payload) in ACCEPTED_CONTINUITY_KEY_SETS


def validate_continuity_secrets(payload):
    if not accepted_continuity_names(payload):
        raise ValueError("Continuity secret names do not match this release.")
    for name, value in payload.items():
        if not isinstance(value, str) or len(value) > 32768 or any(c in value for c in "\x00\r\n"):
            raise ValueError("Continuity secrets must be bounded single-line strings.")
    if not payload["SECRET_KEY"]:
        raise ValueError("Required signing continuity is unavailable.")
    if payload["EVENT_STATION_PIN_PEPPER"] and len(payload["EVENT_STATION_PIN_PEPPER"].encode("utf-8")) < 32:
        raise ValueError("Configured station continuity is malformed.")
    # line-messages-01-r4 F1: STOP opt-outs are hashed under these. Both reach the target .env
    # through merge-continuity.py, which refuses a backslash. The hash key may be empty (a DEBUG
    # host never sets it; its rows were hashed under SECRET_KEY, which the archive carries), but a
    # set key follows the one shape rule the system check and the installer share (r5 F1). The
    # fallbacks are one comma-separated string.
    if recipient_hash_key_problem(payload.get("MESSAGING_RECIPIENT_HASH_KEY", "")):
        raise ValueError("The archived recipient hash key is malformed.")
    if "\\" in payload.get("SECRET_KEY_FALLBACKS", "") + payload.get("MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS", ""):
        raise ValueError("The archived signing-key fallbacks cannot be restored safely.")
    version = payload.get("EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION", "")
    if version and not (version.isascii() and version.isdecimal()):
        raise ValueError("The archived number of the event key in use is malformed.")
    # Optional legacy values stay optional; an archived nonempty value must be a
    # usable key rather than silently accepted corruption or replacement bytes.
    for name in ("API_CLIENT_ENC_KEY", "AUDIT_MAC_MASTER_KEY", "PII_MASTER_KEY", "PII_MASTER_KEY_PREVIOUS", "PII_SEARCH_HASH_KEY"):
        if payload[name]:
            try:
                raw = payload[name].encode("ascii")
                if len(base64.b64decode(raw + b"=" * (-len(raw) % 4), altchars=b"-_", validate=True)) != 32:
                    raise ValueError
            except (ValueError, UnicodeError):
                raise ValueError("An archived encryption key is malformed.") from None
    return dict(payload)
