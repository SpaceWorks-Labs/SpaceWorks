"""Expired scheduled-report files of a frozen or moved space are retired once: file, then rows, one audit entry."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.operations import report_file_closed
from apps.operations.models_report_exports import ReportExportJob
from apps.operations.models_report_schedules import ReportDelivery, ReportFileCleanup, ReportSchedule
from apps.operations.report_delivery_retention import sweep_report_files
from apps.operations.sweep_isolation import collect
from apps.operations.tasks_report_schedules import run_report_schedules_task
from apps.tenant_migration.models import SourceMigrationGate
from tests.accounts.account_factories import make_staff

pytestmark = pytest.mark.django_db(transaction=True)
State = SourceMigrationGate.State


def _space(slug, *, gate, lease=-timedelta(seconds=1)):
    space = Makerspace.objects.create(name=slug, slug=slug)
    now = timezone.now()
    SourceMigrationGate.objects.create(
        makerspace=space, state=gate, owner_id=SourceMigrationGate.new_owner_id(), heartbeat_at=now,
        lease_expires_at=now + lease)
    return space


def _files(space):
    """A delivery never queued, one already queued, and a locator whose schedule is gone."""
    now = timezone.now()
    schedule = ReportSchedule.objects.create(
        makerspace=space, created_by=make_staff(space, username=f"{space.slug}-owner"), report_key="summary",
        next_run_at=now + timedelta(days=1))
    keys = [f"reports/{space.pk}/{name}.csv" for name in ("unqueued", "queued", "orphan")]
    for key in keys[:2]:
        ReportDelivery.objects.create(schedule=schedule, object_key=key, status=ReportDelivery.Status.SENT,
                                      expires_at=now - timedelta(seconds=5))
    for key in keys[1:]:
        ReportFileCleanup.objects.create(source_makerspace_id=space.pk, object_key=key, next_attempt_at=now)
    return keys


def _left(space):
    return (ReportDelivery.objects.filter(schedule__makerspace=space).exclude(object_key="").count(),
            ReportFileCleanup.objects.filter(source_makerspace_id=space.pk).count(),
            AuditLog.objects.filter(makerspace=space, action="report_schedule.file_removed").count())


@pytest.fixture
def removed(monkeypatch):
    keys = []
    monkeypatch.setattr(report_file_closed, "delete_report_object", lambda key: keys.append(key) or True)
    return keys


@pytest.mark.parametrize("gate", [State.MIGRATED_OUT, State.DRAINING, State.QUIESCED])
def test_the_expired_files_of_a_closed_space_are_retired_exactly_once(gate, removed):
    space = _space(f"files-{gate}", gate=gate)
    keys = _files(space)
    sweep_report_files(timezone.now(), delete_object=lambda key: pytest.fail("the gate let this through"))
    assert _left(space) == (2, 2, 0)
    run_report_schedules_task()
    run_report_schedules_task()
    assert sorted(removed) == sorted(keys)
    assert _left(space) == (0, 0, 3)


def test_a_file_the_storage_kept_keeps_its_rows_and_the_next_run_retires_it(monkeypatch):
    space = _space("files-refused", gate=State.MIGRATED_OUT)
    _files(space)
    monkeypatch.setattr(report_file_closed, "delete_report_object", lambda key: False)
    with collect() as failures:
        report_file_closed.sweep_closed_report_files(timezone.now())
    assert failures.count == 3 and _left(space) == (2, 2, 0)

    monkeypatch.setattr(report_file_closed, "delete_report_object", lambda key: True)
    report_file_closed.sweep_closed_report_files(timezone.now())
    assert _left(space) == (0, 0, 3)


def test_a_freeze_still_renewed_and_an_open_space_are_left_alone(removed):
    waiting = _space("files-waiting", gate=State.QUIESCED, lease=timedelta(minutes=5))
    open_ = _space("files-open", gate=State.OPEN)
    _files(waiting), _files(open_)
    report_file_closed.sweep_closed_report_files(timezone.now())
    assert removed == [] and _left(waiting) == (2, 2, 0) and _left(open_) == (2, 2, 0)


def _reopened(space):
    SourceMigrationGate.objects.filter(makerspace=space).update(state=State.OPEN)


def _freeze_renewed(space):
    SourceMigrationGate.objects.filter(makerspace=space).update(
        state=State.QUIESCED, lease_expires_at=timezone.now() + timedelta(minutes=5))


def _link_extended(space):
    ReportDelivery.objects.filter(schedule__makerspace=space).update(expires_at=timezone.now() + timedelta(hours=1))


@pytest.mark.parametrize("change", [_reopened, _freeze_renewed, _link_extended])
def test_a_change_after_the_file_was_chosen_keeps_it(change, removed):
    space = _space(f"files{change.__name__}", gate=State.DRAINING)
    keys = _files(space)
    change(space)
    # The orphan has no delivery whose life could be extended.
    for key in keys[:2] if change is _link_extended else keys:
        report_file_closed.retire_closed_file(space.pk, key)
    assert removed == [] and _left(space) == (2, 2, 0)


def test_the_file_of_an_export_job_stays_with_the_export(removed):
    space = _space("files-export", gate=State.MIGRATED_OUT)
    now = timezone.now()
    job = ReportExportJob.objects.create(
        makerspace=space, requested_by=make_staff(space, username="files-export-owner"), report_key="audit-trail",
        object_key=f"report-exports/{space.pk}/job.csv", status="ready", expires_at=now + timedelta(hours=1))
    ReportFileCleanup.objects.create(source_makerspace_id=space.pk, object_key=job.object_key, next_attempt_at=now)
    report_file_closed.sweep_closed_report_files(now)
    assert removed == [] and ReportFileCleanup.objects.filter(object_key=job.object_key).exists()
