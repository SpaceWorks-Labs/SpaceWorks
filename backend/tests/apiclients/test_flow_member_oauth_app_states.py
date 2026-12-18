"""FLOW-MEMBER (decision 1139): an OAuth app edited or deleted while people are connected to it.

Switching an app off stops every connection at use time without deleting a consent; switching it back on revives
them; narrowing its scopes shrinks what a live token may do; deleting it ends every connection and its consents.
"""
from urllib.parse import parse_qs, urlsplit

import pytest
from rest_framework.test import APIClient

from apps.apiclients.models_tokens import OAuthAppRegistration, OAuthConsent
from apps.audit.models import AuditLog
from tests.api_r2.test_person_credentials import (
    REDIRECT, _bearer, _manager, _person, _query, _register,
)
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db
PROBE = "/api/v1/member/organizations/"


def _connected(slug):
    space = make_space(slug)
    app = _register(space).json()
    person = _person(f"{slug}-person")
    verifier, query = _query(app)
    decided = authenticated_client(person).post(f"/api/v1/auth/oauth/authorize?{query}", {"allow": True}, format="json")
    assert decided.status_code == 200, decided.content
    code = parse_qs(urlsplit(decided.json()["redirect_to"]).query)["code"][0]
    tokens = APIClient().post("/api/v1/oauth/token/", {
        "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT, "client_id": app["client_id"],
        "client_secret": app["client_secret"], "code_verifier": verifier})
    assert tokens.status_code == 200, tokens.content
    return space, app, person, tokens.json()["access_token"], authenticated_client(_manager(space))


def _patch(manager, app, body):
    return manager.patch(f"/api/v1/admin/oauth-apps/{app['id']}", body, format="json")


def test_switching_the_app_off_stops_a_live_token_and_switching_it_on_revives_it():
    _space, app, person, access, manager = _connected("fm-oauth-toggle")
    assert _bearer(access).get(PROBE).status_code == 200
    assert _patch(manager, app, {"is_active": False}).status_code == 200
    assert _bearer(access).get(PROBE).status_code == 401
    assert OAuthConsent.objects.filter(user=person).count() == 1  # the consent is kept, nothing is lost
    assert _patch(manager, app, {"is_active": True}).status_code == 200
    assert _bearer(access).get(PROBE).status_code == 200
    assert AuditLog.objects.filter(action="oauth_app.updated", target_id=str(app["id"])).count() == 2


def test_narrowing_the_apps_scopes_shrinks_a_live_token_without_revoking_the_consent():
    _space, app, person, access, manager = _connected("fm-oauth-narrow")
    assert _patch(manager, app, {"allowed_scopes": ["account:write"]}).status_code == 200
    assert OAuthAppRegistration.objects.get(application_id=app["id"]).allowed_scopes == ["account:write"]
    assert _bearer(access).get(PROBE).status_code in (401, 403)  # account:read is no longer in the intersection
    assert OAuthConsent.objects.filter(user=person).count() == 1
    assert _patch(manager, app, {"allowed_scopes": ["account:read"]}).status_code == 200
    assert _bearer(access).get(PROBE).status_code == 200  # widening back restores it: scopes are intersected at use time


def test_deleting_the_app_ends_every_connection_and_removes_its_consents():
    _space, app, person, access, manager = _connected("fm-oauth-delete")
    assert manager.delete(f"/api/v1/admin/oauth-apps/{app['id']}").status_code == 204
    assert _bearer(access).get(PROBE).status_code == 401
    assert not OAuthConsent.objects.filter(user=person).exists()
    assert not OAuthAppRegistration.objects.filter(application_id=app["id"]).exists()
    assert AuditLog.objects.filter(action="oauth_app.deleted", target_id=str(app["id"])).count() == 1
    assert manager.delete(f"/api/v1/admin/oauth-apps/{app['id']}").status_code == 404


def test_only_a_manager_may_edit_or_delete_and_anonymous_is_401_and_nothing_changes():
    from tests.accounts.account_factories import make_staff
    space, app, _person_row, access, _manager_client = _connected("fm-oauth-roles")
    reader = authenticated_client(make_staff(space, username="fm-oauth-reader", role_slug="inventory_manager"))
    url = f"/api/v1/admin/oauth-apps/{app['id']}"
    assert reader.patch(url, {"is_active": False}, format="json").status_code == 403
    assert reader.delete(url).status_code == 403
    assert APIClient().patch(url, {"is_active": False}, format="json").status_code == 401
    assert APIClient().delete(url).status_code == 401
    assert OAuthAppRegistration.objects.get(application_id=app["id"]).is_active is True
    assert _bearer(access).get(PROBE).status_code == 200
