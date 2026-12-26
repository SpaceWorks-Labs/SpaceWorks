"""Actual import, stocktake and evidence writers under read-only and source freeze."""
from unittest.mock import Mock

import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from apps.tenant_migration.source_gate import quiesced_snapshot, reopen_after_verified_abort
from apps.space_controls.services_access import lift_read_only, set_read_only
from tests.census.read_sites_census_D13 import observed, reader_cycle
from tests.census.switches_census_D13 import upstream_switch, world
from tests.operations.route_support_cx11b_g4 import snapshot
from tests.return_helpers import make_member, make_product
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_bulk_import, pytest.mark.area_stocktake,
              pytest.mark.area_evidence_uploads]


def route(space, kind):
    if kind == "bulk_import":
        return (f"/api/v1/admin/makerspace/{space.pk}/inventory/import/apply",
                {"rows": [{"name": "D13 write-route stock", "total_quantity": "1", "available_quantity": "1"}]}, 200)
    if kind == "stocktake":
        return f"/api/v1/admin/makerspace/{space.pk}/stocktakes", {"notes": "D13 retained count", "blind": True}, 201
    return (f"/api/v1/admin/makerspaces/{space.pk}/uploads/evidence-url",
            {"evidence_type": "issue", "content_type": "image/png", "size_bytes": 1}, 201)


@pytest.mark.parametrize("kind", ["bulk_import", "stocktake", "evidence_uploads"])
@pytest.mark.parametrize("state,code", [("read_only", "space_read_only"), ("frozen", "tenant_migration_quiesced")])
def test_actual_writer_refuses_before_rows_and_restores_after_the_gate_opens(kind, state, code, monkeypatch, settings):
    from apps.evidence import services_upload
    # Gate services must COMMIT before HTTP middleware uses its separate lock connection.
    assert connection.get_autocommit() is True and connection.in_atomic_block is False
    settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = 0
    space = world("d13-write-route", {"bulk_import", "stocktake"}, features={"stocktake.discipline"})
    actor = make_member("d13-route-manager", space)
    client = bearer_client(actor, recent=True)
    provider = Mock(return_value={"url": "https://uploads.example.test", "fields": {}})
    monkeypatch.setattr(services_upload, "presigned_upload", provider)
    path, body, success = route(space, kind)
    response = client.post(path, body, format="json")
    assert response.status_code == success, response.content
    _assert_subject(space, kind, response, count=1)
    provider.reset_mock()
    root = User.objects.get(username="d13-settings-root")
    if state == "read_only":
        set_read_only(root, space.pk, "D13 verifies the real read-only writer boundary.")
    else:
        from apps.audit.models import AuditLog
        with quiesced_snapshot(space, root) as lease:
            assert lease.state == SourceMigrationGate.State.QUIESCED
        # Exit the snapshot transaction before making ANY request, including a refusal.
        gate = SourceMigrationGate.objects.get(makerspace=space)
        assert (gate.state, gate.owner_id) == (SourceMigrationGate.State.QUIESCED, lease.owner_id)
        closed = list(AuditLog.objects.filter(makerspace=space, action__in=(
            "tenant_migration.source_gate_closed", "tenant_migration.source_quiesced")).order_by("pk"))
        assert [row.action for row in closed] == [
            "tenant_migration.source_gate_closed", "tenant_migration.source_quiesced"]
        assert [row.actor_id for row in closed] == [root.pk, root.pk]
        lease_meta = {"owner_id": str(lease.owner_id), "fencing_token": lease.fencing_token,
                      "purpose": SourceMigrationGate.Purpose.MIGRATION}
        assert closed[0].meta == {**lease_meta, "presign_drain_seconds": 0}
        assert closed[1].meta == lease_meta
    before = snapshot()
    refused = client.post(path, body, format="json")
    assert (refused.status_code, refused.json()["code"]) == (423, code)
    assert snapshot() == before
    provider.assert_not_called()
    if state == "read_only":
        lift_read_only(root, space.pk)
    else:
        from apps.audit.models import AuditLog
        audits = AuditLog.objects.filter(makerspace=space, action="tenant_migration.source_gate_reopened")
        before_reopen = set(audits.values_list("pk", flat=True))
        assert reopen_after_verified_abort(space, root) is True
        gate.refresh_from_db()
        assert (gate.state, gate.owner_id, gate.heartbeat_at, gate.lease_expires_at,
                gate.presign_drain_until, gate.fencing_token) == (
            SourceMigrationGate.State.OPEN, None, None, None, None, lease.fencing_token + 1)
        reopened = audits.exclude(pk__in=before_reopen).get()
        assert reopened.actor_id == root.pk
        assert reopened.meta == {"owner_id": str(lease.owner_id), "fencing_token": lease.fencing_token}
        assert reopen_after_verified_abort(space, root) is False
        assert audits.exclude(pk__in=before_reopen).count() == 1
    assert connection.get_autocommit() is True and connection.in_atomic_block is False
    from tests.census.gate_guard_census_D13 import assert_no_gate_locks
    assert_no_gate_locks()
    response = client.post(path, body, format="json")
    assert response.status_code == success, response.content
    _assert_subject(space, kind, response, count=2)


