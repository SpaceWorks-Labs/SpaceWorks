from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.card_designs.wallet import credential_parsing, credential_service, credentials


@pytest.mark.parametrize("raw", ['{"client_email":"a@b","private_key":17}', '[' * 1500 + ']' * 1500])
def test_malformed_google_credentials_fail_on_the_service_account_field(raw):
    with pytest.raises(ValidationError) as caught:
        credential_parsing.parse_google({"google_issuer_id": "123", "google_service_account": raw}, {})
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {"google_service_account": ["invalid"]})


def test_google_issuer_rejects_non_ascii_digits():
    with pytest.raises(ValidationError) as caught:
        credential_parsing.parse_google({"google_issuer_id": "١٢٣"}, {})
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {"google_issuer_id": ["invalid"]})


def test_credentials_repr_omits_signing_material():
    apple = credentials.AppleCredentials("pass.example", "TEAM", b"cert-secret", b"apple-secret", b"wwdr", "space")
    google = credentials.GoogleCredentials("123", "class", "a@b.com", "google-secret", "space")
    assert "secret" not in repr(apple)
    assert "secret" not in repr(google)


def test_unreadable_deployment_credentials_are_unavailable(monkeypatch):
    class MissingFile:
        def read_text(self, *, encoding):
            raise FileNotFoundError

    monkeypatch.setattr(credentials, "settings", SimpleNamespace(WALLET_GOOGLE_ISSUER_ID="123"))
    monkeypatch.setattr(credentials, "_file", lambda name: MissingFile())
    assert credentials._google_from_file() is None


@pytest.mark.django_db
def test_stale_first_wallet_settings_write_updates_existing_singleton(monkeypatch):
    row = credential_service.platform_row(create=True)
    stale_row = credential_service.platform_row(create=True)
    assert row._state.adding and stale_row._state.adding
    monkeypatch.setattr(credential_service, "_record", lambda *args: None)

    def apply_google(target, data):
        target.google_issuer_id = data["google_issuer_id"]
        return True, ""

    monkeypatch.setattr(credential_service, "_apply_google", apply_google)
    credential_service.save(None, row, {"google_issuer_id": "123"}, scope="platform")
    saved = credential_service.save(None, stale_row, {"clear_apple": True}, scope="platform")
    assert saved.google_issuer_id == "123"
