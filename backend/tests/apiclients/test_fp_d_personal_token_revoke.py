import pytest
from django.urls import reverse

from apps.apiclients.models_tokens import PersonalAccessToken
from apps.audit.models import AuditLog
from tests.api_r2.test_person_credentials import _person
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def test_repeated_personal_token_revocation_writes_one_audit_row():
    owner = _person("fp-d-token-owner")
    token, _ = PersonalAccessToken.issue(
        user=owner, name="Sync", scopes=["account:read"], makerspace=None, days=30, mfa_claims={},
    )
    url = reverse("auth-access-token-revoke", args=[token.pk])
    client = authenticated_client(owner)

    first = client.delete(url)
    assert (first.status_code, first.content) == (204, b"")
    token.refresh_from_db()
    revoked_at = token.revoked_at
    assert revoked_at is not None
    replay = client.delete(url)
    assert (replay.status_code, replay.content) == (204, b"")
    token.refresh_from_db()
    assert token.revoked_at == revoked_at
    assert AuditLog.objects.filter(actor=owner, action="access_token.revoked", target_id=str(token.pk)).count() == 1