def _assert_subject(space, kind, response, *, count):
    if kind == "bulk_import":
        from apps.inventory.models import InventoryProduct
        assert response.data["applied"] is True and response.data["partial"] is False
        assert InventoryProduct.objects.filter(makerspace=space, name="D13 write-route stock",
            total_quantity=1, available_quantity=1).count() == 1
    elif kind == "stocktake":
        from apps.operations.models import StocktakeSession
        assert StocktakeSession.objects.filter(pk=response.data["id"], makerspace=space, blind=True).exists()
        assert StocktakeSession.objects.filter(makerspace=space).count() == count
    else:
        from apps.evidence.models import EvidencePhoto
        assert EvidencePhoto.objects.filter(makerspace=space, evidence_type="issue").count() == count


FROZEN_RESPONSE = (423, "tenant_migration_quiesced", {
    "detail": "This makerspace is temporarily frozen for tenant migration.",
    "code": "tenant_migration_quiesced", "purpose": "migration",
})
MISSING_RESPONSE = (404, "not_found", {"detail": "Not found.", "code": "not_found"})
AUTHORITY_READER = ("apps/tenant_migration/locked_request.py", "_check_target_authority")


def _post_while_frozen(space, client, path, body):
    root = User.objects.get(username="d13-settings-root")
    with quiesced_snapshot(space, root) as lease:
        assert lease.state == SourceMigrationGate.State.QUIESCED
    assert connection.get_autocommit() and not connection.in_atomic_block
    try:
        response = client.post(path, body, format="json")
        data = response.json()
        return response.status_code, data["code"], data
    finally:
        assert reopen_after_verified_abort(space, root) is True


def _locked_module_route(space, key):
    if key in {"stocktake", "evidence_uploads"}:
        return route(space, key)[:2]
    if key == "public_inventory":
        return reverse("admin-inventory", args=[space.pk]), {"name": "D13 locked inventory item", "total_quantity": 1}
    if key == "staff_admin":
        target = {"create_product": {"name": "D13 locked QR product", "total_quantity": 1}}
    elif key == "asset_units":
        from apps.inventory.models import InventoryAsset

        product = make_product(space, tracking_mode="individual", total_quantity=1, available_quantity=1)
        asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="d13-locked-asset")
        target = {"asset_id": asset.pk}
    else:
        assert key == "qr_management"
        target = {"product_id": make_product(space).pk}
    return reverse("qr-external-assign"), {"makerspace_id": space.pk, "value": "d13-locked-qr", **target}


@pytest.mark.area_tenant_migration
@pytest.mark.parametrize("key", ("asset_units", "evidence_uploads", "public_inventory",
                                 "qr_management", "staff_admin", "stocktake"))
