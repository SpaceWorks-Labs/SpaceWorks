"""Deployment-keyed recipient hashes and the common suppression lookup.

New hashes use ``MESSAGING_RECIPIENT_HASH_KEY`` (else ``SECRET_KEY``). A suppression is
also found when it was stored under ``SECRET_KEY`` or an earlier one. Earlier keys are listed in
``MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS``, which is read only here: a leaked key can stay there
without being accepted for anything else (persona-fx-backup-r2 F1).
"""
from django.conf import settings
from django.db.models import Q
from django.utils.crypto import salted_hmac

from apps.integrations.models import MessagingRecipientAlias, MessagingSuppression
from .locks import advisory_lock


class RecipientHash(str):
    """The pinned-key hash; ``previous`` holds the same identity under every older key."""

    previous = ()


def _keys():
    pinned = getattr(settings, "MESSAGING_RECIPIENT_HASH_KEY", "") or settings.SECRET_KEY
    keys = [pinned, settings.SECRET_KEY, *getattr(settings, "SECRET_KEY_FALLBACKS", []),
            *getattr(settings, "MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS", [])]
    return list(dict.fromkeys(key for key in keys if key))


def _digest(kind, value, key):
    return salted_hmac("spaceworks.messaging.suppression.v1", f"{kind}:{value}", secret=key,
                       algorithm="sha256").hexdigest()


def recipient_hash(kind, value):
    if kind not in {"phone", "alias"}:
        raise ValueError("Recipient hashes use provider identities only.")
    pinned, *older = _keys()
    digest = RecipientHash(_digest(kind, value, pinned))
    digest.previous = tuple(_digest(kind, value, key) for key in older)
    return digest


def lookup_hashes(digest):
    """Every hash one recipient may have been stored under, the current one first."""
    return [str(digest), *getattr(digest, "previous", ())]


def lock_suppression_key(channel, sender_key, phone_hash):
    advisory_lock(f"messaging-suppression:{channel}:{sender_key}:{phone_hash}")


def suppression_rows(channel, sender_key, phone_hash):
    hashes = lookup_hashes(phone_hash)
    aliases = MessagingRecipientAlias.objects.filter(
        channel=channel, sender_key=sender_key, phone_hash__in=hashes,
    ).values("alias_hash")
    return MessagingSuppression.objects.filter(channel=channel, sender_key=sender_key,
        lifted_at__isnull=True).filter(Q(recipient_hash__in=hashes) | Q(recipient_hash__in=aliases))


def suppressed(channel, sender_key, phone_hash):
    return (MessagingSuppression.objects.filter(channel=channel, sender_key=sender_key,
        recipient_kind="sender", lifted_at=None).exists()
        or suppression_rows(channel, sender_key, phone_hash).exists())


def unmapped_alias_suppressions(sender_key):
    """Caller takes lock_whatsapp_sender before inspecting this sender-wide state."""
    mapped = MessagingRecipientAlias.objects.filter(channel="whatsapp", sender_key=sender_key).values("alias_hash")
    return MessagingSuppression.objects.filter(channel="whatsapp", sender_key=sender_key,
        recipient_kind="alias", lifted_at__isnull=True).exclude(recipient_hash__in=mapped)
