"""FLOW-MEMBER (decision 1133): the passkey rename/remove cells and phone unlink on an unlinked account.

Fills the cells the passkey and phone suites did not cover: a foreign passkey id is the identical 404, rename needs
recent re-authentication, anonymous is 401, rename is audited, and unlinking a number that was never linked is
idempotent rather than an error.
"""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.models_webauthn import WebAuthnCredential
from apps.audit.models import AuditLog
from tests.accounts.test_passkey_rp_id import origins, register, session  # noqa: F401
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.accounts.test_phone_auth_p8 import UNLINK, sms_on  # noqa: F401
from tests.return_helpers import make_user

pytestmark = pytest.mark.django_db


def _member(name):
    return User.objects.create_user(name, password="Passkey ceremony password 55!")


def test_rename_own_passkey_is_audited_and_trimmed(origins):  # noqa: F811
    user = _member("fm-pk-rename")
    register(user)
    row = WebAuthnCredential.objects.get(user=user)
    response = session(user).patch(f"/api/v1/auth/passkeys/{row.pk}", {"name": "  Desk key  "}, format="json")
    assert response.status_code == 200
    row.refresh_from_db()
    assert row.name == "Desk key"
    assert AuditLog.objects.filter(action="auth.passkey_renamed").exists()


def test_rename_and_remove_need_recent_reauthentication(origins):  # noqa: F811
    user = _member("fm-pk-stale")
    register(user)
    row = WebAuthnCredential.objects.get(user=user)
    stale = session(user, recent=False)
    assert stale.patch(f"/api/v1/auth/passkeys/{row.pk}", {"name": "x"}, format="json").status_code == 403
    assert stale.delete(f"/api/v1/auth/passkeys/{row.pk}").status_code == 403
    row.refresh_from_db()
    assert row.name != "x" and WebAuthnCredential.objects.filter(pk=row.pk).exists()


def test_a_foreign_passkey_id_is_404_for_rename_and_remove_and_changes_nothing(origins):  # noqa: F811
    owner, stranger = _member("fm-pk-owner"), _member("fm-pk-stranger")
    register(owner)
    row = WebAuthnCredential.objects.get(user=owner)
    before = row.name
    api = session(stranger)
    assert api.patch(f"/api/v1/auth/passkeys/{row.pk}", {"name": "stolen"}, format="json").status_code == 404
    assert api.delete(f"/api/v1/auth/passkeys/{row.pk}").status_code == 404
    row.refresh_from_db()
    assert row.name == before


def test_anonymous_cannot_rename_or_remove_a_passkey(origins):  # noqa: F811
    user = _member("fm-pk-anon")
    register(user)
    row = WebAuthnCredential.objects.get(user=user)
    assert APIClient().patch(f"/api/v1/auth/passkeys/{row.pk}", {"name": "x"}, format="json").status_code == 401
    assert APIClient().delete(f"/api/v1/auth/passkeys/{row.pk}").status_code == 401


def test_unlinking_a_number_that_was_never_linked_is_idempotent(sms_on):  # noqa: F811
    user = make_user("fm-phone-unlinked", role=User.Role.REQUESTER, password="pw-strong-123")
    assert user.phone_e164 == ""
    client = APIClient()
    client.force_authenticate(user=user)
    assert client.delete(UNLINK).status_code == 403  # a way to sign in changes only after a fresh proof
    force_recent_authenticate(client, user)
    assert client.delete(UNLINK).status_code == 200
    user.refresh_from_db()
    assert user.phone_e164 == "" and user.phone_verified_at is None


def test_phone_unlink_is_401_for_anonymous(sms_on):  # noqa: F811
    assert APIClient().delete(UNLINK).status_code == 401