def test_locked_writer_module_changes_lock_notice_to_missing_target(key, settings):
    from apps.boxes.models import QrCode
    from apps.evidence.models import EvidencePhoto
    from apps.inventory.models import InventoryAsset, InventoryProduct
    from apps.operations.models import StocktakeSession
    from tests.census.creator_observations_census_D01 import snapshot as retained_snapshot
    from tests.census.links_census_D13 import gate_sites

    assert connection.get_autocommit()
    settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = 0
    space = world("d13-locked-module", {key})
    client = bearer_client(make_member("d13-locked-manager", space))
    path, payload = _locked_module_route(space, key)
    retained = [model.objects.filter(makerspace=space) for model in
                (QrCode, EvidencePhoto, InventoryAsset, InventoryProduct, StocktakeSession)]

    def call():
        return _post_while_frozen(space, client, path, payload)

    if upstream_switch(key)[0] != "none":
        reader_cycle(space, key, call, expected_on=FROZEN_RESPONSE, expected_off=MISSING_RESPONSE,
                     readers={AUTHORITY_READER}, retained=retained)
        return

    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.module_install import ModuleInstallError, uninstall_module

    # Core uninstall is refused. Seed the persisted selection a legacy row can
    # carry so the real locked HTTP reader also handles the missing core bit.
    with pytest.raises(ModuleInstallError) as refusal:
        uninstall_module(space, key)
    assert str(refusal.value) == f"{key} is a core module and cannot be uninstalled."
    installed = set(space.enabled_modules)
    before = retained_snapshot(retained)
    (line,) = [line for path, function, line in gate_sites()[("tenant_migration", key)]
               if (path, function) == AUTHORITY_READER]
    for modules, expected in ((installed, FROZEN_RESPONSE), (installed - {key}, MISSING_RESPONSE),
                              (installed, FROZEN_RESPONSE)):
        assert Makerspace.objects.filter(pk=space.pk).update(enabled_modules=sorted(modules)) == 1
        result, executed = observed(call)
        assert result == expected
        assert (AUTHORITY_READER[0], line, key) in executed.switches
        assert retained_snapshot(retained) == before


@pytest.mark.area_tenant_migration
def test_locked_pledge_conceals_the_lock_from_the_donor_and_checks_the_feature_for_admins(settings):
    from apps.payments.donations.models import DonationPledge

    assert connection.get_autocommit()
    settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = 0
    key = "finance.recurring_donations"
    space = world("d13-locked-pledge", {"membership"}, features={key})
    donor = make_member("d13-locked-donor", space, membership_role="member", role=User.Role.REQUESTER)
    pledge = DonationPledge.objects.create(
        makerspace=space, donor=donor, donor_name="D13 donor", amount="10.00", currency="inr",
        starts_on=timezone.localdate(), next_due_on=timezone.localdate(), created_by=donor,
    )
    path = reverse("member-pledge", args=[space.pk, pledge.pk])
    body = {"action": "pause"}
    donor_client = bearer_client(donor)
    manager = make_member("d13-locked-pledge-admin", space)
    admin = bearer_client(manager, recent=True)
    own = DonationPledge.objects.create(  # the route serves only the caller's own pledge, so the staff caller has one
        makerspace=space, donor=manager, donor_name="D13 staff donor", amount="10.00", currency="inr",
        starts_on=timezone.localdate(), next_due_on=timezone.localdate(), created_by=manager,
    )
    own_path = reverse("member-pledge", args=[space.pk, own.pk])
    missing_path = reverse("member-pledge", args=[2_147_483_647, pledge.pk])
    missing = donor_client.post(missing_path, body, format="json")
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
    concealed = _post_while_frozen(space, donor_client, path, body)
    assert concealed == (404, "not_found", missing.json())
    pledge.refresh_from_db()
    assert pledge.status == "active"

    reader_cycle(
        space, "feature:" + key, lambda: _post_while_frozen(space, admin, own_path, body),
        expected_on=FROZEN_RESPONSE,
        expected_off=(404, "feature_disabled", {
            "detail": "This feature is turned off here.", "code": "feature_disabled", "key": key,
        }),
        readers={("apps/tenant_migration/locked_targets.py", "check_route_refusal")},
        retained=[DonationPledge.objects.filter(pk__in=(pledge.pk, own.pk))],
    )
