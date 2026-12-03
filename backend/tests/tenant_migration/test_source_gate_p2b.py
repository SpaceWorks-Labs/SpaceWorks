import pytest
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import reverse

from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.tenant_migration import middleware as gate_middleware
from apps.tenant_migration.middleware import SourceMigrationGateMiddleware
from tests.accounts.account_factories import make_staff as staff_account
from tests.return_helpers import authenticated_client
from tests.stage4.helpers import bearer_client
from tests.tenant_migration.source_gate_helpers import (
    close_gate,
    make_actor,
    make_space,
)


pytestmark = pytest.mark.django_db(transaction=True)


def test_conflicting_hint_uses_authoritative_object_tenant_gate(monkeypatch):
    actor = make_actor("p2b-conflict")
    hinted_space = make_space("p2b-hinted")
    object_space = make_space("p2b-object")
    target = MakerspaceMembership.staff_tracks.get(
        makerspace=object_space,
        user=staff_account(object_space, username="p2b-object-staff", role_slug="inventory_manager"),
    )
    local = staff_account(object_space, username="p2b-object-manager")
    outsider = staff_account(hinted_space, username="p2b-hint-manager")
    close_gate(object_space, actor)
    checked = []
    boundary = gate_middleware.boundary_tenant_write

    def record_boundary(makerspace_id):
        checked.append(makerspace_id)
        return boundary(makerspace_id)

    monkeypatch.setattr(gate_middleware, "boundary_tenant_write", record_boundary)

    def patch(client, membership_id):
        url = reverse("admin-membership-role-m2", args=[membership_id])
        return client.patch(f"{url}?makerspace_id={hinted_space.pk}", {}, format="json")

    # Forced auth isolates authoritative gate selection from the bearer surface's
    # independent rejection of conflicting scope hints. DRF still checks recent reauth.
    response = patch(authenticated_client(local), target.pk)
    assert (response.status_code, response.json()["code"]) == (423, "tenant_migration_quiesced")
    outsider_client = authenticated_client(outsider)
    concealed = patch(outsider_client, target.pk)
    missing = patch(outsider_client, 2_147_483_647)
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
    assert (concealed.status_code, concealed.content) == (missing.status_code, missing.content)
    assert checked == [object_space.pk, object_space.pk]


def test_unscoped_login_is_not_refused_while_a_tenant_is_quiesced():
    actor = make_actor("p2b-login")
    frozen = make_space("p2b-login-frozen")
    close_gate(frozen, actor)
    middleware = SourceMigrationGateMiddleware(
        lambda _request: HttpResponse(status=204)
    )

    response = middleware(RequestFactory().post(reverse("auth-login")))

    assert response.status_code == 204


def test_unresolvable_object_route_keeps_view_outcome_instead_of_423(monkeypatch):
    actor = make_actor("p2b-unresolved")
    frozen = make_space("p2b-unresolved-frozen")
    frozen.frontend_domain = "p2b-unresolved.example.test"
    frozen.frontend_domain_status = Makerspace.DomainStatus.VERIFIED
    frozen.save(update_fields=["frontend_domain", "frontend_domain_status"])
    local = staff_account(frozen, username="p2b-unresolved-manager")
    client = bearer_client(local)
    url = reverse("admin-membership-capabilities", args=[2_147_483_647])

    def patch():
        return client.patch(
            f"{url}?makerspace_id=bogus",
            {"can_refer": True}, format="json",
            HTTP_ORIGIN="https://p2b-unresolved.example.test",
        )

    def unexpected_lock(makerspace_id):
        pytest.fail(f"An unresolved object selected tenant lock {makerspace_id}.")

    ordinary = patch()
    close_gate(frozen, actor)
    monkeypatch.setattr(gate_middleware, "boundary_tenant_write", unexpected_lock)
    response = patch()

    for result in (ordinary, response):
        assert (result.status_code, result.json()["code"]) == (404, "not_found")
        assert result.content == b'{"detail":"Not found.","code":"not_found"}'
