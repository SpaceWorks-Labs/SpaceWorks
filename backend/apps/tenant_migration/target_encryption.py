"""A moved space arrives with its personal data sealed, so the server it moves to must encrypt too.

With encryption off such values could still be opened, but not searched, and everything written later
would stand beside them as plain text. The answer comes twice: when the file is read, before anybody
decides about people, and again when the import runs, because the setting can change in between.
"""

from django.conf import settings
from django.utils.translation import gettext

from .protocol_errors import ImportStateError


class TargetEncryptionOff(ImportStateError):
    code = "encryption_off"

    def __init__(self):
        super().__init__(gettext(
            "This file holds encrypted personal data, and encryption is switched off on this server. "
            "Switch it on (docs/scoped-pii-encryption.md describes the steps), then upload the file again. "
            "Nothing was imported."
        ))


def require_target_encryption():
    if not settings.PII_ENCRYPTION_ENABLED:
        raise TargetEncryptionOff()
