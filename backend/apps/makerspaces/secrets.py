import logging

from apps.apiclients.crypto import decrypt_secret, encrypt_secret

PREFIX = "fernet:"
logger = logging.getLogger(__name__)


def encrypt_value(raw):
    if not raw:
        return ""
    value = str(raw)
    if value.startswith(PREFIX):
        return value
    return PREFIX + encrypt_secret(value).decode()


def decrypt_value(stored, *, field=None):
    if not stored:
        return ""
    value = str(stored)
    if not value.startswith(PREFIX):
        if field is not None:
            logger.warning("legacy_plaintext_secret", extra={"secret_field": field})
        return value
    return decrypt_secret(value.removeprefix(PREFIX).encode())
