"""An expired report export of a frozen or moved space is retired once: file, row, locator and audit record."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.operations import report_export_closed
from apps.operations.models_report_exports import ReportExportJob
from apps.operations.models_report_schedules import ReportFileCleanup
from apps.operations.report_export_jobs import sweep_export_jobs
from apps.operations.sweep_isolation import collect
from apps.tenant_migration.models import SourceMigrationGate
from tests.accounts.account_factories import make_staff

pytestmark = pytest.mark.django_db(transaction=True)
State = SourceMigrationGate.State


def _expired_export(slug, *, gate, lease=-timedelta(seconds=1)):
    space = Makerspace.objects.create(name=slug, slug=slug)
    now = timezone.now()
    job = ReportExportJob.objects.create(
        makerspace=space, requested_by=make_staff(space, username=f"{slug}-owner"), report_key="audit-trail",
        object_key=f"report-exports/{space.pk}/{slug}.csv", status="ready", expires_at=now - timedelta(seconds=5))
    ReportFileCleanup.objects.create(source_makerspace_id=space.pk, object_key=job.object_key,
                                     next_attempt_at=now + timedelta(minutes=20))
    SourceMigrationGate.objects.create(
        makerspace=space, state=gate, owner_id=SourceMigrationGate.new_owner_id(), heartbeat_at=now,
        lease_expires_at=now + lease)
    return space, job


def _left(space, job):
    return (ReportExportJob.objects.filter(pk=job.pk).exists(),
            ReportFileCleanup.objects.filter(object_key=job.object_key).exists(),
            AuditLog.objects.filter(makerspace=space, action="report.export_expired").count())


@pytest.mark.parametrize("gate", [State.MIGRATED_OUT, State.DRAINING, State.QUIESCED])
def test_the_expired_export_of_a_closed_space_is_retired_exactly_once(gate, monkeypatch):
    removed = []
    monkeypatch.setattr(report_export_closed, "delete_report_object", lambda key: removed.append(key) or True)
    space, job = _expired_export(f"report-{gate}", gate=gate)
    with collect() as failures:
        sweep_export_jobs(timezone.now())
        sweep_export_jobs(timezone.now())
    assert failures.count == 0 and removed == [job.object_key]
    assert _left(space, job) == (False, False, 1)


def test_a_file_the_storage_kept_keeps_its_row_and_the_next_run_retires_it(monkeypatch):
    monkeypatch.setattr(report_export_closed, "delete_report_object", lambda key: False)
    space, job = _expired_export("report-refused", gate=State.MIGRATED_OUT)
    with collect() as failures:
        sweep_export_jobs(timezone.now())
    assert failures.count == 1 and _left(space, job) == (True, True, 0)

    monkeypatch.setattr(report_export_closed, "delete_report_object", lambda key: True)
    sweep_export_jobs(timezone.now())
    assert _left(space, job) == (False, False, 1)


@pytest.mark.parametrize("change", ["reopened", "renewed", "extended"])
def test_a_change_after_the_export_was_chosen_keeps_it(change, monkeypatch):
    monkeypatch.setattr(report_export_closed, "delete_report_object",
                        lambda key: pytest.fail("a file was deleted on an old reading"))
    space, job = _expired_export(f"report-{change}", gate=State.DRAINING)
    later = timezone.now() + timedelta(minutes=5)
    if change == "reopened":
        SourceMigrationGate.objects.filter(makerspace=space).update(state=State.OPEN)
    elif change == "renewed":
        SourceMigrationGate.objects.filter(makerspace=space).update(state=State.QUIESCED, lease_expires_at=later)
    else:
        ReportExportJob.objects.filter(pk=job.pk).update(expires_at=later)
    report_export_closed.retire_closed_export(job)
    assert _left(space, job) == (True, True, 0)


def test_a_freeze_still_renewed_keeps_the_export(monkeypatch):
    monkeypatch.setattr(report_export_closed, "delete_report_object",
                        lambda key: pytest.fail("a waiting freeze lost a file"))
    space, job = _expired_export("report-waiting", gate=State.QUIESCED, lease=timedelta(minutes=5))
    with collect() as failures:
        sweep_export_jobs(timezone.now())
    assert failures.count == 0 and _left(space, job) == (True, True, 0)
