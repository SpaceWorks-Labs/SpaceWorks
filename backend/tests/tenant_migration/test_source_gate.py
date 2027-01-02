import uuid
from datetime import timedelta

import pytest
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.admin_api.views_makerspaces import MakerspaceDetailView
from apps.makerspaces.models import Makerspace, MembershipRequest
from apps.tenant_migration.gate_errors import (
    SourceMigrationGateClosed,
    SourceMigrationOwnershipError,
)
from apps.tenant_migration.gate_runtime import source_archive_write
from apps.tenant_migration.middleware import SourceMigrationGateMiddleware
from apps.tenant_migration.models import SourceMigrationGate
from apps.tenant_migration.source_gate import (
    GateLease,
    claim,
    heartbeat,
    quiesced_snapshot,
)
from tests.accounts.account_factories import make_membership
from tests.accounts.mfa_helpers import complete_enrollment
from tests.makerspaces.test_membership_j2 import user
from tests.return_helpers import make_member
from tests.stage4.helpers import bearer_client
from tests.tenant_migration.source_gate_helpers import (
    close_gate as _closed,
    make_actor as _actor,
    make_space as _space,
)


pytestmark = pytest.mark.django_db(transaction=True)

def test_scoped_refusal_never_becomes_a_deployment_wide_423(settings):
    settings.API_CLIENT_AUTH_REQUIRED = False
    origin = "https://frozen.example.test"
    settings.CORS_ALLOWED_ORIGINS = [origin]
    actor = _actor()
    frozen = _space("frozen")
    frozen.frontend_domain = "frozen.example.test"
    frozen.frontend_domain_status = Makerspace.DomainStatus.VERIFIED
    frozen.save(update_fields=["frontend_domain", "frontend_domain_status"])
    unrelated = _space("unrelated")
    unrelated.enabled_modules = sorted(set(unrelated.enabled_modules) | {"member_accounts", "membership"})
    unrelated.save(update_fields=["enabled_modules"])
    local = user("gate-standing-member")
    outsider = user("gate-outsider")
    make_membership(local, frozen)
    make_membership(outsider, unrelated)
    manager = make_member("gate-standing-manager", frozen)
    inventory_manager = make_member("gate-inventory-manager", frozen, membership_role="inventory_manager")
    _closed(frozen, actor)

    def request_membership(client, slug):
        return client.post(reverse("public-membership-request", args=[slug]), {}, format="json")

    local_client = bearer_client(local)
    outsider_client = bearer_client(outsider)
    for client in (local_client, bearer_client(inventory_manager)):
        frozen_response = request_membership(client, frozen.slug)
        local_missing = request_membership(client, "unknown-source-gate-space")
        assert (local_missing.status_code, local_missing.json()["code"]) == (404, "not_found")
        assert (frozen_response.status_code, frozen_response.json()["code"]) == (404, "not_found")
        assert frozen_response.content == local_missing.content
    manager_client = bearer_client(manager, recent=True)
    notice = request_membership(manager_client, frozen.slug)
    assert (notice.status_code, notice.json()["code"]) == (423, "tenant_migration_quiesced")
    missing = request_membership(outsider_client, "unknown-source-gate-space")
    concealed = request_membership(outsider_client, frozen.slug)
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
    assert (concealed.status_code, concealed.content) == (missing.status_code, missing.content)
    assert not MembershipRequest.objects.filter(makerspace=frozen).exists()

    unrelated_response = request_membership(local_client, unrelated.slug)
    assert (unrelated_response.status_code, unrelated_response.json()["outcome"]) == (201, "requested")
    assert MembershipRequest.objects.filter(makerspace=unrelated, user=local).count() == 1

    session = APIClient(HTTP_ORIGIN=origin)
    login = session.post(reverse("auth-login"), {"username": local.username, "password": "password"}, format="json")
    assert (login.status_code, login.json()["surface"]) == (200, "member"), login.content
    refresh = session.post(reverse("auth-refresh"), {}, format="json", HTTP_X_REFRESH_CSRF="1")
    assert refresh.status_code == 200 and refresh.json()["access"], refresh.content


