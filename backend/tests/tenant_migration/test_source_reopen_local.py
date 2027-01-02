"""When a pause may end, and what the two reopen forms and routes demand, without a database."""
import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.urls import resolve, reverse
from django.utils import timezone

from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.tenant_migration import source_gate_reopen
from apps.tenant_migration.gate_policy_http import HTTP_EXEMPTIONS, SELF_LOCKING_HTTP_ROUTES
from apps.tenant_migration.serializers_reopen import EndPauseSerializer

NOW = timezone.now()


def _model(row, **extra):
    query = SimpleNamespace(first=lambda: row, exists=lambda: row is not None)
    manager = SimpleNamespace(filter=lambda **_: query)
    manager.select_related = lambda *_: manager
    return SimpleNamespace(objects=manager, **extra)


@pytest.mark.parametrize("owner, live, reason", [
    ({}, True, "held"), ({}, False, ""),
    ({"export": "available"}, True, ""), ({"export": "failed"}, True, ""),
    ({"export": "running"}, True, "running"), ({"export": "running"}, False, "running"),
    ({"export": "overdue"}, False, ""),
    ({"move": "exported"}, True, ""), ({"move": "exporting"}, True, "running"), ({"move": "exporting"}, False, ""),
    ({"capture": "captured"}, True, "running"), ({"capture": "capturing"}, False, ""),
    ({"restore": "applying"}, False, "running"), ({"restore": "failed"}, True, ""),
])
def test_who_owns_a_pause_decides_whether_it_can_end(monkeypatch, owner, live, reason):
    from apps.backup.models import MakerspaceRestoreOperation as Op
    from apps.data_export.models import DataExportJob
    rows = {kind: SimpleNamespace(status=value, stage=value, Stage=Op.Stage) for kind, value in owner.items()}
    overdue = owner.get("export") == "overdue"
    if overdue:
        rows["export"].status = DataExportJob.Status.RUNNING
    monkeypatch.setattr(source_gate_reopen.storage, "job_deadline",
                        lambda _job: NOW + timedelta(minutes=-1 if overdue else 1))
    monkeypatch.setattr(source_gate_reopen, "MakerspaceRestoreOperation", _model(rows.get("restore")))
    monkeypatch.setattr(source_gate_reopen, "DataExportJob", _model(rows.get("export")))
    monkeypatch.setattr(source_gate_reopen, "SelfHostMoveRequest", _model(
        rows.get("move"), Status=source_gate_reopen.SelfHostMoveRequest.Status))
    monkeypatch.setattr(source_gate_reopen, "TenantDumpCapture", _model(rows.get("capture")))
    gate = SimpleNamespace(pk=1, owner_id=uuid.uuid4(), state="quiesced",
                           lease_expires_at=NOW + timedelta(minutes=1 if live else -1))
    assert source_gate_reopen._in_use(gate, NOW) == reason
    gate.state = "migrated_out"
    assert source_gate_reopen._in_use(gate, NOW) == "migrated_out"


@pytest.mark.parametrize("typed, valid", [("The Forge", True), (" The Forge ", True), ("the forge", False), ("", False)])
def test_the_name_is_typed_exactly(typed, valid):
    form = EndPauseSerializer(data={"confirm": typed, "fencing_token": 3},
                              context={"makerspace": SimpleNamespace(name="The Forge")})
    assert form.is_valid() == valid


@pytest.mark.parametrize("name, args", [
    ("tenant-migration-source-force-reopen", (1, uuid.uuid4())), ("tenant-migration-source-pause", (1,))])
def test_both_routes_are_platform_only_and_lock_for_themselves(name, args):
    assert resolve(reverse(name, args=args)).func.view_class.permission_classes == [IsActiveSuperAdmin]
    assert name in SELF_LOCKING_HTTP_ROUTES and name in HTTP_EXEMPTIONS
