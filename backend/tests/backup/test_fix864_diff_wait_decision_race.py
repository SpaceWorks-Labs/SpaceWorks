"""REVIEW-864 / D03-R6 race 1: the restore decision window expiring must not overwrite a decision.

``backup_control diff-wait`` polls the decision, and once its window passes it aborts the restore. A proceed/reset
that committed after the last poll used to be overwritten by an unconditional ABORT update, and the deployment
recovery state was returned to normal while the operator's decision audit said otherwise. The abort is now a
compare-and-swap on ``decision = pending``.
"""
from datetime import timedelta
from io import StringIO

import pytest
from django.db import connections
from django.utils import timezone

from apps.accounts.models import User
from apps.backup.management.commands import backup_control
from apps.backup.models import BackupArchive, DeploymentRecoveryState, RestoreOperation

pytestmark = pytest.mark.django_db(transaction=True)


def _quiesced_restore(decision):
    actor = User.objects.create_superuser(username="diff-wait-race", password="secret")
    archive = BackupArchive.objects.create(
        scope=BackupArchive.Scope.DEPLOYMENT, requested_by=actor, status=BackupArchive.Status.AVAILABLE,
        object_key="backup-archives/deployment/diff-wait.tar.age", age_encrypted=True,
        expires_at=timezone.now() + timedelta(days=1))
    restore = RestoreOperation.objects.create(
        archive=archive, kind=RestoreOperation.Kind.ROLLBACK_IN_PLACE, requested_by=actor,
        stage=RestoreOperation.Stage.QUIESCED, decision=decision)
    DeploymentRecoveryState.objects.update_or_create(
        pk=1, defaults={"mode": DeploymentRecoveryState.Mode.QUIESCED, "active_restore": restore})
    return restore


def _run_diff_wait(monkeypatch, settings, restore):
    settings.BACKUP_DECISION_SECONDS = 0  # the window is already over when the poll loop starts
    monkeypatch.setattr(backup_control, "compute_restore_diff",
                        lambda *, archive_using, within_snapshot: within_snapshot({"tables_changed": 0}))
    # The command opens its own "restore_control" connection; pytest-django forbids undeclared aliases, so
    # route that alias to the test's default connection (the SQL under test is identical).
    class Routed:
        databases = {}

        def __getitem__(self, alias):
            return connections["default"]

    monkeypatch.setattr(backup_control, "connections", Routed())
    command = backup_control.Command(stdout=StringIO())
    command._diff_wait(str(restore.pk), "archive_db")
    return command.stdout.getvalue().strip()


def test_a_decision_that_landed_before_the_window_closed_is_not_aborted(monkeypatch, settings):
    restore = _quiesced_restore(RestoreOperation.Decision.PROCEED)
    deadline = timezone.now() + timedelta(minutes=5)
    RestoreOperation.objects.filter(pk=restore.pk).update(
        restore_diff={"tables_changed": 3}, decision_deadline_at=deadline,
    )

    output = _run_diff_wait(monkeypatch, settings, restore)

    restore.refresh_from_db()
    assert output == RestoreOperation.Decision.PROCEED
    assert restore.decision == RestoreOperation.Decision.PROCEED
    assert restore.stage == RestoreOperation.Stage.QUIESCED
    assert (restore.restore_diff, restore.decision_deadline_at) == ({"tables_changed": 3}, deadline)
    state = DeploymentRecoveryState.objects.get(pk=1)
    assert state.mode == DeploymentRecoveryState.Mode.QUIESCED and state.active_restore_id == restore.pk


def test_an_undecided_window_still_aborts_and_releases_the_recovery_state(monkeypatch, settings):
    restore = _quiesced_restore(RestoreOperation.Decision.PENDING)

    output = _run_diff_wait(monkeypatch, settings, restore)

    restore.refresh_from_db()
    assert output == "abort"
    assert restore.decision == RestoreOperation.Decision.ABORT and restore.stage == RestoreOperation.Stage.ABORTED
    state = DeploymentRecoveryState.objects.get(pk=1)
    assert state.mode == DeploymentRecoveryState.Mode.NORMAL and state.active_restore_id is None