def test_late_service_guard_refusal_is_rendered_as_typed_423(monkeypatch):
    space = _space("late-service-refusal")
    client = bearer_client(make_member("late-service-manager", space))

    def refuse_update(_view, _serializer):
        raise SourceMigrationGateClosed("Tenant writes are frozen.")

    monkeypatch.setattr(MakerspaceDetailView, "perform_update", refuse_update)
    response = client.patch(
        reverse("admin-makerspace", args=[space.pk]), {"name": "Renamed"}, format="json",
    )

    assert response.status_code == 423
    assert response.json() == {
        "detail": "Tenant writes are frozen.",
        "code": "tenant_migration_quiesced",
    }
    space.refresh_from_db()
    assert space.name == "late-service-refusal"


def test_login_and_refresh_remain_available_while_one_tenant_is_closed(settings):
    settings.CORS_ALLOWED_ORIGINS = ["http://localhost:5000"]
    actor = _actor("global-auth")
    space = _space("global-auth")
    _closed(space, actor)
    client = APIClient()
    client.defaults["HTTP_ORIGIN"] = "http://localhost:5000"

    login = client.post(
        "/api/v1/auth/login",
        {"username": actor.username, "password": "gate-test-password", "context": "platform"},
        format="json",
    )
    assert login.status_code == 200
    if login.data.get("mfa_required"):
        login = complete_enrollment(client, login)
    refresh = client.post(
        "/api/v1/auth/refresh", {"context": "platform"}, format="json",
        HTTP_X_REFRESH_CSRF="1",
        HTTP_ORIGIN="http://localhost:5000",
    )

    assert login.status_code == 200
    assert refresh.status_code == 200


def test_unknown_public_tenant_does_not_replace_the_view_outcome():
    middleware = SourceMigrationGateMiddleware(
        lambda _request: HttpResponse(status=403)
    )

    response = middleware(
        RequestFactory().post(
            "/api/v1/public/unknown-source-gate-space/membership-requests"
        )
    )

    assert response.status_code == 403


def test_stale_or_expired_owner_has_no_authority(settings):
    settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = 0
    space = _space("fencing")
    actor = _actor("fencing")
    lease = claim(space, actor)

    stale_token = GateLease(
        space.pk, lease.owner_id, lease.fencing_token - 1,
        lease.state, lease.lease_expires_at,
    )
    with pytest.raises(SourceMigrationOwnershipError):
        heartbeat(stale_token)
    with pytest.raises(SourceMigrationGateClosed):
        with source_archive_write(
            space.pk, stale_token.owner_id, stale_token.fencing_token
        ):
            pass
    with pytest.raises(SourceMigrationOwnershipError, match="fencing token"):
        with quiesced_snapshot(
            space,
            actor,
            owner_id=stale_token.owner_id,
            fencing_token=stale_token.fencing_token,
            sleep=lambda _seconds: None,
        ):
            pass

    stale_owner = GateLease(
        space.pk, uuid.uuid4(), lease.fencing_token,
        lease.state, lease.lease_expires_at,
    )
    with pytest.raises(SourceMigrationOwnershipError):
        heartbeat(stale_owner)

    SourceMigrationGate.objects.filter(makerspace=space).update(
        lease_expires_at=timezone.now() - timedelta(seconds=1)
    )
    with pytest.raises(SourceMigrationOwnershipError):
        heartbeat(lease)
    with pytest.raises(SourceMigrationOwnershipError):
        with quiesced_snapshot(
            space,
            actor,
            owner_id=lease.owner_id,
            fencing_token=lease.fencing_token,
            sleep=lambda _seconds: None,
        ):
            pass
    with pytest.raises(SourceMigrationGateClosed):
        with source_archive_write(space.pk, lease.owner_id, lease.fencing_token):
            pass


def test_same_owner_claim_resumes_without_bumping_fence(settings):
    settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = 0
    space = _space("resume")
    actor = _actor("resume")
    owner = uuid.uuid4()
    first = claim(space, actor, owner_id=owner)
    second = claim(
        space, actor, owner_id=owner, fencing_token=first.fencing_token
    )

    assert second.owner_id == first.owner_id
    assert second.fencing_token == first.fencing_token
    assert SourceMigrationGate.objects.get(makerspace=space).fencing_token == 1
