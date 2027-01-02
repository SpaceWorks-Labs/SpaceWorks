"""A delegated bearer must cover a locked space and route before learning about the lock."""

from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from django.utils import timezone
from oauth2_provider.models import get_access_token_model
from rest_framework.test import APIClient

from apps.accounts import staff_identity
from apps.accounts.credential_revocation import revoke_all_credentials
from apps.accounts.models import User
from apps.accounts.models_mfa import UserMFA
from apps.apiclients.models_tokens import OAuthAppRegistration, OAuthConsent
from apps.makerspaces.models import VolunteerHourEntry
from apps.space_controls.services_access import set_read_only
from tests.accounts.account_factories import grant_staff_role, make_membership
from tests.api_r2.test_person_credentials import REDIRECT, _bearer, _create, _query, _register
from tests.census.switches_census_D13 import world
from tests.census.test_connections_census_D13_write_routes import route
from tests.hardware_requests.test_phase2_person_credential_boundary import delegated_credential
from tests.makerspaces.test_hidden_space_and_export_1129 import MISSING, _lock
from tests.return_helpers import authenticated_client, make_member, make_space, make_user

pytestmark = pytest.mark.django_db(transaction=True)
LOCKS = [("read_only", "space_read_only"), ("frozen", "tenant_migration_quiesced")]


@pytest.fixture(autouse=True)
def delegated_routes(settings):
    settings.API_CLIENT_AUTH_REQUIRED = False
    settings.HMAC_PROTECTED_PATH_PREFIXES = ["/api/v1/public/"]


def _token(kind, actor, space, scopes, *, session=None):
    if kind == "pat":
        binding = {"makerspace": space.pk} if any(scope.startswith("staff:") for scope in scopes) else {}
        if session is None:
            response = _create(actor, scopes=scopes, **binding)
        else:
            response = session.post("/api/v1/auth/access-tokens", {
                "name": "Sync", "scopes": scopes, "expires_in_days": 30, **binding,
            }, format="json")
        assert response.status_code == 201, response.content
        return response.json()["token"]
    registered = _register(space, allowed_scopes=scopes)
    assert registered.status_code == 201, registered.content
    app = registered.json()
    verifier, query = _query(app, scope=" ".join(scopes))
    session = session if session is not None else authenticated_client(actor)
    consent = session.post(f"/api/v1/auth/oauth/authorize?{query}", {"allow": True}, format="json")
    assert consent.status_code == 200, consent.content
    code = parse_qs(urlsplit(consent.json()["redirect_to"]).query)["code"][0]
    exchanged = APIClient().post("/api/v1/oauth/token/", {
        "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
        "client_id": app["client_id"], "client_secret": app["client_secret"], "code_verifier": verifier,
    })
    assert exchanged.status_code == 200, exchanged.content
    return exchanged.json()["access_token"]


def _staff_post(client, space):
    path, body, _ = route(space, "bulk_import")
    return client.post(path, body, format="json")


def _member_post(client, space_id):
    return client.post(f"/api/v1/member/makerspaces/{space_id}/volunteer-hours", {
        "minutes": 30, "worked_on": (timezone.now().date() - timedelta(days=1)).isoformat(),
    }, format="json")


def _assert_same_refusal(answer, missing, status, code):
    assert (missing.status_code, missing.json()["code"]) == (status, code), missing.content
    assert (answer.status_code, answer.json()["code"]) == (status, code), answer.content
    assert answer.content == missing.content
    assert {key: value for key, value in answer.headers.items() if key != "X-Request-ID"} == {
        key: value for key, value in missing.headers.items() if key != "X-Request-ID"
    }


