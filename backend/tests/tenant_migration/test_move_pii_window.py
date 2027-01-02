"""Starting a space move needs the superadmin's open personal-data window (decision 2235)."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock
import uuid

import pytest
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts import pii_access
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.data_export import pii_window
from apps.data_export.models import DataExportJob
from apps.tenant_migration import (
    admission, archive_envelope, selfhost_move, services_export_job, views_admission_export,
)
from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from tests.tenant_migration.source_gate_helpers import make_actor, make_space
from tests.tenant_migration.source_ready import source_ready  # noqa: F401 (fixture)

Status = SelfHostMoveRequest.Status


@pytest.fixture
def closed(monkeypatch):
    """A platform superadmin without a window. Returns the stages whose refusal was audited."""
    refusals = []
    for module in ("apps.accounts.pii_presentation", "apps.tenant_migration.move_window"):
        monkeypatch.setattr(f"{module}.pii_visible", lambda *_a, **_k: False)
    monkeypatch.setattr(pii_window, "record_refusal",
                        lambda actor, space, stage, target=None, **_more: refusals.append(stage))
    monkeypatch.setattr("apps.tenant_migration.move_window.http_boundary_tenant_write", lambda _id: nullcontext())
    return refusals


def test_a_move_export_does_not_start_without_a_window(closed, monkeypatch):
    dispatch = Mock()
    monkeypatch.setattr(selfhost_move, "_require_superadmin", lambda actor: None)
    monkeypatch.setattr(selfhost_move, "canonical_one_shot_recipient", dispatch)
    with pytest.raises(PermissionDenied) as refused:
        selfhost_move.start_export(object(), SimpleNamespace(makerspace_id=7, makerspace=SimpleNamespace(pk=7)), "key")
    assert str(refused.value.detail["code"]) == "pii_access_required"
    dispatch.assert_not_called()
    assert closed == ["move"]


def test_the_console_export_answers_with_the_code_the_screen_reads(closed, monkeypatch):
    create = Mock()
    monkeypatch.setattr(views_admission_export, "create_migration_export_job", create)
    monkeypatch.setattr(views_admission_export, "get_object_or_404", lambda *_a, **_k: SimpleNamespace(pk=7))
    monkeypatch.setattr(views_admission_export.MigrationAPIView, "get_throttles", lambda self: [])
    request = APIRequestFactory().post("/x", {
        "approval_id": str(uuid.uuid4()), "target_age_recipient": "age1" + "q" * 58}, format="json")
    force_authenticate(request, User(pk=1, username="root", is_superuser=True))
    answer = views_admission_export.MigrationExportListCreateView.as_view(permission_classes=())(
        request, makerspace_id=7)
    assert (answer.status_code, answer.data["code"]) == (403, "pii_access_required"), answer.data
    create.assert_not_called()
    assert closed == ["move"]


def test_a_window_that_closed_in_the_queue_stops_the_move_before_the_freeze(closed, monkeypatch, settings, tmp_path):
    settings.BACKUP_OPS_DIR = str(tmp_path)
    move = SimpleNamespace(pk=uuid.uuid4(), status=Status.EXPORTING, makerspace=object(), makerspace_id=7,
                           export_attempt=None)
    rows, build, closure = Mock(), Mock(), Mock()
    rows.select_related.return_value.filter.return_value.first.return_value = move
    monkeypatch.setattr(SelfHostMoveRequest, "objects", rows)
    monkeypatch.setattr(User, "objects", Mock())
    monkeypatch.setattr(selfhost_move, "_require_superadmin", lambda actor: None)
    monkeypatch.setattr(admission, "compute_pending_closure", closure)
    monkeypatch.setattr(archive_envelope, "build_tenant_migration_archive", build)
    finish = Mock()
    monkeypatch.setattr(selfhost_move, "_finish", finish)
    selfhost_move.run_export(move.pk, "key", 7)
    assert finish.call_args.kwargs["failure"] == "pii_access_required"
    assert finish.call_args.kwargs["claimed"] == []  # nothing was frozen
    build.assert_not_called(), closure.assert_not_called()


def test_a_window_that_closed_in_the_queue_stops_the_console_export_before_the_freeze(closed, monkeypatch):
    job = SimpleNamespace(pk="j", makerspace_id=7, makerspace=object(), requested_by=object(), object_key="k")
    build, fail, release = Mock(), Mock(), Mock()
    monkeypatch.setattr(services_export_job.TenantMigrationExportJob, "objects", Mock())
    monkeypatch.setattr(services_export_job.DataExportJob, "objects", Mock())
    monkeypatch.setattr(services_export_job.transaction, "atomic", lambda: nullcontext())
    monkeypatch.setattr(services_export_job.export_services, "_claim_job", lambda _pk, **_more: job)
    monkeypatch.setattr(services_export_job.export_services, "_fail_job", fail)
    monkeypatch.setattr(services_export_job, "build_tenant_migration_archive", build)
    monkeypatch.setattr(services_export_job, "release_failed_run", release)
    services_export_job.run_migration_export_job("j")
    build.assert_not_called(), release.assert_not_called()
    assert fail.call_args.args[1] == DataExportJob.FailureCode.PII_ACCESS_REQUIRED


# --- PostgreSQL ---------------------------------------------------------------------------------------


@pytest.mark.usefixtures("source_ready")
@pytest.mark.django_db(transaction=True)
def test_the_refusal_is_audited_and_a_closed_window_leaves_the_space_open(monkeypatch, settings, tmp_path):
    settings.BACKUP_OPS_DIR = str(tmp_path)
    space, actor = make_space("move-window"), make_actor()
    move = SelfHostMoveRequest.objects.create(makerspace=space, status=Status.APPROVED)
    monkeypatch.setattr(selfhost_move, "canonical_one_shot_recipient", lambda _raw: ("age1x", "f" * 16))
    monkeypatch.setattr(selfhost_move, "_dispatch", lambda *_a: None)
    monkeypatch.setattr("apps.tenant_migration.selfhost_move_notifications.notify_status", lambda _move: None)
    with pytest.raises(PermissionDenied):
        selfhost_move.start_export(actor, move, "age1x")
    assert AuditLog.objects.get(action="data_export.refused", makerspace=space).meta["stage"] == "move"

    grant = pii_access.open_grant(actor, space, "Exporting the space for its move")
    started = selfhost_move.start_export(actor, move, "age1x")
    pii_access.close_grant(actor, grant)
    failed = selfhost_move.run_export(move.pk, "age1x", actor.pk, started.export_attempt)
    assert (failed.status, failed.failure_code) == (Status.FAILED, "pii_access_required")
    assert not SourceMigrationGate.objects.filter(pk=space.pk).exclude(state=SourceMigrationGate.State.OPEN).exists()
