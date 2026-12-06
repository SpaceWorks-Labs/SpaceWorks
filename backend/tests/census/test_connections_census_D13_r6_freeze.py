"""Round 6, held cells 9 / 20 / 89: read-only and source freeze at the real import, stocktake and evidence routes.

Direct proofs (no global write guard): real credentials, the real gate writers with their audits asserted, exact
refusal codes, unchanged rows, then the same request succeeding after the gate reopens. HTTP is dispatched only
after every gate transaction has committed (decision 613: no lock is held across a request).
"""
from unittest.mock import Mock

import pytest
from django.db import connection

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from apps.space_controls.models import SpaceControlState
from apps.space_controls.services_access import lift_read_only, set_read_only
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from apps.tenant_migration.source_gate import quiesced_snapshot, reopen_after_verified_abort
from tests.api_r2.test_person_credentials import _bearer
from tests.census.gate_guard_census_D13 import assert_no_gate_locks
from tests.census.switches_census_D13 import world
from tests.census.test_connections_census_D13_write_routes import _assert_subject, route
from tests.hardware_requests.test_phase2_person_credential_boundary import delegated_credential
from tests.operations.route_support_cx11b_g4 import snapshot
from tests.return_helpers import make_member
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_bulk_import, pytest.mark.area_stocktake,
              pytest.mark.area_evidence_uploads]
MANUAL = SpaceControlState.ReadOnlySource.MANUAL.value
REASON = "D13 round 6 proves the real read-only boundary."


def _read_only_audits(space):
    return AuditLog.objects.filter(makerspace=space, action__in=(
        "space_control.read_only_enabled", "space_control.read_only_lifted")).order_by("pk")


def _close(space, root, state):
    """Close the gate through the real writer; returns (refusal code, reopen callable)."""
    if state == "read_only":
        set_read_only(root, space.pk, REASON)
        enabled = _read_only_audits(space).get()
        assert (enabled.action, enabled.actor_id, enabled.meta) == (
            "space_control.read_only_enabled", root.pk, {"source": MANUAL})

        def reopen():
            lift_read_only(root, space.pk)
            lifted = list(_read_only_audits(space))
            assert [(row.action, row.actor_id, row.meta) for row in lifted] == [
                ("space_control.read_only_enabled", root.pk, {"source": MANUAL}),
                ("space_control.read_only_lifted", root.pk, {"source": MANUAL})]
            assert SpaceControlState.objects.get(makerspace=space).read_only_at is None
        return "space_read_only", reopen
    with quiesced_snapshot(space, root) as lease:
        assert lease.state == SourceMigrationGate.State.QUIESCED
    gate = SourceMigrationGate.objects.get(makerspace=space)
    assert (gate.state, gate.owner_id) == (SourceMigrationGate.State.QUIESCED, lease.owner_id)

    def reopen():
        assert reopen_after_verified_abort(space, root) is True
        gate.refresh_from_db()
        assert (gate.state, gate.owner_id, gate.lease_expires_at, gate.fencing_token) == (
            SourceMigrationGate.State.OPEN, None, None, lease.fencing_token + 1)
        reopened = AuditLog.objects.filter(makerspace=space, action="tenant_migration.source_gate_reopened").get()
        assert (reopened.actor_id, reopened.meta) == (
            root.pk, {"owner_id": str(lease.owner_id), "fencing_token": lease.fencing_token})
    return "tenant_migration_quiesced", reopen


@pytest.mark.parametrize("credential", ["pat", "oauth"], ids=["person-token", "app-bearer"])
@pytest.mark.parametrize("state", ["read_only", "frozen"])
def test_delegated_token_import_is_refused_under_read_only_and_freeze_then_restored(credential, state, settings):
    assert connection.get_autocommit() is True and connection.in_atomic_block is False
    settings.API_CLIENT_AUTH_REQUIRED = False
    settings.HMAC_PROTECTED_PATH_PREFIXES = ["/api/v1/public/"]
    settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = 0
    space = world("d13-r6-token-freeze", {"bulk_import"})
    actor = make_member("d13-r6-token-manager", space)
    client = _bearer(delegated_credential(credential, actor, space))
    root = User.objects.get(username="d13-settings-root")
    path, body, success = route(space, "bulk_import")
    first = client.post(path, body, format="json")
    assert first.status_code == success, first.content
    _assert_subject(space, "bulk_import", first, count=1)
    code, reopen = _close(space, root, state)
    before = snapshot()
    refused = client.post(path, body, format="json")
    assert (refused.status_code, refused.json()["code"]) == (423, code), refused.content
    assert snapshot() == before
    assert InventoryProduct.objects.filter(makerspace=space, name="D13 write-route stock").count() == 1
    reopen()
    assert_no_gate_locks()
    again = client.post(path, body, format="json")
    assert again.status_code == success, again.content
    assert (again.data["created"], again.data["updated"], again.data["partial"]) == (0, 1, False)


@pytest.mark.parametrize("kind", ["bulk_import", "stocktake", "evidence_uploads"])
def test_read_only_enable_and_lift_are_each_audited_once_around_the_real_writer(kind, monkeypatch):
    from apps.evidence import services_upload
    assert connection.get_autocommit() is True and connection.in_atomic_block is False
    space = world("d13-r6-read-only", {"bulk_import", "stocktake"}, features={"stocktake.discipline"})
    client = bearer_client(make_member("d13-r6-route-manager", space), recent=True)
    provider = Mock(return_value={"url": "https://uploads.example.test", "fields": {}})
    monkeypatch.setattr(services_upload, "presigned_upload", provider)
    path, body, success = route(space, kind)
    root = User.objects.get(username="d13-settings-root")
    assert client.post(path, body, format="json").status_code == success
    code, reopen = _close(space, root, "read_only")
    before, calls = snapshot(), provider.call_count
    refused = client.post(path, body, format="json")
    assert (refused.status_code, refused.json()["code"]) == (423, code), refused.content
    assert snapshot() == before and provider.call_count == calls
    reopen()
    resumed = client.post(path, body, format="json")
    assert resumed.status_code == success, resumed.content
    _assert_subject(space, kind, resumed, count=2)
