"""Claim JWTs stay on the reviewed authentication path (decision 1361)."""

import pytest
from django.urls import resolve, reverse
from django.utils import translation
from rest_framework.request import Request
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.accounts import session_authority
from apps.accounts.authentication import SpaceWorksJWTAuthentication
from apps.accounts.claim_tokens import ClaimAccessToken
from apps.accounts.models_activity import WebSessionActivityDay
from apps.accounts.models_claim import MemberClaimCode
from apps.accounts.tokens import SpaceWorksAccessToken, SpaceWorksRefreshToken
from apps.makerspaces.public_profile_views import OptionalCardAuthentication
from apps.presence.models import PresenceSession
from tests.accounts.claim_helpers_p7 import redeemed_claim
from tests.presence.fence_helpers import INSIDE
from tests.return_helpers import make_user
from tests.tenant_migration.source_gate_helpers import close_gate, make_actor


pytestmark = pytest.mark.django_db


def _me_request(authorization):
    url = reverse("auth-me")
    raw_request = APIRequestFactory().get(url, HTTP_AUTHORIZATION=authorization)
    raw_request.resolver_match = resolve(url)
    return Request(raw_request)


def _claim_session_state(harness):
    user = harness.member
    querysets = {
        "claims": MemberClaimCode.objects.filter(membership=harness.membership),
        "outstanding_tokens": OutstandingToken.objects.filter(user=user),
        "blacklisted_tokens": BlacklistedToken.objects.filter(token__user=user),
        "web_activity": WebSessionActivityDay.objects.filter(user=user),
        "presence_sessions": PresenceSession.objects.filter(account=user),
    }
    return {
        name: (rows.count(), list(rows.order_by("pk").values()))
        for name, rows in querysets.items()
    }


def _unexpected_claim_authentication(*args, **kwargs):
    pytest.fail("The response-only probe called the claim authentication hook.")


@pytest.mark.parametrize("auth_class", [SpaceWorksJWTAuthentication, OptionalCardAuthentication])
def test_validate_refuses_claim_without_running_claim_authentication(auth_class, monkeypatch):
    harness = redeemed_claim("validate-refusal")
    request = _me_request(harness.claim_client._credentials["HTTP_AUTHORIZATION"])
    before = _claim_session_state(harness)
    monkeypatch.setattr(SpaceWorksJWTAuthentication, "_authenticate_claim", _unexpected_claim_authentication)

    assert auth_class().validate(request) is None

    assert getattr(request, "claim_session", None) is None
    assert getattr(request, "session_authority", None) is None
    assert _claim_session_state(harness) == before


def test_validate_still_admits_an_ordinary_web_session():
    member = make_user("validate-ordinary-member")
    access = SpaceWorksRefreshToken.for_user(member).access_token
    request = _me_request(f"Bearer {access}")

    with translation.override(translation.get_language()):
        authenticated = SpaceWorksJWTAuthentication().validate(request)

    assert isinstance(authenticated, tuple)
    user, token = authenticated
    assert user == member
    assert isinstance(token, SpaceWorksAccessToken)
    assert token.payload == access.payload
    assert request.session_authority == "member"
    assert WebSessionActivityDay.objects.filter(user=member).count() == 0


@pytest.mark.django_db(transaction=True)
def test_frozen_tenant_claim_write_receives_the_anonymous_refusal(monkeypatch, settings):
    settings.API_CLIENT_AUTH_REQUIRED = False
    harness = redeemed_claim("validate-frozen")
    url = reverse("presence-start", kwargs={"makerspace_slug": harness.space.slug})
    payload = {"duration_minutes": 60, **INSIDE}
    ordinary = APIClient().post(url, payload, format="json")
    close_gate(harness.space, make_actor("validate-frozen"))
    before = _claim_session_state(harness)
    monkeypatch.setattr(SpaceWorksJWTAuthentication, "_authenticate_claim", _unexpected_claim_authentication)

    response = harness.claim_client.post(url, payload, format="json")

    for refused in (ordinary, response):
        assert (refused.status_code, refused.json()["code"]) == (401, "not_authenticated"), refused.content
    assert response.content == ordinary.content
    assert response["WWW-Authenticate"] == ordinary["WWW-Authenticate"] == 'Bearer realm="api"'
    assert _claim_session_state(harness) == before


def test_authenticate_still_attaches_claim_session_and_tenant():
    harness = redeemed_claim("validate-authenticate")
    request = _me_request(harness.claim_client._credentials["HTTP_AUTHORIZATION"])
    limit = session_authority.reset()
    try:
        with translation.override(translation.get_language()):
            user, token = SpaceWorksJWTAuthentication().authenticate(request)
        assert session_authority.staff_authority_limit(user) == frozenset()
    finally:
        session_authority.restore(limit)

    assert user == harness.member
    assert isinstance(token, ClaimAccessToken)
    assert token["claim_session_id"] == str(harness.claim.session_id)
    assert request.claim_session == harness.claim
    assert request.selected_makerspace_id == harness.space.pk
    assert request.session_authority == "member"
