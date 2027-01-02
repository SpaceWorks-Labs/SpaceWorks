"""Versioned AES-256-GCM envelopes for scoped PII values."""

import base64
import binascii
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from apps.encryption.brokers.base import require_dek
from .events_admission import EventsAdmissionRequired, require_envelope, strict_active

_PREFIX = "pii:gcm:v1:"
ENVELOPE_PREFIX = _PREFIX  # public name for callers outside this module (line-platform-01-r2 R6)
_NONCE_BYTES = 12
_TAG_BYTES = 16


class PiiError(Exception):
    """Base exception whose text is safe to return outside the trust boundary."""


class PiiUnavailable(PiiError):
    def __init__(self, message="Protected data is temporarily unavailable."):
        super().__init__(message)


class PiiMalformedEnvelope(PiiUnavailable):
    def __init__(self):
        super().__init__("Protected data is unavailable.")


class PiiAuthenticationFailed(PiiUnavailable):
    def __init__(self):
        super().__init__("Protected data is unavailable.")


class PiiKeyUnavailable(PiiUnavailable):
    def __init__(self):
        super().__init__("Protected data is unavailable.")


class PiiKeyReferenced(PiiKeyUnavailable):
    """A key version cannot be disabled yet; the text names a model field, never a value."""

    def __init__(self, needed_by):
        PiiUnavailable.__init__(self, f"This key version still protects {needed_by}, so it stays usable.")


class UnmappedPiiModel(PiiUnavailable):
    """A ScopedPiiModelMixin subclass reached save() with no registered fields.

    This is the fail-closed backstop for the gap that otherwise fails OPEN: an
    unregistered mapped model takes the plain-save branch, skipping encryption, the
    blind index and the write fence, and stores plaintext with nothing raised. The
    separability system check refuses startup in this state, so reaching here means
    checks were bypassed (``--skip-checks``, or a registry mutated at runtime) —
    refuse the write rather than silently store PII in the clear.
    """


class LegacyPlaintextRejected(PiiUnavailable):
    def __init__(self):
        super().__init__("Protected data is unavailable.")


def is_envelope(raw) -> bool:
    if isinstance(raw, bytes):
        return raw.startswith(_PREFIX.encode("ascii"))
    return isinstance(raw, str) and raw.startswith(_PREFIX)


def aad(makerspace_id, table, pk, field) -> bytes:
    return f"makerspace:{makerspace_id}:{table}:{pk}:{field}".encode("utf-8")


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _decode(value: str) -> bytes:
    if not value or not isinstance(value, str):
        raise PiiMalformedEnvelope()
    if any(char not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for char in value):
        raise PiiMalformedEnvelope()
    try:
        raw = value.encode("ascii")
        decoded = base64.b64decode(
            raw + b"=" * (-len(raw) % 4), altchars=b"-_", validate=True
        )
    except (UnicodeEncodeError, ValueError, binascii.Error) as exc:
        raise PiiMalformedEnvelope() from exc
    if _encode(decoded) != value:
        raise PiiMalformedEnvelope()
    return decoded


def parse_envelope(raw):
    if not isinstance(raw, str) or not raw.startswith(_PREFIX):
        raise PiiMalformedEnvelope()
    parts = raw.split(":")
    if len(parts) != 6 or parts[:3] != ["pii", "gcm", "v1"]:
        raise PiiMalformedEnvelope()
    try:
        version = int(parts[3])
    except (TypeError, ValueError) as exc:
        raise PiiMalformedEnvelope() from exc
    if version < 1:
        raise PiiMalformedEnvelope()
    nonce, ciphertext = _decode(parts[4]), _decode(parts[5])
    if len(nonce) != _NONCE_BYTES or len(ciphertext) < _TAG_BYTES:
        raise PiiMalformedEnvelope()
    return version, nonce, ciphertext


def encrypt(plaintext, dek, *, key_version, makerspace_id, table, pk, field):
    """Encrypt bytes and return an ASCII envelope; genuine empties remain empty."""
    if plaintext == b"" or plaintext == "":
        return plaintext
    if not isinstance(plaintext, bytes) or key_version < 1:
        raise PiiUnavailable()
    try:
        nonce = secrets.token_bytes(_NONCE_BYTES)
        ciphertext = AESGCM(require_dek(dek)).encrypt(
            nonce, plaintext, aad(makerspace_id, table, pk, field)
        )
    except PiiError:
        raise
    except Exception as exc:
        raise PiiUnavailable() from exc
    return f"{_PREFIX}{key_version}:{_encode(nonce)}:{_encode(ciphertext)}"


def decrypt(envelope, dek, *, makerspace_id, table, pk, field, event_id=None, _instance=None):
    """Authenticate and decrypt an envelope using the supplied version's DEK."""
    require_envelope(tenant_id=makerspace_id, table=table, pk=pk, event_id=event_id, field=field, instance=_instance)
    if envelope == b"" or envelope == "":
        return envelope
    _, nonce, ciphertext = parse_envelope(envelope)
    try:
        return AESGCM(require_dek(dek)).decrypt(
            nonce, ciphertext, aad(makerspace_id, table, pk, field)
        )
    except InvalidTag as exc:
        raise PiiAuthenticationFailed() from exc
    except PiiError:
        raise
    except Exception as exc:
        raise PiiUnavailable() from exc


def decrypt_with_key_loader(envelope, *, makerspace_id, table, pk, field, load_dek, event_id=None, _instance=None):
    """Decrypt an envelope after loading precisely the version it declares."""
    require_envelope(tenant_id=makerspace_id, table=table, pk=pk, event_id=event_id, field=field, instance=_instance)
    if envelope == b"" or envelope == "":
        return envelope
    version, _, _ = parse_envelope(envelope)
    try:
        dek = load_dek(version)
    except EventsAdmissionRequired as exc:
        if strict_active():
            raise
        raise PiiKeyUnavailable() from exc
    except PiiUnavailable:
        raise
    except Exception as exc:
        raise PiiKeyUnavailable() from exc
    if not strict_active():
        return decrypt(envelope, dek, makerspace_id=makerspace_id, table=table, pk=pk, field=field)
    return decrypt(
        envelope, dek, makerspace_id=makerspace_id, table=table, pk=pk, field=field, event_id=event_id, _instance=_instance
    )
