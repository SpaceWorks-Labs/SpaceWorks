"""HTTP response parity for numeric aliases, JWT refusals, and ordinary writes."""

from datetime import timedelta

import pytest
from django.http import HttpRequest
from django.middleware.csrf import get_token
from django.urls import include, path, reverse
from django.utils import timezone
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.routers import SimpleRouter
from rest_framework.test import APIClient
from rest_framework.viewsets import ViewSet

from apps.accounts.credential_revocation import revoke_all_credentials
from apps.accounts.tokens import SpaceWorksAccessToken
from apps.inventory.models import InventoryProduct
from apps.makerspaces.models import VolunteerHourEntry
from tests.accounts.account_factories import make_membership
from tests.api_r2.test_person_credentials import _bearer
from tests.census.switches_census_D13 import world
from tests.makerspaces.test_hidden_space_and_export_1129 import MISSING, _lock
from tests.return_helpers import make_member, make_product, make_space, make_user
from tests.stage4.helpers import bearer_client
from tests.tenant_migration.test_concealment_person_tokens import (
    LOCKS,
    _assert_same_refusal,
    _member_post,
    _token,
    delegated_routes,
)


pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("kind", ["pat", "oauth"])
@pytest.mark.parametrize("state,code", LOCKS)
def test_numeric_pk_route_uses_ordinary_refusal_and_rendering(kind, state, code, settings):
    origin = "https://lock-test.example"
    settings.CORS_ALLOWED_ORIGINS = [origin]
    space = world("delegated-numeric-pk", {"bulk_import"})
    actor = make_member("delegated-pk-manager", space)
    session = bearer_client(actor, recent=True)
    reader = _bearer(_token(kind, actor, space, ["staff:read"], session=session))
    writer = _bearer(_token(kind, actor, space, ["staff:write"], session=session))
    headers = {
        "HTTP_ACCEPT": "application/json; indent=4",
        "HTTP_ORIGIN": origin,
        "HTTP_X_REQUEST_ID": "numeric-pk-parity",
    }

    def patch(client, space_id):
        return client.patch(f"/api/v1/admin/makerspaces/{space_id}", {"name": "Renamed"}, format="json", **headers)

    # Makerspace settings are a session-only route. The inventory PK test below
    # exercises the positive lock response for PAT and OAuth credentials.
    for client in (reader, writer):
        ordinary = patch(client, space.pk)
        assert (ordinary.status_code, ordinary.json()["code"]) == (403, "permission_denied"), ordinary.content
    ordinary = session.patch(
        reverse("admin-makerspace", args=[space.pk]), {"name": space.name}, format="json", **headers,
    )
    assert (ordinary.status_code, ordinary.json()["name"]) == (200, space.name), ordinary.content
    _lock(space, state)
    refused = patch(session, space.pk)
    assert (refused.status_code, refused.json()["code"]) == (423, code), refused.content
    for client, status, error in (
        (reader, 404, "not_found"), (writer, 404, "not_found"), (APIClient(), 401, "not_authenticated"),
    ):
        missing = patch(client, MISSING)
        concealed = patch(client, space.pk)
        _assert_same_refusal(concealed, missing, status, error)
        assert dict(concealed.headers) == dict(missing.headers)
        assert "PATCH" in concealed["Allow"]
        assert {"accept", "origin"} <= {value.strip().lower() for value in concealed["Vary"].split(",")}
        assert concealed["Access-Control-Allow-Origin"] == origin
        assert concealed.content.startswith(b'{\n    ')
    revoke_all_credentials(actor, reason="Verify that revoked credentials cannot disclose a numeric route lock.")
    _assert_same_refusal(patch(writer, space.pk), patch(writer, MISSING), 401, "authentication_failed")
    original_name = space.name
    space.refresh_from_db()
    assert space.name == original_name


def test_expired_jwt_has_the_same_wire_response_on_an_unlocked_space():
    space = world("locked-expired-jwt", {"membership"}, {"membership.volunteer_credit"})
    token = SpaceWorksAccessToken()
    token.set_exp(from_time=timezone.now() - timedelta(hours=1), lifetime=timedelta(seconds=1))
    client = _bearer(str(token))
    ordinary = _member_post(client, space.pk)
    _lock(space, "read_only")
    locked = _member_post(client, space.pk)
    _assert_same_refusal(locked, ordinary, 401, "token_not_valid")
    assert locked.json() == {
        "detail": "Given token not valid for any token type",
        "code": "token_not_valid",
        "messages": [
            {"token_class": name, "token_type": kind, "message": "Token is expired"}
            for name, kind in (("SpaceWorksAccessToken", "access"), ("ClaimAccessToken", "claim_access"))
        ],
    }
    assert locked["WWW-Authenticate"] == ordinary["WWW-Authenticate"] == 'Bearer realm="api"'


