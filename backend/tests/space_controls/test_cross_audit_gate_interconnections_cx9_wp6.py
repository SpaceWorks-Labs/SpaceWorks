"""Space permits never bypass a source freeze, and contexts cannot leak authority."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.space_controls.errors import SpaceReadOnly, SpaceSuspended
from apps.space_controls.models import SpaceControlState
from apps.space_controls.superadmin_bypass import Bypass, confirm, scope
from apps.space_controls.write_policy import enforcing_read_only, fanout_context
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.gate_runtime import source_archive_write, tenant_write
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from tests.r2_superadmin_local.helpers import superadmin
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform, pytest.mark.area_tenant_migration]


def restrict(space, state):
    if state == "suspended":
        Makerspace.objects.filter(pk=space.pk).update(lifecycle_state="suspended")
    else:
        SpaceControlState.objects.create(makerspace=space, read_only_at=timezone.now(),
            read_only_source=SpaceControlState.ReadOnlySource.MANUAL)


@pytest.mark.parametrize("state,error_type,code", [
    ("read_only", SpaceReadOnly, "space_read_only"),
    ("suspended", SpaceSuspended, "space_suspended"),
])
@pytest.mark.parametrize("operation,read_only_ok,suspended_ok", [
    ("gateway_poll", True, True), ("membership_admission_settlement", True, True),
    ("account_purge", True, True), ("encryption.key_job", True, True),
    ("canonical_retention", True, False), ("notification_retention", True, False),
    ("devices.adapter_retention", True, False), ("loan_pickup_expiry", True, False),
    ("subject_export_recovery", True, False), ("notification_contract_outbox", True, False),
    ("membership_renewal", False, False), ("unregistered_sweep", False, False),
])
def test_fanout_permits_are_narrow_and_restore_after_exit(
        state, error_type, code, operation, read_only_ok, suspended_ok):
    space = make_space("wp6-fanout-permit")
    restrict(space, state)
    before = AuditLog.objects.count()
    allowed = read_only_ok if state == "read_only" else suspended_ok
    with fanout_context(operation):
        if allowed:
            with tenant_write(space.pk):
                assert AuditLog.objects.count() == before
        else:
            with pytest.raises(error_type) as error:
                with tenant_write(space.pk):
                    pytest.fail("A forbidden fanout crossed the write boundary")
            assert error.value.code == code
    # A permitted delivery/settlement cannot authorize the next interactive write.
    with enforcing_read_only(), pytest.raises(error_type) as error:
        with tenant_write(space.pk):
            pytest.fail("The fanout context leaked a permit")
    assert error.value.code == code
    assert AuditLog.objects.count() == before


@pytest.mark.parametrize("state", ["read_only", "suspended"])
@pytest.mark.parametrize("gate_state", ["draining", "quiesced", "migrated_out"])
@pytest.mark.parametrize("authority", ["settlement", "retention", "superadmin"])
def test_closed_migration_gate_precedes_every_space_control_permit(state, gate_state, authority):
    space = make_space("wp6-source-freeze-priority")
    root = superadmin()
    restrict(space, state)
    now = timezone.now()
    gate = SourceMigrationGate.objects.create(makerspace=space, state=gate_state,
        owner_id=uuid4(), fencing_token=7, heartbeat_at=now,
        lease_expires_at=now + timedelta(minutes=10))
    retained = SourceMigrationGate.objects.filter(pk=gate.pk).values().get()
    before = AuditLog.objects.count()
    with scope(Bypass(label="wp6-source-priority")), fanout_context(
            "gateway_poll" if authority == "settlement" else "canonical_retention"):
        if authority == "superadmin":
            confirm(root)
        with pytest.raises(SourceMigrationGateClosed) as error:
            with tenant_write(space.pk):
                pytest.fail("A space-control permit bypassed a migration freeze")
        assert (type(error.value), error.value.code, error.value.purpose) == (
            SourceMigrationGateClosed, "tenant_migration_quiesced", "migration")
    assert SourceMigrationGate.objects.filter(pk=gate.pk).values().get() == retained
    assert AuditLog.objects.count() == before


@pytest.mark.parametrize("lease_seconds", [-1, 0, 1])
@pytest.mark.parametrize("identity", ["matching", "wrong_owner", "wrong_fence"])
def test_archive_authority_requires_exact_owner_fence_and_unexpired_lease(
        lease_seconds, identity, monkeypatch):
    space = make_space("wp6-archive-lease")
    now, owner = timezone.now(), uuid4()
    gate = SourceMigrationGate.objects.create(makerspace=space, state="quiesced",
        owner_id=owner, fencing_token=7, heartbeat_at=now,
        lease_expires_at=now + timedelta(seconds=lease_seconds))
    monkeypatch.setattr(timezone, "now", lambda: now)
    before = SourceMigrationGate.objects.filter(pk=gate.pk).values().get()
    supplied_owner = uuid4() if identity == "wrong_owner" else owner
    supplied_fence = 8 if identity == "wrong_fence" else 7
    if identity == "matching" and lease_seconds == 1:
        with source_archive_write(space.pk, supplied_owner, supplied_fence):
            assert SourceMigrationGate.objects.filter(pk=gate.pk).values().get() == before
    else:
        with pytest.raises(SourceMigrationGateClosed) as error:
            with source_archive_write(space.pk, supplied_owner, supplied_fence):
                pytest.fail("Expired or mismatched archive authority was admitted")
        assert (error.value.code, error.value.purpose) == ("tenant_migration_quiesced", "migration")
    # Even a valid archive lease must be confined to its context.
    with pytest.raises(SourceMigrationGateClosed) as error:
        with tenant_write(space.pk):
            pytest.fail("Archive authority leaked out of its context")
    assert error.value.code == "tenant_migration_quiesced"
    assert SourceMigrationGate.objects.filter(pk=gate.pk).values().get() == before
