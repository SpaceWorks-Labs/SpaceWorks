"""MEMBER-FINISH-A (decisions 1208, 1220): hosted-IdP linking closed and tenancy, and the GitHub callback closed.

Real signed tokens from the shared test key (`hosted_idp_helpers`), the real nonce endpoint and identity resolution; no
provider is called. A closed state is the switch being off, the account being the wrong kind, or the provider already
being linked: each is a typed refusal that writes no identity and leaves the nonce unspent when it is refused first.
The tenancy cell here is identity ownership: another member's hosted identity can never be attached to this account.
"""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.models_hosted_idp import HostedIdpConsumedToken
from apps.accounts.models_social import SocialIdentity, SocialLoginNonce, SocialSurface
from apps.accounts.services_social_identity import SocialResolutionError, resolve_social_identity
from tests.accounts.hosted_idp_helpers import (
    ORIGIN, firebase_row, firebase_token, install_jwks, nonce, supabase_row, supabase_token,
)
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.accounts.test_reauthentication import request as session_request

pytestmark = pytest.mark.django_db
LINK = "/api/v1/auth/social/hosted/{slug}/link"


@pytest.fixture(autouse=True)
def _origin_and_keys(settings, monkeypatch):
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    install_jwks(monkeypatch)


def _member(username, **fields):
    return User.objects.create_user(username=username, email=f"{username}@example.test", password="pw-unused-123",
                                    access_status=User.AccessStatus.ACTIVE, **fields)


def _signed_in(user):
    client = APIClient(raise_request_exception=False)
    client.credentials(HTTP_ORIGIN=ORIGIN)
    force_recent_authenticate(client, user, session_request(user, sid=f"session:link-{user.pk}").auth)
    return client


def _link(client, slug, token, provider_key):
    return client.post(LINK.format(slug=slug), {"token": token, "nonce": nonce(client, provider_key)}, format="json")


def test_a_member_links_a_hosted_identity_once_and_a_second_hosted_subject_for_the_same_provider_is_409(monkeypatch):
    firebase_row()
    user = _member("link-live")
    client = _signed_in(user)
    first = _link(client, "firebase", firebase_token(sub="fb-one", email="x@example.test"), "oidc:firebase")
    assert (first.status_code, first.data["provider"]) == (200, "oidc:firebase")
    # The new link is a credential change, so the earlier proof no longer counts.
    second = _link(_signed_in(user), "firebase", firebase_token(sub="fb-two", email="x@example.test"), "oidc:firebase")
    assert (second.status_code, second.data["code"]) == (409, "provider_already_linked")
    assert list(SocialIdentity.objects.filter(user=user).values_list("provider_sub", flat=True)) == ["fb-one"]


def test_the_link_is_closed_when_the_social_switch_is_off_or_the_provider_is_disabled_and_the_nonce_is_not_spent(monkeypatch):
    row = supabase_row()
    user = _member("link-off")
    client = _signed_in(user)
    raw = nonce(client, "oidc:supabase")
    monkeypatch.setattr("apps.accounts.views_hosted_idp.social_login_enabled", lambda: False)
    off = client.post(LINK.format(slug="supabase"), {"token": supabase_token(sub="sb-off"), "nonce": raw}, format="json")
    assert (off.status_code, off.data["code"]) == (404, "social_unavailable")
    assert SocialLoginNonce.objects.get(provider="oidc:supabase").consumed_at is None
    monkeypatch.undo()
    install_jwks(monkeypatch)
    row.is_enabled = False
    row.save()
    disabled = client.post(LINK.format(slug="supabase"), {"token": supabase_token(sub="sb-off"), "nonce": raw}, format="json")
    assert (disabled.status_code, disabled.data["code"]) == (404, "social_unavailable")
    assert not SocialIdentity.objects.exists() and not HostedIdpConsumedToken.objects.exists()


def test_the_link_refuses_a_walk_in_record_and_a_generic_oidc_slug_and_writes_no_identity():
    supabase_row()
    walk_in = _member("link-walk-in", is_walk_in=True)
    refused = _link(_signed_in(walk_in), "supabase", supabase_token(sub="sb-walk"), "oidc:supabase")
    # A record with no credential proves no fresh sign-in, so the route stops it first (aud-security P2-F13).
    assert (refused.status_code, refused.data["code"]) == (401, "authentication_failed")
    with pytest.raises(SocialResolutionError) as closed:  # and the service refuses it on its own
        resolve_social_identity(provider="oidc:supabase", claims={"sub": "sb-walk"}, surface=SocialSurface.MEMBER,
                                explicit_user=walk_in)
    assert (closed.value.code, closed.value.status_code) == ("walk_in_record", 403)
    from tests.accounts.oidc_browser_helpers import make_provider
    make_provider(slug="campus")
    generic = _signed_in(_member("link-generic")).post(
        LINK.format(slug="campus"), {"token": "t", "nonce": "n" * 32}, format="json")
    assert (generic.status_code, generic.data["code"]) == (404, "social_unavailable")
    assert not SocialIdentity.objects.exists()


def test_another_members_hosted_identity_is_409_identity_conflict_and_the_owners_link_is_untouched():
    firebase_row()
    owner, other = _member("link-owner"), _member("link-other")
    home = _link(_signed_in(owner), "firebase", firebase_token(sub="fb-shared"), "oidc:firebase")
    assert home.status_code == 200  # home control: the owner can link it
    HostedIdpConsumedToken.objects.all().delete()
    stolen = _link(_signed_in(other), "firebase", firebase_token(sub="fb-shared"), "oidc:firebase")
    assert (stolen.status_code, stolen.data["code"]) == (409, "identity_conflict")
    assert SocialIdentity.objects.get(provider="oidc:firebase", provider_sub="fb-shared").user == owner
    assert not SocialIdentity.objects.filter(user=other).exists()
