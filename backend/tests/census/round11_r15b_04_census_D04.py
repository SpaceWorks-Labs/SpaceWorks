"""Round 15 lane B shard 04 (decisions 760, 898): persisted worlds for the tenant-import object sweep, report-delivery cleanup, the cloud tick status, the hosting invoice number,
the trial stamp and the notification escalation sweep. Windows are ELAPSED durations (decision 898); every stored instant sits at the scenario's New York day end.

* ``tenant_migration.import_job_cleanup.cleanup_abandoned_import_objects``  a job of a space still ``importing`` whose ``expires_at <= now`` hands its staged objects to the rollback (inclusive)
  (the task and Beat rows are credited through it: the task is a thin forwarder)
* ``operations.report_delivery_retention._delete_scheduled_files``  a queued report object is deleted from its receipt's inclusive attempt time
* ``operations.cloud_quotas.projection.tick_status``     a task is "late" once ``next_due_at < now - 2 x interval`` (strict) or its last completion is more than 2 x interval old
* ``managed_hosting.billing._number``  hosting invoice numbers are the platform's own sequence, per UTC year (the platform has no tenant day): the next number continues THIS UTC year
* ``managed_hosting.trials.expire``  the trial end is stamped with the sweep's ``now`` exactly, once
* ``notifications.escalation.escalate_unseen_task`` (+ Beat)  an unseen urgent staff notice is escalated once ``created_at <= now - 30 min`` (inclusive) and only while ``created_at > now - 24 h`` (strict)
"""
from datetime import timedelta
from unittest import mock
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import ZERO, freeze, liveness, make
from tests.census.round11_r8_world_census_D04 import effect
from tests.census.scenarios_census_D04 import EDGE, key

MIN, HOUR = timedelta(minutes=1), timedelta(hours=1)


def _job(tenant, value):
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.models_import_job import TenantImportJob
    from apps.tenant_migration.models_import_objects import TenantImportObject
    Makerspace.objects.filter(pk=tenant.space.pk).update(lifecycle_state="importing")
    job = TenantImportJob.objects.create(source_archive_digest="d" * 64, expires_at=value, status="pending",
                                         target_makerspace_id=tenant.space.pk)
    TenantImportObject.objects.create(job=job, bucket_kind="private", source_key="k", staging_key="s", target_key="t",
                                      size=1, sha256="a" * 64, state="staged")
    return job


def _abandoned(invoke, tenant, at, row):
    from apps.operations.models import PeriodicTaskRun
    PeriodicTaskRun.objects.filter(name__startswith="tenant-import-").delete()
    seen = []
    with mock.patch("apps.tenant_migration.import_rollback.rollback_import_objects", side_effect=lambda job: seen.append(job.pk)):
        invoke(now=at)
    return [pk for pk in seen if pk == row.pk]


def _delivery(tenant, value):
    from apps.operations.models_report_schedules import ReportFileCleanup, ReportSchedule
    schedule = fill(ReportSchedule, tenant.ctx, makerspace=tenant.space)
    object_key = "census/" + uuid4().hex
    row = make("apps.operations.models_report_schedules.ReportDelivery", "expires_at", schedule=schedule,
               object_key=object_key)(tenant, value)
    ReportFileCleanup.objects.create(source_makerspace_id=tenant.space.pk, object_key=object_key, next_attempt_at=value)
    return row


def _delete_report(invoke, tenant, at, row):
    from apps.operations.models_report_schedules import ReportFileCleanup

    receipt = ReportFileCleanup.objects.get(object_key=row.object_key)
    with mock.patch("apps.operations.report_delivery_retention.delete_report_object", return_value=True) as delete:
        invoke([receipt.pk])
        if at >= receipt.next_attempt_at:
            delete.assert_called_once_with(row.object_key)
            assert not ReportFileCleanup.objects.filter(pk=receipt.pk).exists()
        else:
            delete.assert_not_called()


