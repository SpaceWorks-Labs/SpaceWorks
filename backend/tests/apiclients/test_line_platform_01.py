from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone
from oauth2_provider.contrib.rest_framework import OAuth2Authentication
from oauth2_provider.models import get_application_model
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, Throttled
from rest_framework.test import APIRequestFactory

from apps.apiclients import person_auth, person_scopes
from apps.apiclients.models import ApiClient
from apps.apiclients.models_tokens import OAuthAppRegistration, OAuthConsent
from apps.apiclients.scope_registry_coverage import out_of_scope_reason
from apps.makerspaces.models import Makerspace
from tests.accounts.reauth_helpers import force_recent_control_login
from tests.accounts.ua1_helpers import person, platform
from tests.stage4.helpers import bearer_client


def test_person_credential_throttle_survives_eviction_and_still_limits(settings, monkeypatch):
    settings.PERSON_CREDENTIAL_RATE_PER_MINUTE = 1
    cache = Mock()
    cache.add.side_effect = [False, True, False]
    cache.incr.side_effect = [ValueError("Key disappeared"), 2]
    monkeypatch.setattr(person_auth, "cache", cache)
    person_auth._throttle("pat:1")
    with pytest.raises(Throttled) as failure:
        person_auth._throttle("pat:1")
    assert (failure.value.status_code, failure.value.get_codes()) == (429, "throttled")
    assert [call.args[1] for call in cache.add.call_args_list] == [1, 1, 1]


@pytest.mark.django_db
def test_control_deactivates_originless_legacy_client(client):
    root = platform("line-platform-api-client-root")
    space = Makerspace.objects.create(name="Legacy API client", slug="line-platform-api-client")
    row = ApiClient.objects.create(makerspace=space, label="Originless client",
                                   allowed_origins=[], secret_encrypted=b"old", is_active=True)
    force_recent_control_login(client, root)
    url = reverse("admin:apiclients_apiclient_change", args=[row.pk])
    form = {"label": row.label, "makerspace": str(space.pk), "allowed_origins": "[]", "_save": "Save"}
    response = client.post(url, form, HTTP_HOST="localhost", REMOTE_ADDR="127.0.0.1")
    assert response.status_code == 302
    row.refresh_from_db()
    assert row.is_active is False and row.allowed_origins == []
    response = client.post(url, {**form, "is_active": "on"}, HTTP_HOST="localhost", REMOTE_ADDR="127.0.0.1")
    assert response.status_code == 200
    assert response.context["adminform"].form.errors.as_data()["allowed_origins"][0].messages == [
        "At least one allowed origin is required.",
    ]
    row.refresh_from_db()
    assert row.is_active is False


@pytest.mark.parametrize("path", ["/api/v1/media", "/api/v1/metrics", "/api/v1/metrics/"])
def test_account_scope_does_not_match_a_different_path_segment(path):
    request = APIRequestFactory().get(path)
    with pytest.raises(PermissionDenied) as failure:
        person_scopes.admit(request, [person_scopes.ACCOUNT_READ], None)
    assert (failure.value.status_code, failure.value.get_codes()) == (403, "permission_denied")
    expected = None if path.endswith("media") else "Prometheus metrics: a static bearer token."
    assert out_of_scope_reason(path.lstrip("/")) == expected


@pytest.mark.parametrize("path", ["/api/v1/me", "/api/v1/me/messages"])
def test_account_scope_reaches_the_me_segment(path):
    person_scopes.admit(APIRequestFactory().get(path), [person_scopes.ACCOUNT_READ], None)


@pytest.fixture
def connection_rows():
    space = Makerspace.objects.create(name="App scope", slug="line-platform-oauth")
    user = person("line-platform-oauth-person")
    app = get_application_model().objects.create(
        name="Calendar", client_type="public", authorization_grant_type="authorization-code",
    )
    registration = OAuthAppRegistration.objects.create(application=app, makerspace=space, allowed_scopes=["account:read"])
    OAuthConsent.objects.create(application=app, user=user, scopes=["account:read"])
    return space, user, app, registration


@pytest.mark.django_db
@pytest.mark.parametrize("state", ["aborted", "archived", "suspended"])
def test_oauth_bearer_rechecks_space_servability(connection_rows, monkeypatch, state):
    space, user, app, _ = connection_rows
    token = SimpleNamespace(application=app, pk=5, scope="account:read")
    monkeypatch.setattr(OAuth2Authentication, "authenticate", lambda *args: (user, token))
    monkeypatch.setattr(person_auth, "_throttle", Mock())
    authentication = person_auth.OAuthPersonAuthentication()
    request = APIRequestFactory().get("/api/v1/me", HTTP_AUTHORIZATION="Bearer swoa_test")
    assert authentication.resolve_credential(request)[0] == user
    changes = {"archived_at": timezone.now()} if state == "archived" else {"lifecycle_state": state}
    Makerspace.objects.filter(pk=space.pk).update(**changes)
    with pytest.raises(AuthenticationFailed) as failure:
        authentication.resolve_credential(request)
    assert (failure.value.status_code, failure.value.get_codes()) == (401, "authentication_failed")
    assert str(failure.value.detail) == "This app connection is no longer active."


@pytest.mark.django_db
def test_connected_app_revoke_conceals_apps_without_a_grant(connection_rows):
    _, owner, app, _ = connection_rows
    other = person("line-platform-oauth-other")
    client = bearer_client(other)
    for pk in (app.pk, app.pk + 10_000):
        response = client.delete(reverse("auth-connected-app-revoke", args=[pk]))
        assert (response.status_code, response.data["code"]) == (404, "not_found")
    assert OAuthConsent.objects.filter(user=owner, application=app).exists()
    path = reverse("auth-connected-app-revoke", args=[app.pk])
    owner_client = bearer_client(owner)
    assert owner_client.delete(path).status_code == 204
    replay = owner_client.delete(path)
    assert (replay.status_code, replay.data["code"]) == (404, "not_found")


@pytest.mark.django_db
@pytest.mark.parametrize("state", ["archived", "suspended", "retired-app"])
def test_code_exchange_and_refresh_stop_with_the_space_and_resume_with_it(connection_rows, monkeypatch, state):
    """aud-security P2-F9."""
    from oauth2_provider.oauth2_validators import OAuth2Validator

    from apps.apiclients.oauth_provider import SpaceWorksOAuth2Validator
    space, _user, app, registration = connection_rows
    for name in ("validate_code", "validate_refresh_token"):
        monkeypatch.setattr(OAuth2Validator, name, lambda *args, **kwargs: True)

    def answers():
        client = get_application_model().objects.get(pk=app.pk)
        validator = SpaceWorksOAuth2Validator()
        return (validator.validate_code(app.client_id, "code", client, None),
                validator.validate_refresh_token("refresh", client, None))

    assert answers() == (True, True)
    if state == "retired-app":
        OAuthAppRegistration.objects.filter(pk=registration.pk).update(is_active=False)
    else:
        Makerspace.objects.filter(pk=space.pk).update(
            **({"archived_at": timezone.now()} if state == "archived" else {"lifecycle_state": state}))
    assert answers() == (False, False)
    OAuthAppRegistration.objects.filter(pk=registration.pk).update(is_active=True)
    Makerspace.objects.filter(pk=space.pk).update(archived_at=None, lifecycle_state=space.lifecycle_state)
    assert answers() == (True, True)