@pytest.mark.parametrize("kind", ["pat", "oauth"])
@pytest.mark.parametrize("state,code", LOCKS)
def test_delegated_bearer_concealment_and_revocation(kind, state, code):
    space = world("person-token-locked", {"bulk_import"})
    member = make_member("locked-token-member", space)
    make_membership(member, space)
    home = make_space("person-token-outsider-home")
    outsider = make_member("locked-token-outsider", home)
    member_client = _bearer(delegated_credential(kind, member, space))
    outsider_client = _bearer(delegated_credential(kind, outsider, home))

    if state == "read_only":
        root = User.objects.get(username="d13-settings-root")
        set_read_only(root, space.pk, "Verify delegated bearer concealment for a read-only space.")
    else:
        _lock(space, state)
    path, body, _ = route(space, "bulk_import")
    missing_path = path.replace(f"/makerspace/{space.pk}/", f"/makerspace/{MISSING}/")

    refused = member_client.post(path, body, format="json")
    assert (refused.status_code, refused.json()["code"]) == (423, code), refused.content

    concealed = outsider_client.post(path, body, format="json")
    outsider_missing = outsider_client.post(missing_path, body, format="json")
    _assert_same_refusal(concealed, outsider_missing, 404, "not_found")

    revoke_all_credentials(member, reason="Verify revoked bearer concealment.")
    missing = member_client.post(missing_path, body, format="json")
    revoked = member_client.post(path, body, format="json")
    assert (missing.status_code, missing.json()["code"]) == (401, "authentication_failed"), missing.content
    assert (revoked.status_code, revoked.json()["code"]) == (401, "authentication_failed"), revoked.content
    assert revoked.content == missing.content
    assert revoked["WWW-Authenticate"] == missing["WWW-Authenticate"] == 'Bearer realm="api"'


@pytest.mark.parametrize("kind", ["pat", "oauth"])
@pytest.mark.parametrize("state", [state for state, _ in LOCKS])
def test_bound_credential_conceals_other_space_even_with_standing(kind, state):
    home = make_space("delegated-binding-home")
    away = world("delegated-binding-away", {"bulk_import", "membership"}, {"membership.volunteer_credit"})
    actor = make_member("delegated-binding-actor", home)
    grant_staff_role(actor, away)
    make_membership(actor, home)
    make_membership(actor, away)
    client = _bearer(_token(kind, actor, home, ["staff:write", "account:write"]))
    _lock(away, state)

    path, body, _ = route(away, "bulk_import")
    missing_path = path.replace(f"/makerspace/{away.pk}/", f"/makerspace/{MISSING}/")
    _assert_same_refusal(client.post(path, body, format="json"), client.post(missing_path, body, format="json"),
                         404, "not_found")
    # The account scope ordinarily covers member routes without checking the staff binding.
    _assert_same_refusal(_member_post(client, away.pk), _member_post(client, MISSING), 404, "not_found")


@pytest.mark.parametrize("kind", ["pat", "oauth"])
@pytest.mark.parametrize("scope", ["staff:read", "account:write"])
def test_credential_without_staff_write_scope_gets_missing_space_response(kind, scope):
    space = world("delegated-scope", {"bulk_import"})
    actor = make_member("delegated-scope-actor", space)
    client = _bearer(_token(kind, actor, space, [scope]))
    _lock(space, "read_only")

    path, body, _ = route(space, "bulk_import")
    missing_path = path.replace(f"/makerspace/{space.pk}/", f"/makerspace/{MISSING}/")
    _assert_same_refusal(client.post(path, body, format="json"), client.post(missing_path, body, format="json"),
                         404, "not_found")


@pytest.mark.parametrize("kind", ["pat", "oauth"])
@pytest.mark.parametrize("account_state", ["restricted", "suspended", "unverified_email", "mfa_changed"])
def test_locked_space_preserves_independent_account_refusals(kind, account_state):
    space = world("delegated-account-refusal", {"membership"}, {"membership.volunteer_credit"})
    actor = make_user("delegated-account-actor", access_status=User.AccessStatus.ACTIVE)
    make_membership(actor, space)
    client = _bearer(_token(kind, actor, space, ["account:write"]))
    users = User.objects.filter(pk=actor.pk)
    if account_state == "unverified_email":
        users.update(self_registered_at=timezone.now(), email_verified_at=None)
        code = "authentication_failed"
    elif account_state == "mfa_changed":
        # Make the captured proof stale while keeping the credential row live.
        UserMFA.objects.update_or_create(user=actor, defaults={"version": uuid4()})
        code = "mfa_required"
    else:
        users.update(access_status=account_state)
        code = f"account_{account_state}"
    ordinary = _member_post(client, space.pk)
    _lock(space, "read_only")
    _assert_same_refusal(_member_post(client, space.pk), ordinary, 401, code)


