"""GAP-MEMBER2B (decisions 1169, 1172): the OAuth protocol endpoints and personal-token revoke with real objects.

* `authorize/` is a stateless redirect to the console consent screen (the consent route itself is covered elsewhere);
* `token/` refuses a replayed code and a wrong client secret with the typed OAuth error;
* `revoke/` revokes the presented token and a wrong client secret revokes nothing;
* `DELETE auth/access-tokens/<id>` revokes the caller's own token; another person's id answers exactly like a missing one.
"""
from urllib.parse import parse_qs, urlsplit

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.apiclients.models_tokens import PersonalAccessToken
from apps.audit.models import AuditLog
from tests.api_r2.test_person_credentials import REDIRECT, _bearer, _create, _person, _query, _register
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db
PROBE = "/api/v1/member/organizations/"
PROTOCOL = "/api/v1/oauth/"


def _grant(slug):
    app = _register(make_space(slug)).json()
    verifier, query = _query(app)
    decided = authenticated_client(_person(f"{slug}-person")).post(f"/api/v1/auth/oauth/authorize?{query}", {"allow": True},
                                                                   format="json")
    code = parse_qs(urlsplit(decided.json()["redirect_to"]).query)["code"][0]
    return app, verifier, code


def _exchange(app, verifier, code, **changes):
    body = {"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT, "client_id": app["client_id"],
            "client_secret": app["client_secret"], "code_verifier": verifier, **changes}
    return APIClient().post(PROTOCOL + "token/", body)


def test_authorize_redirects_the_browser_to_the_console_consent_screen_with_the_same_query():
    base = (settings.PUBLIC_APP_BASE_URL or "http://localhost:5000").rstrip("/")
    response = APIClient().get(PROTOCOL + "authorize/?client_id=abc&state=s1&scope=account%3Aread")
    assert response.status_code == 302
    assert response["Location"] == f"{base}/oauth/authorize?client_id=abc&state=s1&scope=account%3Aread"


def test_token_refuses_a_replayed_code_and_a_wrong_client_secret_with_the_typed_oauth_error():
    app, verifier, code = _grant("gm2b-token")
    wrong = _exchange(app, verifier, code, client_secret="not-the-secret")
    assert (wrong.status_code, wrong.json()["error"]) == (401, "invalid_client")
    first = _exchange(app, verifier, code)
    assert first.status_code == 200 and first.json()["access_token"].startswith("swoa_")
    replay = _exchange(app, verifier, code)
    assert (replay.status_code, replay.json()["error"]) == (400, "invalid_grant")


def test_revoke_removes_the_presented_token_and_a_wrong_client_secret_revokes_nothing():
    app, verifier, code = _grant("gm2b-revoke")
    access = _exchange(app, verifier, code).json()["access_token"]
    assert _bearer(access).get(PROBE).status_code == 200
    body = {"token": access, "client_id": app["client_id"]}
    wrong = APIClient().post(PROTOCOL + "revoke/", {**body, "client_secret": "not-the-secret"})
    assert wrong.status_code == 401
    assert _bearer(access).get(PROBE).status_code == 200
    ok = APIClient().post(PROTOCOL + "revoke/", {**body, "client_secret": app["client_secret"]})
    assert ok.status_code == 200
    assert _bearer(access).get(PROBE).status_code == 401
    again = APIClient().post(PROTOCOL + "revoke/", {**body, "client_secret": app["client_secret"]})
    assert again.status_code == 200


def test_introspect_is_refused_to_a_token_without_the_introspection_scope_and_to_anonymous_callers():
    app, verifier, code = _grant("gm2b-introspect")
    access = _exchange(app, verifier, code).json()["access_token"]
    anonymous = APIClient().post(PROTOCOL + "introspect/", {"token": access})
    assert anonymous.status_code == 403
    scoped = _bearer(access).post(PROTOCOL + "introspect/", {"token": access})
    assert scoped.status_code == 403
    APIClient().post(PROTOCOL + "revoke/", {"token": access, "client_id": app["client_id"],
                                            "client_secret": app["client_secret"]})
    gone = _bearer(access).post(PROTOCOL + "introspect/", {"token": access})
    assert gone.status_code == 403


def test_a_person_revokes_their_own_token_and_another_persons_id_answers_like_a_missing_one():
    owner, other = _person("gm2b-pat-owner"), _person("gm2b-pat-other")
    mine, theirs = _create(owner).json(), _create(other).json()
    as_owner = authenticated_client(owner)
    foreign = as_owner.delete(f"/api/v1/auth/access-tokens/{theirs['id']}")
    missing = as_owner.delete("/api/v1/auth/access-tokens/999999")
    assert (foreign.status_code, foreign.json()) == (missing.status_code, missing.json())
    assert foreign.status_code == 404
    assert _bearer(theirs["token"]).get(PROBE).status_code == 200
    assert PersonalAccessToken.objects.get(pk=theirs["id"]).revoked_at is None
    assert not AuditLog.objects.filter(action="access_token.revoked").exists()
    assert as_owner.delete(f"/api/v1/auth/access-tokens/{mine['id']}").status_code == 204
    assert _bearer(mine["token"]).get(PROBE).status_code == 401
    assert AuditLog.objects.filter(action="access_token.revoked", target_id=str(mine["id"])).count() == 1
    assert APIClient().delete(f"/api/v1/auth/access-tokens/{mine['id']}").status_code == 401