@pytest.mark.parametrize("source_frozen", [False, True], ids=["suspended", "suspended-and-frozen"])
def test_suspended_write_shows_lifecycle_response_to_tenant_admin(source_frozen):
    space = world("paused-write", {"public_inventory", "membership"}, {"membership.volunteer_credit"})
    staff = bearer_client(make_member("paused-write-manager", space), recent=True)
    member = make_user("paused-write-member")
    make_membership(member, space)
    member_client = bearer_client(member)
    outsider = bearer_client(make_member("paused-write-outsider", make_space("paused-write-other")))
    _lock(space, "suspended")
    if source_frozen:
        _lock(space, "frozen")

    def inventory_post(client, target):
        return client.post(reverse("admin-inventory", args=[target]), {
            "name": "Paused tool", "total_quantity": 1, "available_quantity": 1,
        }, format="json")

    refusal = inventory_post(staff, space.pk)
    assert (refusal.status_code, refusal.json()["code"]) == (423, "space_suspended"), refusal.content
    assert refusal.json() == {
        "detail": "This space is paused by the platform operator.", "code": "space_suspended",
    }
    _assert_same_refusal(_member_post(member_client, space.pk), _member_post(member_client, MISSING), 404, "not_found")
    _assert_same_refusal(inventory_post(outsider, space.pk), inventory_post(outsider, MISSING), 404, "not_found")
    assert not InventoryProduct.objects.filter(makerspace=space).exists()
    assert not VolunteerHourEntry.objects.filter(makerspace=space).exists()


@pytest.mark.parametrize("kind", ["pat", "oauth"])
@pytest.mark.parametrize("state,code", LOCKS)
def test_inventory_patch_lock_requires_route_admission_and_row_standing(kind, state, code):
    space = world("locked-inventory-patch", {"public_inventory"})
    item = make_product(space)
    manager = make_member("locked-inventory-manager", space)
    limited = make_member("locked-inventory-event-manager", space, membership_role="event_manager")
    outsider = make_member("locked-inventory-outsider", make_space("locked-inventory-other"))
    manager_jwt = bearer_client(manager, recent=True)
    outsider_jwt = bearer_client(outsider)
    limited_jwt = bearer_client(limited)
    writer = _bearer(_token(kind, manager, space, ["staff:write"], session=manager_jwt))
    reader = _bearer(_token(kind, manager, space, ["staff:read"], session=manager_jwt))

    def patch(client, item_id):
        return client.patch(
            reverse("admin-inventory-detail", args=[item_id]), {"name": "Renamed"},
            format="json", HTTP_X_REQUEST_ID="inventory-patch-parity",
        )

    for client in (reader, limited_jwt):
        ordinary = patch(client, item.pk)
        assert (ordinary.status_code, ordinary.json()["code"]) == (403, "permission_denied"), ordinary.content
    _lock(space, state)

    for client in (manager_jwt, writer):
        response = patch(client, item.pk)
        assert (response.status_code, response.json()["code"]) == (423, code), response.content
        if state == "read_only":
            assert response.json() == {
                "detail": "This space is read-only: you can view and export, but nothing new can be created.",
                "code": "space_read_only",
            }

    for client in (outsider_jwt, limited_jwt, reader):
        missing = patch(client, MISSING)
        concealed = patch(client, item.pk)
        _assert_same_refusal(concealed, missing, 404, "not_found")
        assert dict(concealed.headers) == dict(missing.headers)

    original_name = item.name
    item.refresh_from_db()
    assert item.name == original_name


class SessionWriteViewSet(ViewSet):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method == "POST":
            assert self.action == "create" and self.detail is False
        if request.method == "PATCH":
            assert self.action == "partial_update" and self.detail is True

    def list(self, request, makerspace_id):
        pytest.fail("The admission probe ran the list handler.")

    def create(self, request, makerspace_id):
        pytest.fail("The admission probe ran the create handler.")

    def partial_update(self, request, makerspace_id, pk):
        pytest.fail("The admission probe ran the update handler.")


router = SimpleRouter()
router.register(r"spaces/(?P<makerspace_id>[0-9]+)/items", SessionWriteViewSet, basename="gate-items")
urlpatterns = [path("api/v1/lock-probe/", include(router.urls))]


def test_routed_lock_preserves_actions_session_csrf_and_forced_authentication(settings):
    settings.ROOT_URLCONF = __name__
    space = make_space("routed-session-lock")
    actor = make_member("routed-session-manager", space)
    _lock(space, "read_only")
    list_url = reverse("gate-items-list", args=[space.pk])
    detail_url = reverse("gate-items-detail", args=[space.pk, 7])

    session = APIClient(enforce_csrf_checks=True)
    session.force_login(actor, backend="apps.accounts.auth_backends.SpaceWorksModelBackend")
    denied = session.post(list_url, {}, format="json")
    assert (denied.status_code, denied.json()["code"]) == (403, "permission_denied"), denied.content

    request = HttpRequest()
    csrf = get_token(request)
    session.cookies[settings.CSRF_COOKIE_NAME] = request.META["CSRF_COOKIE"]
    response = session.post(list_url, {}, format="json", HTTP_X_CSRFTOKEN=csrf)
    assert (response.status_code, response.json()["code"]) == (423, "space_read_only"), response.content
    assert set(response["Allow"].split(", ")) == {"GET", "POST", "HEAD", "OPTIONS"}
    response = session.patch(detail_url, {}, format="json", HTTP_X_CSRFTOKEN=csrf)
    assert (response.status_code, response.json()["code"]) == (423, "space_read_only"), response.content
    assert set(response["Allow"].split(", ")) == {"PATCH", "OPTIONS"}

    forced = APIClient(enforce_csrf_checks=True)
    forced.force_authenticate(actor)
    response = forced.post(list_url, {}, format="json")
    assert (response.status_code, response.json()["code"]) == (423, "space_read_only"), response.content
    denied = forced.delete(list_url)
    assert (denied.status_code, denied.json()["code"]) == (405, "method_not_allowed"), denied.content