@pytest.mark.parametrize("change", ["disable_app", "remove_consent", "narrow_app", "narrow_consent"])
def test_locked_space_checks_live_oauth_connection(change):
    space = world("delegated-oauth-refusal", {"bulk_import"})
    actor = make_member("delegated-oauth-actor", space)
    raw = _token("oauth", actor, space, ["staff:read", "staff:write"])
    access = get_access_token_model().objects.get(token=raw)
    registration = OAuthAppRegistration.objects.filter(application_id=access.application_id)
    consent = OAuthConsent.objects.filter(application_id=access.application_id, user=actor)
    if change == "disable_app":
        assert registration.update(is_active=False) == 1
    elif change == "remove_consent":
        deleted, _ = consent.delete()
        assert deleted == 1
    elif change == "narrow_app":
        assert registration.update(allowed_scopes=["staff:read"]) == 1
    else:
        assert consent.update(scopes=["staff:read"]) == 1
    access.refresh_from_db()
    assert access.expires > timezone.now() and "staff:write" in access.scope.split()
    client = _bearer(raw)
    ordinary = _staff_post(client, space)
    _lock(space, "frozen")
    refused = _staff_post(client, space)
    if change in {"disable_app", "remove_consent"}:
        _assert_same_refusal(refused, ordinary, 401, "authentication_failed")
        assert refused.json()["detail"] == "This app connection is no longer active."
    else:
        assert (ordinary.status_code, ordinary.json()["code"]) == (403, "permission_denied"), ordinary.content
        path, body, _ = route(space, "bulk_import")
        missing = client.post(path.replace(f"/makerspace/{space.pk}/", f"/makerspace/{MISSING}/"), body, format="json")
        _assert_same_refusal(refused, missing, 404, "not_found")


@pytest.mark.parametrize("kind", ["pat", "oauth"])
@pytest.mark.parametrize("state", ["read_only", "frozen", "suspended", "suspended_frozen"])
def test_community_member_delegated_write_conceals_each_lock(kind, state):
    space = world("delegated-community", {"membership"}, {"membership.volunteer_credit"})
    actor = make_user("delegated-community-actor", access_status=User.AccessStatus.ACTIVE)
    make_membership(actor, space)
    assert not staff_identity.has_staff_role(actor)
    client = _bearer(_token(kind, actor, space, ["account:write"]))
    opened = _member_post(client, space.pk)
    assert opened.status_code == 201, opened.content
    if state == "suspended_frozen":
        _lock(space, "suspended")
        _lock(space, "frozen")
    else:
        _lock(space, state)

    refused = _member_post(client, space.pk)
    # An app connection belongs to its space: while that is paused it answers every target alike.
    cut_off = kind == "oauth" and state.startswith("suspended")
    _assert_same_refusal(refused, _member_post(client, MISSING),
                         *((401, "authentication_failed") if cut_off else (404, "not_found")))
    assert VolunteerHourEntry.objects.filter(makerspace=space, member=actor).count() == 1


@pytest.mark.parametrize("kind", ["pat", "oauth"])
def test_member_read_scope_gets_ordinary_missing_space_refusal(kind):
    space = world("delegated-member-read", {"membership"}, {"membership.volunteer_credit"})
    actor = make_user("delegated-member-reader", access_status=User.AccessStatus.ACTIVE)
    make_membership(actor, space)
    client = _bearer(_token(kind, actor, space, ["account:read"]))
    _lock(space, "read_only")
    _assert_same_refusal(_member_post(client, space.pk), _member_post(client, MISSING), 403, "permission_denied")


@pytest.mark.parametrize("kind", ["pat", "oauth"])
def test_bulk_import_lock_requires_edit_inventory(kind):
    space = world("delegated-import-action", {"bulk_import"})
    actor = make_member("delegated-event-manager", space, membership_role="event_manager")
    client = _bearer(_token(kind, actor, space, ["staff:write"]))
    ordinary = _staff_post(client, space)
    assert (ordinary.status_code, ordinary.json()["code"]) == (403, "permission_denied"), ordinary.content
    _lock(space, "frozen")
    path, body, _ = route(space, "bulk_import")
    missing = client.post(path.replace(f"/makerspace/{space.pk}/", f"/makerspace/{MISSING}/"), body, format="json")
    _assert_same_refusal(_staff_post(client, space), missing, 404, "not_found")