def _tick_status(operation):
    def exercise(invoke, case, patch):
        from django.test import override_settings
        from apps.operations.models import CloudTaskState
        interval, now = 300, case.now
        freeze(patch, now)
        window = timedelta(seconds=2 * interval)

        def state(*, next_due, last):
            CloudTaskState.objects.all().delete()
            fill(CloudTaskState, {}, status="completed", next_due_at=next_due, last_completed_at=last)
            return invoke()["state"]
        fresh, later = now - timedelta(seconds=1), now + 30 * 24 * HOUR
        with override_settings(FREE_TICK_INTERVAL_SECONDS=interval):
            assert [state(next_due=now - window + EDGE, last=fresh), state(next_due=now - window, last=fresh),
                    state(next_due=now - window - EDGE, last=fresh)] == ["ok", "ok", "late"]
            assert [state(next_due=later, last=now - window), state(next_due=later, last=now - window - timedelta(seconds=1))] == ["ok", "late"]
    return callable_case(operation, exercise)


def _invoice_number(operation):
    def exercise(invoke, case, patch):
        from apps.managed_hosting.models import HostingInvoice
        year = case.now.year  # the platform sequence is per UTC year (year_end: 2025-01-01T04:30Z is already 2025 here)
        freeze(patch, case.now)
        space = mk_world(case).space
        for number in (f"SWH-{year - 1}-00099", f"SWH-{year}-00007"):
            fill(HostingInvoice, {}, number=number, makerspace=space, makerspace_id_snapshot=space.pk, makerspace_name="x",
                 description="d", amount_minor=1, currency="USD", due_on=case.date)
        assert invoke() == f"SWH-{year}-00008"
        assert HostingInvoice.objects.filter(number=f"SWH-{year}-00008").count() == 0
    return callable_case(operation, exercise)


def _trial_expire(operation):
    def exercise(invoke, case, patch):
        from apps.managed_hosting.models import HostingPlan, SpacePlanAssignment
        space = mk_world(case).space
        plan = fill(HostingPlan, {})
        end = case.bounds[1]
        row = fill(SpacePlanAssignment, {}, makerspace=space, plan=plan, trial_ends_at=end)
        assert invoke(row, end - EDGE) is False
        row.refresh_from_db()
        assert row.trial_expired_at is None
        assert invoke(row, end) is True
        row.refresh_from_db()
        assert row.trial_expired_at == end
        assert invoke(row, end + EDGE) is False
        row.refresh_from_db()
        assert row.trial_expired_at == end
    return callable_case(operation, exercise)


def _inbox(tenant, value):
    space = tenant.space
    space.enabled_modules = sorted(set(space.enabled_modules) | {"notifications"})
    space.enabled_features = sorted(set(space.enabled_features) | {"notifications.escalation"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    return make("apps.notifications.models_inbox.NotificationInboxRow", "created_at", user=lambda t, v: t.actor, feature="hardware_requests",
                event="submitted", event_key=lambda t, v: uuid4(), audience="staff")(tenant, value)


def _escalated(invoke, tenant, at, row):
    seen = []
    with mock.patch("apps.notifications.escalation.escalate", side_effect=lambda space, group: seen.append(group["event_key"]) or True):
        invoke()
    return [pk for pk in seen if pk == row.event_key]


_T, _R, _P = "tenant_migration.import_job_cleanup", "operations.report_delivery_retention", "operations.cloud_quotas.projection"
_ESC = key("notifications.escalation", "escalate_unseen_task")
CASES = {
    key(_T, "cleanup_abandoned_import_objects"): liveness(key(_T, "cleanup_abandoned_import_objects"), ((_job, "due_lte", ZERO),),
                                                          _abandoned, scoped=False),
    key(_R, "_delete_scheduled_files"): liveness(key(_R, "_delete_scheduled_files"), ((_delivery, "due_lte", ZERO),),
                                                effect(_delete_report, lambda row: row.object_key == ""), scoped=False, per_probe=True),
    key(_P, "tick_status"): _tick_status(key(_P, "tick_status")),
    key("managed_hosting.billing", "_number"): _invoice_number(key("managed_hosting.billing", "_number")),
    key("managed_hosting.trials", "expire"): _trial_expire(key("managed_hosting.trials", "expire")),
    _ESC: liveness(_ESC, ((_inbox, "due_lte", 30 * MIN), (_inbox, "live_gt", 24 * HOUR)), _escalated, scoped=False,
                    expect=lambda row: row.event_key),
}
DATABASE_CASES = set(CASES)
