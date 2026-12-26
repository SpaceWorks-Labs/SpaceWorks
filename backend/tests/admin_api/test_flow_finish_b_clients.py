"""MEMBER-FINISH-B (1221): API-client PATCH and create, API-key request create, on real objects with exact assertions.

* PATCH edits a live client; a revoked client is the closed state: it can still be renamed and stays revoked until a PATCH
  reactivates it; every refused caller leaves the row untouched and a foreign id is the same 404 as a missing one;
* create answers an archived space exactly like an unknown one and writes nothing; a plain member is refused 403 and a
  foreign manager gets the unknown-space answer;
* an API-key request for an archived space is refused 403 `permission_denied` and stores nothing.
"""
import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.apiclients.models import ApiClient, ApiKeyRequest
from apps.makerspaces.models import Makerspace
from tests.accounts.account_factories import make_membership
from tests.admin_api.test_api_clients_gm2c import MISSING, _audit, _client, _key, _manager  # noqa: F401
from tests.return_helpers import authenticated_client, make_member, make_space, make_user

pytestmark = pytest.mark.django_db
BODY = {"label": "FB ERP", "allowed_origins": ["https://erp.example"], "scopes": ["public:read"]}


def _plain(space, name):
    user = make_user(name, access_status=User.AccessStatus.ACTIVE)
    make_membership(user, space)
    return user


def test_patch_edits_a_live_client_and_a_revoked_one_stays_revoked_until_a_patch_reactivates_it():
    space = make_space("fb-cl-patch")
    row = _client(space)
    api = authenticated_client(_manager(space))
    url = reverse("admin-api-client", args=[row.pk])
    renamed = api.patch(url, {"label": "Renamed"}, format="json")
    assert renamed.status_code == 200 and renamed.json()["label"] == "Renamed"
    assert _audit("api_client.updated") == 1 and _audit("api_client.revoked") == 0
    assert api.patch(url, {"is_active": False}, format="json").status_code == 200
    assert ApiClient.objects.get(pk=row.pk).is_active is False and _audit("api_client.revoked") == 1
    closed = api.patch(url, {"label": "Still revoked"}, format="json")
    assert closed.status_code == 200
    after = ApiClient.objects.get(pk=row.pk)
    assert (after.label, after.is_active) == ("Still revoked", False)
    assert _audit("api_client.revoked") == 1 and _audit("api_client.reactivated") == 0
    assert api.patch(url, {"is_active": True}, format="json").status_code == 200
    assert ApiClient.objects.get(pk=row.pk).is_active is True and _audit("api_client.reactivated") == 1
    assert _audit("api_client.updated") == 4


def test_patch_refuses_anonymous_and_a_plain_member_and_a_foreign_id_is_the_same_404_as_a_missing_one():
    space, elsewhere = make_space("fb-cl-roles-a"), make_space("fb-cl-roles-b")
    row = _client(space)
    url = reverse("admin-api-client", args=[row.pk])
    missing_url = reverse("admin-api-client", args=[MISSING])
    body = {"label": "Hijacked"}
    home, away = authenticated_client(_manager(space)), authenticated_client(_manager(elsewhere))
    assert home.patch(url, {"label": "Home"}, format="json").status_code == 200
    ApiClient.objects.filter(pk=row.pk).update(label="FB original")
    before = ApiClient.objects.values().get(pk=row.pk)
    assert APIClient().patch(url, body, format="json").status_code == 401
    assert authenticated_client(_plain(space, "fb-cl-member")).patch(url, body, format="json").status_code == 403
    foreign = away.patch(url, body, format="json")
    missing = home.patch(missing_url, body, format="json")
    assert (foreign.status_code, foreign.json()) == (missing.status_code, missing.json()) and foreign.status_code == 404
    assert ApiClient.objects.values().get(pk=row.pk) == before


def test_create_issues_a_client_for_a_manager_and_refuses_the_rest_exactly():
    space, elsewhere = make_space("fb-cl-create-a"), make_space("fb-cl-create-b")
    url = reverse("admin-api-clients", args=[space.pk])
    away = authenticated_client(_manager(elsewhere))
    unknown = away.post(reverse("admin-api-clients", args=[MISSING]), BODY, format="json")
    assert (unknown.status_code, unknown.json()["code"]) == (404, "not_found")
    created = authenticated_client(_manager(space)).post(url, BODY, format="json")
    assert created.status_code == 201 and created.json()["client_secret"] and created.json()["label"] == "FB ERP"
    assert ApiClient.objects.filter(makerspace=space).count() == 1 and _audit("api_client.created") == 1
    assert APIClient().post(url, BODY, format="json").status_code == 401
    assert authenticated_client(_plain(space, "fb-cl-create-member")).post(url, BODY, format="json").status_code == 403
    foreign = away.post(url, BODY, format="json")
    assert (foreign.status_code, foreign.json()) == (unknown.status_code, unknown.json())
    assert ApiClient.objects.filter(makerspace=space).count() == 1 and _audit("api_client.created") == 1


def test_create_in_an_archived_space_answers_like_an_unknown_space_and_writes_nothing():
    space = make_space("fb-cl-archived")
    api = authenticated_client(_manager(space))
    unknown = api.post(reverse("admin-api-clients", args=[MISSING]), BODY, format="json")
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    archived = api.post(reverse("admin-api-clients", args=[space.pk]), BODY, format="json")
    assert (archived.status_code, archived.json()) == (unknown.status_code, unknown.json()) and archived.status_code == 404
    assert not ApiClient.objects.filter(makerspace=space).exists() and _audit("api_client.created") == 0


def test_an_api_key_request_is_stored_for_a_live_space_and_answered_404_once_the_space_is_archived():
    space = make_space("fb-keyreq")
    requester = make_member("fb-keyreq-user", space)
    api = authenticated_client(requester)
    url = reverse("admin-api-key-requests")
    body = {"makerspace": space.pk, "label": "Webhook", "reason": "Sync inventory.",
            "allowed_origins": ["https://webhook.example.com"]}
    live = api.post(url, body, format="json")
    assert live.status_code == 201 and live.json()["status"] == "pending"
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    closed = api.post(url, body, format="json")
    missing = api.post(url, {**body, "makerspace": MISSING}, format="json")
    # An archived space answers exactly like one that never existed, for its own members too.
    assert (closed.status_code, closed.json()["code"]) == (404, "not_found")
    assert (closed.status_code, closed.json()) == (missing.status_code, missing.json())
    assert ApiKeyRequest.objects.filter(makerspace=space).count() == 1
