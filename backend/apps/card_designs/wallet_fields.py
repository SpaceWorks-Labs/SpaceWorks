"""A push token is a capability to wake someone's phone, so it is encrypted at rest."""
from django.db import models

from apps.makerspaces.secrets import decrypt_value, encrypt_value


class EncryptedTextField(models.TextField):
    """Reads and writes plain text in Python; the column holds the Fernet envelope.

    Not for lookups: the envelope is different every time. A value written before the field was
    encrypted reads as it is.
    """

    def from_db_value(self, value, expression, connection):
        return decrypt_value(value) if value else value

    def get_prep_value(self, value):
        return encrypt_value(super().get_prep_value(value))
