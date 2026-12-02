"""Actual import, stocktake and evidence writers under read-only and source freeze."""
from unittest.mock import Mock

import pytest
from django.db import connection
from apps.accounts.models import User
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from apps.tenant_migration.source_gate import quiesced_snapshot, reopen_after_verified_abort
from apps.space_controls.services_access import lift_read_only, set_read_only
from tests.operations.route_support_cx11b_g4 import snapshot
from tests.return_helpers import make_member
from tests.stage4.helpers import bearer_client
from tests.census.switches_census_D13 import world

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
