"""RECOVER-PLATFORM (decision 1217): tenancy of the personal access token create route.

A staff-scope token names a makerspace; the person may only name one where they hold a staff role. A space where they
hold none answers exactly like a space that does not exist, and the home space (the control) is accepted.
"""
import pytest
from django.urls import reverse

from apps.apiclients.models_tokens import PersonalAccessToken
from apps.audit.models import AuditLog
from tests.api_r2.test_person_credentials import _manager
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db
MISSING = 987654


def _create(user, makerspace):
    body = {"name": "Staff sync", "scopes": ["staff:read"], "expires_in_days": 30, "makerspace": makerspace}
    return authenticated_client(user).post(reverse("auth-access-tokens"), body, format="json")


def test_a_staff_token_for_a_foreign_space_answers_like_one_for_a_missing_space_and_the_home_space_is_accepted():
    home, away = make_space("rcp-token-home"), make_space("rcp-token-away")
    staff = _manager(home)
    foreign, missing = _create(staff, away.pk), _create(staff, MISSING)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json()["code"] == missing.json()["code"] == "not_found"
    assert foreign.content == missing.content
    assert not PersonalAccessToken.objects.exists() and not AuditLog.objects.filter(action="access_token.created").exists()
    accepted = _create(staff, home.pk)
    assert accepted.status_code == 201, accepted.content
    assert PersonalAccessToken.objects.filter(pk=accepted.json()["id"]).exists()
    assert AuditLog.objects.filter(action="access_token.created", target_id=str(accepted.json()["id"])).count() == 1
