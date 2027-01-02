"""Text a person typed that starts like an encrypted value, told apart from a real one.

The prefix alone proves nothing: anybody can type it. Two rules keep such text harmless:

* New text of that kind never reaches a mapped column. ``settle_typed`` runs in every mapped write
  and refuses it, or adds one leading space in rows the system composes itself (a mail subject made
  from an event title must not make somebody else's action fail).
* Text stored before that rule existed is read as the text it is, but only where a real value is
  impossible (``KeyHistory.never_sealed``). A value that could be real still fails closed.
"""
import re
from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.translation import gettext

from .crypto import (
    ENVELOPE_PREFIX, PiiKeyUnavailable, PiiMalformedEnvelope, PiiUnavailable, decrypt_with_key_loader, is_envelope,
    parse_envelope,
)
from .events_admission import instance_event_id, strict_active
from .registry import fields_for, makerspace_id_for

# The form this system writes: a positive version without leading zeros, inside the column's range.
NAMED_VERSION = re.compile(r"pii:gcm:v1:([1-9][0-9]{0,9}):")
NONCE_CHARACTERS = 16  # the fifth part of every value this system writes: 12 bytes in base64
# Rows the system writes from other people's text, where nobody could act on a refusal.
COMPOSED_LABELS = frozenset({
    "integrations.EmailLog", "integrations.NotificationEnvelope", "notifications.NotificationInboxRow",
})
SOURCE_LABEL = "events.EventAnswerDerivation"  # ciphertext by contract, never typed


class ReservedText(ValidationError):
    """A person's text starts like an encrypted value. The message never repeats the text."""

    code = "reserved_text"

    def __init__(self, field_name):
        super().__init__({field_name: gettext(
            "Text cannot start with \"%(prefix)s\". Change the beginning and try again."
        ) % {"prefix": ENVELOPE_PREFIX}})

    def __str__(self):
        return self.messages[0]


def named_version(raw):
    match = NAMED_VERSION.match(raw) if isinstance(raw, str) else None
    return int(match[1]) if match else None


def can_be_typed(field):
    return not field.encryption_required and field.model_label != SOURCE_LABEL


@dataclass(frozen=True)
class KeyHistory:
    """What is known about a space's keys. ``versions`` is None when that was not recorded."""

    encrypted: bool = True
    versions: frozenset | None = None

    def had(self, version):
        """Can a value have been sealed under this version? Yes whenever that is not known."""
        return version is not None and self.encrypted and (self.versions is None or version in self.versions)

    def never_sealed(self, field, raw):
        """True only when no key of the space can have written this value, so it is typed text."""
        if not is_envelope(raw) or not can_be_typed(field):
            return False
        if not self.had(named_version(raw)):
            return True
        try:
            parse_envelope(raw)
        except PiiMalformedEnvelope:
            # A cut or changed real value keeps its nonce part. It must stay an error: read as text,
            # the next save would encrypt the damage and nothing would report it any more.
            return len(raw.split(":")[4]) != NONCE_CHARACTERS
        return False


def encryption_was_on(*, using="default", enabled=None):
    """Encryption cannot be switched on before a search key is bound, and that row is never deleted."""
    from .models import SearchKeyGeneration

    enabled = settings.PII_ENCRYPTION_ENABLED if enabled is None else enabled
    return enabled or SearchKeyGeneration.objects.using(using).exists()


def key_history(makerspace_id, *, using="default", enabled=None):
    """Every version the space ever had. Key rows are never deleted; the audit log says so twice.

    For a restored copy of a database, ``using`` names it and ``enabled`` says if encryption was on there.
    """
    from apps.audit.models import AuditLog

    from .models import MakerspaceEncryptionKey

    versions = set(MakerspaceEncryptionKey.objects.using(using).filter(
        makerspace_id=makerspace_id).values_list("version", flat=True))
    for meta in AuditLog.objects.using(using).filter(
            makerspace_id=makerspace_id, action__startswith="encryption.dek_").values_list("meta", flat=True):
        versions.update((meta or {}).get("versions") or ())
    return KeyHistory(encryption_was_on(using=using, enabled=enabled), frozenset(versions))


def is_typed_text(instance, field, raw):
    """For a value that did not open: is it text, or a real value that must keep failing?"""
    if not is_envelope(raw) or not can_be_typed(field):
        return False
    state = instance.__dict__
    if field.field_name in state.get("_pii_typed", ()) or (
            instance._state.adding and field.field_name not in state.get("_pii_raw_values", {})):
        return True  # still in memory: the save refuses it
    makerspace_id = makerspace_id_for(instance, field)
    if makerspace_id is None:
        return True  # platform mail, which is never encrypted
    return key_history(makerspace_id).never_sealed(field, raw)


def open_value(instance, field, raw, load_dek):
    """``(plaintext, True)`` for a real value, ``(raw, False)`` for text that only looks like one."""
    makerspace_id = makerspace_id_for(instance, field)
    scope = {"event_id": instance_event_id(instance, field), "_instance": instance} if strict_active() else {}
    try:
        return decrypt_with_key_loader(
            raw, makerspace_id=makerspace_id, table=instance._meta.db_table, pk=instance.pk,
            field=field.field_name, load_dek=load_dek, **scope).decode("utf-8"), True
    except PiiUnavailable:
        if is_typed_text(instance, field, raw):
            return raw, False
        raise


def keys_loader(keys):
    """A loader over keys already in memory; a version that is not there is an unavailable key."""
    def load(version):
        try:
            return keys[version]  # not ``in``: a mapping that unwraps on demand answers only when asked
        except KeyError:
            raise PiiKeyUnavailable() from None
    return load


def neutral(value):
    """The same text with one leading space, so nothing can take it for an encrypted value."""
    return f" {value}" if is_envelope(value) else value


def typed_fields(instance, names=None):
    """Mapped fields holding look-alike text that a caller assigned (not a value loaded from the row)."""
    state = instance.__dict__
    prepared, typed = state.get("_pii_raw_values", {}), state.get("_pii_typed", ())
    for field in fields_for(instance):
        name = field.field_name
        if (names is None or name in names) and is_envelope(state.get(name)) and not prepared.get(name) and (
                instance._state.adding or name in typed):
            yield field


def settle_typed(instance, names=None):
    """Refuse typed look-alike text before a write, or make it harmless in a composed row."""
    for field in typed_fields(instance, names):
        if field.model_label not in COMPOSED_LABELS:
            raise ReservedText(field.field_name)
        setattr(instance, field.field_name, neutral(instance.__dict__[field.field_name]))


def settle_update(model, values):
    """The same rule for ``QuerySet.update``; returns the values to write."""
    settled = dict(values)
    for field in fields_for(model):
        value = settled.get(field.field_name)
        if is_envelope(value):
            if field.model_label not in COMPOSED_LABELS:
                raise ReservedText(field.field_name)
            settled[field.field_name] = neutral(value)
    return settled
