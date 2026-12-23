"""backend-B17 (known item): wallet push tokens are encrypted at rest (database-free field checks)."""
from cryptography.fernet import Fernet

from apps.card_designs.models import WalletDeviceRegistration


def test_the_push_token_column_holds_ciphertext_and_reads_back_plain(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    field = WalletDeviceRegistration._meta.get_field("push_token")
    stored = field.get_prep_value("abc123")
    assert "abc123" not in stored
    assert field.from_db_value(stored, None, None) == "abc123"
    assert field.from_db_value("written-before", None, None) == "written-before"
    assert field.get_prep_value("") == ""
