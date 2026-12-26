"""Platform sweeps advance past work that cannot complete this tick."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock, patch
from urllib.parse import urlencode

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.makerspaces.models import Makerspace, MakerspaceMembership, MembershipPlan, MembershipTerm
from apps.operations.models import ReportDelivery, ReportSchedule
from apps.space_controls.models import SpaceControlState
from tests.return_helpers import authenticated_client, make_member, make_product, make_space
from tests.tenant_migration import source_gate_helpers


pytestmark = pytest.mark.django_db


def enable(space, *, modules=(), features=()):
    space.enabled_modules = sorted(set(space.enabled_modules) | set(modules))
    space.enabled_features = sorted(set(space.enabled_features) | set(features))
    space.save(update_fields=["enabled_modules", "enabled_features"])
    return space


def restrict(space, state, now):
    if state == "suspended":
        Makerspace.objects.filter(pk=space.pk).update(lifecycle_state=state)
    else:
        SpaceControlState.objects.update_or_create(makerspace=space, defaults={
            "read_only_at": now, "read_only_source": SpaceControlState.ReadOnlySource.MANUAL,
        })


def test_p01_failed_nightlies_back_off_and_raise_repeated_failure_audit(monkeypatch):
    from apps.backup import services
    from apps.backup.models import BackupArchive, PlatformBackupSettings
    from apps.backup.space_backup_schedule import run_due_space_backups

    failures = [make_space("fxn-backup-a"), make_space("fxn-backup-b")]
    healthy = make_space("fxn-backup-c")
    now = timezone.now()
    PlatformBackupSettings.objects.update_or_create(pk=1, defaults={"automatic_backups_enabled": True})
    for index in (3, 2):
        for space in failures:
            archive = BackupArchive.objects.create(
                makerspace=space, scope="makerspace", trigger="nightly", status="failed",
                object_key=f"backup-archives/{space.slug}/{index}.tar.age",
            )
            BackupArchive.objects.filter(pk=archive.pk).update(created_at=now - timedelta(days=index))

    def run_archive(pk):
        archive = BackupArchive.objects.get(pk=pk)
        if archive.makerspace == healthy:
            values = {"status": "available", "completed_at": now, "expires_at": now + timedelta(days=7)}
        else:
            values = {"status": "failed"}
        BackupArchive.objects.filter(pk=pk).update(**values)
        archive.refresh_from_db()
        return archive

    monkeypatch.setattr("apps.backup.space_pause.needed", lambda: False)
    monkeypatch.setattr(services, "run_archive", run_archive)
    assert sum(run_due_space_backups() for _ in range(3)) == 1
    assert BackupArchive.objects.filter(makerspace=healthy, trigger="nightly", status="available").count() == 1
    for space in failures:
        assert BackupArchive.objects.filter(makerspace=space, status="failed").count() == 3
        assert AuditLog.objects.get(makerspace=space, action="backup.nightly_repeated_failure").meta == {
            "consecutive_failures_at_least": 3,
        }


def schedule_for(space, now, creator=None, **overrides):
    return ReportSchedule.objects.create(**{
        "makerspace": space, "report_key": "most-lent", "created_by": creator,
        "next_run_at": now - timedelta(minutes=1), "recipient_emails": ["ops@example.test"],
        **overrides,
    })


def test_p02_disabled_and_frozen_schedules_leave_room_for_healthy_delivery(monkeypatch):
    from apps.operations import report_schedule_services as services

    now = timezone.now()
    disabled = enable(make_space("fxn-report-disabled"), modules=("reports",))
    disabled.enabled_features = [key for key in disabled.enabled_features if key != "loans.enabled"]
    disabled.save(update_fields=["enabled_features"])
    frozen = enable(make_space("fxn-report-frozen"), modules=("reports",))
    healthy = enable(make_space("fxn-report-healthy"), modules=("reports", "request_workflow"), features=("loans.enabled",))
    manager = make_member("fxn-report-manager", healthy)
    blocked = [schedule_for(disabled, now) for _ in range(51)]
    held = schedule_for(frozen, now)
    live = schedule_for(healthy, now, manager)
    source_gate_helpers.close_gate(frozen, source_gate_helpers.make_actor())
    monkeypatch.setattr(services, "store_report_object", Mock())
    monkeypatch.setattr(services, "signed_download_url", Mock(return_value="https://bucket.test/report.csv"))
    monkeypatch.setattr(services, "_send", Mock(return_value=[]))
    assert services.run_report_schedules(now=now, limit=50) == {"delivered": 1, "failed": 0, "skipped": 52}
    assert ReportSchedule.objects.filter(pk__in=[row.pk for row in blocked], next_run_at__gt=now).count() == 51
    assert AuditLog.objects.filter(makerspace=disabled, action="report_schedule.skipped", meta__reason__startswith="module_disabled:").count() == 51
    held.refresh_from_db()
    assert held.next_run_at < now
    assert ReportDelivery.objects.get(schedule=live).status == "sent"


def test_p03_expired_exports_admit_restricted_spaces_and_scan_past_a_frozen_batch(monkeypatch):
    from apps.data_export import storage, tasks
    from apps.data_export.models import DataExportJob

    now = timezone.now()
    frozen, paused, readonly, healthy = [make_space(f"fxn-export-{state}") for state in (
        "frozen", "paused", "readonly", "healthy",
    )]
    live_jobs = []
    for space, total in ((frozen, 100), (paused, 1), (readonly, 1), (healthy, 1)):
        owner = make_member(f"fxn-export-owner-{space.pk}", space)
        for number in range(total):
            job = DataExportJob.objects.create(
                makerspace=space, requested_by=owner, fidelity="REDACTED", status="available",
                object_key=f"data-exports/{space.pk}/{number}.zip", expires_at=now - timedelta(days=2),
            )
            if space != frozen:
                live_jobs.append(job)
    source_gate_helpers.close_gate(frozen, source_gate_helpers.make_actor())
    restrict(paused, "suspended", now)
    restrict(readonly, "read_only", now)
    delete = Mock(return_value=True)
    monkeypatch.setattr(storage, "delete_object", delete)
    assert tasks.purge_expired_exports_task.run() == {"deleted": 3, "skipped": 100}
    assert set(DataExportJob.objects.values_list("makerspace_id", flat=True)) == {frozen.pk}
    assert {call.args[0] for call in delete.call_args_list} == {job.object_key for job in live_jobs}
    assert AuditLog.objects.filter(action="data_export.expired", makerspace__in=(paused, readonly, healthy)).count() == 3


def test_p05_failed_rollup_is_visible_and_next_space_completes(monkeypatch):
    from apps.evidence.models import EvidencePhoto
    from apps.operations import report_rollups, tasks
    from apps.operations.models import ReportRollupCursor
    from apps.operations.reports_module_health import build_module_operational_health

    spaces = [enable(make_space(f"fxn-rollup-{index}"), modules=("reports", "evidence_uploads")) for index in range(2)]
    for space in spaces:
        manager = make_member(f"fxn-rollup-manager-{space.pk}", space)
        with patch("django.utils.timezone.now", return_value=timezone.now() - timedelta(days=2)):
            EvidencePhoto.objects.create(makerspace=space, uploaded_by=manager, evidence_type="issue",
                                         object_key=f"evidence/{space.pk}/rollup.jpg")
    failing, healthy = spaces
    original = report_rollups._finalize_bucket

    def finalize(space, *args):
        if space == failing:
            raise RuntimeError("rollup fixture failure")
        return original(space, *args)

    monkeypatch.setattr(report_rollups, "_finalize_bucket", finalize)
    assert tasks.finalize_report_rollups_task.run() == {"skipped": 0, "spaces_failed": 1, "completed": 1}
    assert ReportRollupCursor.objects.get(makerspace=failing).last_error_code == "rollup_failed"
    assert ReportRollupCursor.objects.get(makerspace=healthy).rolled_through is not None
    health = build_module_operational_health(failing.pk)
    assert next(row for row in health.records if row["module_key"] == "evidence_uploads")["rollup_state"] == "failed"
    assert AuditLog.objects.get(makerspace=failing, action="report.rollup_failed").meta["error_code"] == "rollup_failed"


@pytest.mark.django_db(transaction=True)
def test_p06_quota_skip_advances_stocktake_and_next_occurrence_creates_session(settings):
    from apps.operations.models import StocktakeSchedule, StocktakeSession
    from apps.operations.models_reminders import ReminderSchedule
    from apps.operations.reminder_sweeper import run_reminder_sweep

    settings.MANAGED_PLANS_ENABLED = False
    space = enable(make_space("fxn-stocktake"), modules=("stocktake",), features=("loans.enabled", "stocktake.discipline"))
    space.resource_limit_overrides = {"stocktake_sessions_monthly": 0}
    space.save(update_fields=["resource_limit_overrides"])
    now = timezone.now()
    due = to_local(space, now).date()
    schedule = StocktakeSchedule.objects.create(makerspace=space, name="Shelf", interval_days=30, next_due=due)
    assert run_reminder_sweep(now=now, source_keys={"stocktake.scheduled"}) == {
        "skipped": 1, "failed": 0, "dispatched": 0,
    }
    schedule.refresh_from_db()
    assert schedule.next_due == due + timedelta(days=30)
    assert ReminderSchedule.objects.get(makerspace=space, subject=f"{schedule.pk}:{due}").state == "completed"
    assert AuditLog.objects.get(makerspace=space, action="stocktake.schedule_skipped").meta["reason"] == (
        "stocktake_sessions_monthly_quota_reached"
    )
    assert not StocktakeSession.objects.filter(makerspace=space).exists()

    space.resource_limit_overrides = {"stocktake_sessions_monthly": 1}
    space.save(update_fields=["resource_limit_overrides"])
    assert run_reminder_sweep(now=local_day_bounds(space, schedule.next_due)[0],
                              source_keys={"stocktake.scheduled"})["dispatched"] == 1
    assert StocktakeSession.objects.filter(makerspace=space).count() == 1


@pytest.fixture
def membership_world():
    space = enable(make_space("fxn-membership"), modules=("member_accounts", "membership"),
                   features=("membership.volunteer_credit", "membership.renewal_desk"))
    manager = make_member("fxn-membership-manager", space)
    member = make_member("fxn-membership-member", space, membership_role="member", role="requester")
    return space, authenticated_client(manager), MakerspaceMembership.objects.get(makerspace=space, user=member)


def response_pair(response):
    return response.status_code, response.data.get("code") if response.data is not None else None


@pytest.mark.parametrize("route", ["admin-volunteer-hours", "admin-volunteer-credits"])
def test_p07_non_ascii_member_id_is_a_typed_400(membership_world, route):
    space, client, _ = membership_world
    url = reverse(route, kwargs={"makerspace_id": space.pk})
    for invalid in ("\u00b2", "9" * 5000):
        assert response_pair(client.get(f"{url}?{urlencode({'member_id': invalid})}")) == (400, "invalid_member_id")


def test_p07_saved_view_rejects_non_ascii_event_id(membership_world):
    from apps.operations.models_saved_views import SavedView

    space, client, _ = membership_world
    enable(space, modules=("events",), features=("events.saved_views",))
    url = reverse("admin-saved-views", kwargs={"makerspace_id": space.pk})
    response = client.post(url, {"name": "Guest list", "entity": "event_guests",
                                 "state": {"event": "\u00b2"}}, format="json")
    assert response.status_code == 400
    assert response.data["state"].code == "invalid"
    assert not SavedView.objects.filter(makerspace=space).exists()


def test_p08_volunteer_log_replays_without_extra_minutes_or_money(membership_world):
    from apps.makerspaces.models import CommunityPolicy, VolunteerCredit, VolunteerHourEntry

    space, client, membership = membership_world
    CommunityPolicy.objects.create(makerspace=space, volunteer_minutes_per_credit=60,
                                   volunteer_credit_kind="discount", volunteer_credit_amount=5)
    url = reverse("admin-volunteer-hours", kwargs={"makerspace_id": space.pk})
    body = {"member_id": membership.user_id, "minutes": 60,
            "worked_on": to_local(space, timezone.now()).date().isoformat(), "description": "Front desk"}
    headers = {"HTTP_IDEMPOTENCY_KEY": "fxn-volunteer-retry"}
    first = client.post(url, body, format="json", **headers)
    retry = client.post(url, body, format="json", **headers)
    conflict = client.post(url, {**body, "minutes": 120}, format="json", **headers)
    assert response_pair(first) == (201, None)
    assert response_pair(retry) == (200, None)
    assert first.data == retry.data
    assert response_pair(conflict) == (409, "idempotency_key_reused")
    entry = VolunteerHourEntry.objects.get(makerspace=space, member_id=membership.user_id)
    assert (entry.pk, entry.minutes, entry.status) == (first.data["id"], 60, "approved")
    credit = VolunteerCredit.objects.get(makerspace=space, member_id=membership.user_id)
    assert (credit.minutes_converted, credit.amount) == (60, Decimal("5"))
    assert AuditLog.objects.filter(makerspace=space, action="membership.volunteer_hours_logged").count() == 1


def term_for(membership, now, *, ends_at=None, price=Decimal("250"), currency="inr"):
    plan = MembershipPlan.objects.create(makerspace=membership.makerspace, name="Monthly", interval="monthly",
                                         amount=250, currency="inr")
    return MembershipTerm.objects.create(membership=membership, plan=plan, starts_at=now - timedelta(days=20),
                                         ends_at=ends_at or now + timedelta(days=10), price=price, currency=currency)


def test_p10_extend_by_days_replays_original_end_after_a_later_extension(membership_world):
    space, client, membership = membership_world
    term = term_for(membership, timezone.now())
    before = term.ends_at
    url = reverse("admin-membership-extend", kwargs={"pk": membership.pk})
    headers = {"HTTP_IDEMPOTENCY_KEY": "fxn-extend-retry"}
    body = {"days": 30, "reason": "Desk extension"}
    first = client.post(url, body, format="json", **headers)
    other = client.post(url, {**body, "days": 1}, format="json", HTTP_IDEMPOTENCY_KEY="fxn-extend-later")
    retry = client.post(url, body, format="json", **headers)
    conflict = client.post(url, {**body, "days": 15}, format="json", **headers)
    assert [response_pair(response) for response in (first, other, retry, conflict)] == [
        (200, None), (200, None), (200, None), (409, "idempotency_key_reused"),
    ]
    assert retry.data == first.data
    term.refresh_from_db()
    assert term.ends_at == before + timedelta(days=31)
    assert AuditLog.objects.filter(makerspace=space, action="membership.extended").count() == 2


@pytest.mark.parametrize("extension", ["csv", "xlsx"])
def test_p11_report_signature_includes_attachment_and_no_store(monkeypatch, extension):
    from apps.operations import report_delivery_storage as storage

    signer = Mock()
    monkeypatch.setattr(storage.storage, "_public_client", lambda: signer)
    today = timezone.now().date()
    storage.signed_download_url(f"reports/17/most-lent/opaque.{extension}", today)
    params = signer.generate_presigned_url.call_args.kwargs["Params"]
    assert params["ResponseContentDisposition"] == f'attachment; filename="most-lent-{today:%Y%m%d}.{extension}"'
    assert params["ResponseCacheControl"] == "private, no-store"


def test_p12_retention_sweeps_inactive_schedules_and_retries_deleted_schedule_files(
    monkeypatch, django_capture_on_commit_callbacks,
):
    from apps.operations import report_delivery_retention, report_schedule_services as services
    from apps.operations.models import ReportFileCleanup

    now = timezone.now() + timedelta(seconds=1)
    space = enable(make_space("fxn-report-cleanup"), modules=("reports", "request_workflow"), features=("loans.enabled",))
    manager = make_member("fxn-report-cleanup-manager", space)
    paused = schedule_for(space, now, manager, is_active=False)
    removed = schedule_for(space, now, manager, is_active=False)
    old_key = f"reports/{space.pk}/most-lent/expired.csv"
    deleted_key = f"reports/{space.pk}/most-lent/deleted.csv"
    delivery = ReportDelivery.objects.create(schedule=paused, object_key=old_key, status="sent",
                                             expires_at=now - timedelta(hours=1))
    ReportDelivery.objects.create(schedule=removed, object_key=deleted_key, status="sent",
                                  expires_at=now + timedelta(hours=1))
    delete = Mock(side_effect=lambda key: key == old_key)
    monkeypatch.setattr(services, "delete_report_object", delete)
    monkeypatch.setattr(report_delivery_retention, "delete_report_object", delete)

    with django_capture_on_commit_callbacks(execute=True):
        response = authenticated_client(manager).delete(reverse("report-schedule-detail", args=[removed.pk]))
    assert response_pair(response) == (204, None)
    assert not ReportSchedule.objects.filter(pk=removed.pk).exists()
    delete.assert_called_once_with(deleted_key)
    receipt = ReportFileCleanup.objects.get(object_key=deleted_key)
    assert receipt.next_attempt_at > now
    space.enabled_modules.remove("reports")
    space.save(update_fields=["enabled_modules"])
    services.run_report_schedules(now=now)
    delivery.refresh_from_db()
    assert delivery.object_key == ""
    failure = AuditLog.objects.get(makerspace=space, action="report_schedule.file_cleanup_failed")
    assert failure.meta == {"error_code": "storage_unavailable"}

    delete.side_effect = None
    delete.return_value = True
    services.run_report_schedules(now=receipt.next_attempt_at)
    delete.assert_called_with(deleted_key)
    assert not ReportFileCleanup.objects.filter(object_key=deleted_key).exists()
    assert AuditLog.objects.filter(makerspace=space, action="report_schedule.file_removed").count() == 2


def test_p13_warranty_sweep_notifies_only_active_equipment(monkeypatch):
    from apps.inventory.models import InventoryAsset
    from apps.machines.models import Machine, MachineType
    from apps.operations import notice_wiring, notice_wiring_sweeps
    from apps.warranty.models import Warranty

    space = enable(make_space("fxn-warranty"), modules=("machines",),
                   features=("loans.enabled", "inventory.warranty", "machines.warranty"))
    now = timezone.now()
    expires = to_local(space, now).date() + timedelta(days=3)
    product = make_product(space)
    active = None
    for status in ("retired", "lost", "available"):
        asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag=status, status=status)
        warranty = Warranty.objects.create(makerspace=space, asset=asset, warranty_expires_on=expires)
        if status == "available":
            active = warranty
    machine_type = MachineType.objects.create(makerspace=space, name="Mill", slug="mill")
    machine = Machine.objects.create(makerspace=space, machine_type=machine_type, name="Old mill", is_active=False)
    Warranty.objects.create(makerspace=space, machine=machine, warranty_expires_on=expires)
    notify = Mock()
    monkeypatch.setattr(notice_wiring, "notify_warranty_expiring", notify)
    assert notice_wiring_sweeps.run_warranty_notices(now=now) == {"notified": 1, "skipped": 0, "failed": 0}
    notify.assert_called_once_with(active)


def test_p15_membership_forecasts_keep_term_price_and_currency_after_plan_edit(membership_world):
    from apps.operations.reports_membership_l4_lists import build_membership_expiry_calendar
    from apps.operations.reports_membership_l4_terms import build_membership_renewals
    from apps.payments.models import Payment

    space, _, membership = membership_world
    now = timezone.now()
    term = term_for(membership, now)
    MembershipPlan.objects.filter(pk=term.plan_id).update(currency="usd", renewal_amount=Decimal("20"))
    payment = Payment.objects.create(makerspace=space, member=membership.user, created_by=membership.user,
                                     subject_type="membership_term", subject_id=term.pk, status="paid_online",
                                     amount=Decimal("20"), currency="usd")
    MembershipTerm.objects.filter(pk=term.pk).update(renewal_payment=payment)

    calendar = build_membership_expiry_calendar(space.pk, now=now)
    assert [(row["currency"], row["renewal_amount"]) for row in calendar.records if row["terms_ending"]] == [
        ("inr", Decimal("250")),
    ]
    renewals = build_membership_renewals(space.pk, now=now + timedelta(days=11))
    assert [(row["currency"], row["forecast_amount"], row["actual_amount"]) for row in renewals.records] == [
        ("inr", Decimal("250"), Decimal("0")), ("usd", Decimal("0"), Decimal("20")),
    ]


@pytest.mark.parametrize("state", ["read_only", "suspended"])
def test_sf60_evidence_retention_runs_in_read_only_and_suspended_spaces(settings, monkeypatch, state):
    from apps.backup.models import DeploymentRecoveryState
    from apps.evidence import abandoned_upload_cleanup, services_retention, storage
    from apps.evidence.models import (EvidenceAbandonedUploadReceipt, EvidenceObjectRetentionState,
                                      EvidencePhoto, EvidenceRetentionPolicy)

    settings.EVIDENCE_OBJECT_EXPIRY_ENABLED = True
    settings.EVIDENCE_OBJECT_RETENTION_DAYS = 30
    settings.EVIDENCE_ABANDONED_UPLOAD_CLEANUP_ENABLED = True
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": "normal"})
    space = make_space(f"fxn-evidence-{state}")
    member = make_member(f"fxn-evidence-manager-{state}", space)
    now = timezone.now()
    with patch("django.utils.timezone.now", return_value=now - timedelta(days=40)):
        photo = EvidencePhoto.objects.create(makerspace=space, evidence_type="issue", uploaded_by=member,
                                             object_key=f"evidence/{space.pk}/expired.jpg", size_bytes=10)
    EvidenceRetentionPolicy.objects.create(makerspace=space, abandoned_upload_cleanup_enabled=True,
                                           abandoned_upload_retention_days=7)
    restrict(space, state, now)
    monkeypatch.setattr(storage, "object_size", lambda key: 10)
    monkeypatch.setattr(storage, "delete_object_strict", lambda key, **kwargs: "deleted")

    assert services_retention.sweep_evidence_retention(now=now)["photos_expired"] == 1
    assert EvidenceObjectRetentionState.objects.get(evidence=photo).status == "expired"
    with patch("django.utils.timezone.now", return_value=now - timedelta(days=40)):
        abandoned = EvidencePhoto.objects.create(
            makerspace=space, evidence_type="issue", uploaded_by=member,
            object_key=f"evidence/{space.pk}/abandoned.jpg", consumption_state=EvidencePhoto.ConsumptionState.UNCONSUMED,
        )
    result = abandoned_upload_cleanup.sweep_abandoned_evidence_uploads(now=now)
    assert (result["makerspaces_scanned"], result["makerspaces_skipped"], result["photos_deleted"]) == (1, 0, 1)
    assert not EvidencePhoto.objects.filter(pk=abandoned.pk).exists()
    assert EvidenceAbandonedUploadReceipt.objects.filter(source_makerspace_id_snapshot=space.pk,
                                                         evidence_id_snapshot=abandoned.pk).exists()
