"""Flow audit 1.0.0 (FLOW-PLATFORM): the per-space restore journal in every stage it can be driven from."""
import pytest
from django.db import IntegrityError, transaction
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.audit.models import AuditLog
from apps.backup import space_restore_services as services
from apps.backup.models import MakerspaceRestoreOperation as Op
from tests.r2_superadmin_local.helpers import manager, space, superadmin

pytestmark = pytest.mark.django_db


@pytest.fixture
def op_factory():
    def make(stage, lab=None):
        return Op.objects.create(makerspace=lab or space(), stage=stage)
    return make


def test_confirm_moves_the_stage_and_writes_one_audit_row(op_factory, monkeypatch):
    monkeypatch.setattr("apps.backup.tasks_space_restore.dispatch_apply", lambda op: None)
    op = op_factory(Op.Stage.PREVIEW_READY)
    moved = services.confirm_restore(superadmin(), op, op.makerspace.slug)
    assert moved.stage == Op.Stage.APPLYING
    assert AuditLog.objects.filter(action="backup.space_restore_confirmed").count() == 1


def test_a_lost_audit_row_rolls_the_confirmation_back(op_factory, monkeypatch):
    monkeypatch.setattr("apps.backup.tasks_space_restore.dispatch_apply", lambda op: pytest.fail("dispatched"))

    def broken(*args, **kwargs):
        raise RuntimeError("audit store down")

    monkeypatch.setattr(services.audit, "record", broken)
    op = op_factory(Op.Stage.PREVIEW_READY)
    with pytest.raises(RuntimeError):
        services.confirm_restore(superadmin(), op, op.makerspace.slug)
    assert Op.objects.get(pk=op.pk).stage == Op.Stage.PREVIEW_READY  # still confirmable, never silently applying


def test_a_lost_audit_row_rolls_the_abort_back(op_factory, monkeypatch):
    monkeypatch.setattr(services.audit, "record", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    op = op_factory(Op.Stage.PREVIEW_READY)
    with pytest.raises(RuntimeError):
        services.abort_restore(superadmin(), op)
    row = Op.objects.get(pk=op.pk)
    assert row.stage == Op.Stage.PREVIEW_READY and row.finished_at is None


@pytest.mark.parametrize("stage", [Op.Stage.APPLYING, Op.Stage.COMPLETED, Op.Stage.FAILED, Op.Stage.ABORTED])
def test_abort_is_refused_once_applying_or_finished(op_factory, stage):
    op = op_factory(stage)
    with pytest.raises(ValidationError) as caught:
        services.abort_restore(superadmin(), op)
    assert caught.value.detail["code"] == "stage_conflict"
    assert Op.objects.get(pk=op.pk).stage == stage
    assert not AuditLog.objects.filter(action="backup.space_restore_aborted").exists()


@pytest.mark.parametrize("stage", [Op.Stage.REQUESTED, Op.Stage.STAGING, Op.Stage.APPLYING, Op.Stage.COMPLETED])
def test_confirm_only_from_preview_ready(op_factory, stage):
    op = op_factory(stage)
    with pytest.raises(ValidationError) as caught:
        services.confirm_restore(superadmin(), op, op.makerspace.slug)
    assert caught.value.detail["code"] == "stage_conflict"
    assert Op.objects.get(pk=op.pk).stage == stage


def test_confirm_needs_the_slug_typed_back_and_a_clean_preview(op_factory):
    op = op_factory(Op.Stage.PREVIEW_READY)
    root = superadmin()
    with pytest.raises(ValidationError) as caught:
        services.confirm_restore(root, op, "not-the-slug")
    assert caught.value.detail["code"] == "confirmation_mismatch"
    op.preview = {"blocked": True}
    with pytest.raises(ValidationError) as caught:
        services.confirm_restore(root, op, op.makerspace.slug)
    assert caught.value.detail["code"] == "dangling_references"
    assert Op.objects.get(pk=op.pk).stage == Op.Stage.PREVIEW_READY


def test_a_space_manager_cannot_confirm_or_abort_a_restore(op_factory):
    op = op_factory(Op.Stage.PREVIEW_READY)
    boss = manager(op.makerspace)
    with pytest.raises(PermissionDenied):
        services.confirm_restore(boss, op, op.makerspace.slug)
    with pytest.raises(PermissionDenied):
        services.abort_restore(boss, op)
    assert Op.objects.get(pk=op.pk).stage == Op.Stage.PREVIEW_READY


def test_a_space_cannot_hold_two_unfinished_restores_but_may_start_another_after_one_finishes(op_factory):
    lab = space()
    first = op_factory(Op.Stage.PREVIEW_READY, lab)
    with pytest.raises(IntegrityError), transaction.atomic():
        op_factory(Op.Stage.REQUESTED, lab)
    Op.objects.filter(pk=first.pk).update(stage=Op.Stage.ABORTED)
    assert op_factory(Op.Stage.REQUESTED, lab).stage == Op.Stage.REQUESTED


def test_failing_an_op_that_already_moved_on_changes_nothing_and_audits_nothing(op_factory):
    op = op_factory(Op.Stage.COMPLETED)
    assert services.fail(op.pk, (Op.Stage.APPLYING,), RuntimeError("late failure")) is None
    assert Op.objects.get(pk=op.pk).stage == Op.Stage.COMPLETED
    assert not AuditLog.objects.filter(action="backup.space_restore_failed").exists()
