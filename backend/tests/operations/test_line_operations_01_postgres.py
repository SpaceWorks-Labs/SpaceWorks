"""PostgreSQL regressions for the operations implementation lane."""
from datetime import date, timedelta
from unittest.mock import Mock

import pytest
from django.contrib.admin.sites import AdminSite
from django.core.management.base import CommandError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.operations import legal_pages, report_schedule_services
from apps.operations.cloud_jobs import bounded, contracts, full_progress, journal, tick_service
from apps.operations.cloud_jobs.catalog import PeriodicTask
from apps.operations.models import ReportDelivery, ReportSchedule
from tests.return_helpers import make_member, make_product, make_space, make_user


@pytest.mark.django_db(transaction=True)
def test_free_tick_retries_counted_failure_without_claiming_disabled_task(monkeypatch, settings):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "free"
    task = PeriodicTask("failing-sweep", "not.loaded", 1, critical=True, heavy=True)
    disabled = PeriodicTask("disabled-backup", "not.loaded", 1440, critical=True, heavy=True,
                            free_policy="disabled_in_free_profile")
    sweep = Mock(side_effect=[{"failed": 1}, {"failed": 0}])
    monkeypatch.setattr(contracts, "_admission", lambda: None)
    monkeypatch.setattr(tick_service, "periodic_catalog", lambda: (disabled, task))
    monkeypatch.setitem(contracts._chunks, task.key, lambda ctx: bounded.invoke(ctx, sweep))

    initial, status = tick_service.run_tick()
    assert status == 503 and initial["reasons"] == {"domain_job_failed": 1}
    state = journal.model("CloudTaskState").objects.get(key=task.key)
    assert state.status == "failed" and state.failure_code == "domain_job_failed"
    assert state.next_due_at > state.last_attempt_at
    journal.model("CloudTaskState").objects.filter(pk=state.pk).update(next_due_at=timezone.now())
    final, status = tick_service.run_tick()
    assert status == 200 and final["completed"] == 1
    assert sweep.call_count == 2
    assert not AuditLog.objects.filter(action="cloud.task_started", meta__task_key=disabled.key).exists()


@pytest.mark.django_db(transaction=True)
def test_full_worker_can_claim_next_attempt_after_reported_failure(monkeypatch, settings):
    from apps.operations.cloud_jobs import catalog, outcomes

    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    settings.SPACEWORKS_DEPLOYMENT_MODE = "managed"
    task = PeriodicTask("full-retry", "not.loaded", 1)
    monkeypatch.setattr(catalog, "periodic_catalog", lambda: (task,))
    monkeypatch.setattr(contracts, "_admission", lambda: None)
    with pytest.raises(outcomes.TaskReportedFailure):
        full_progress.invoke(task.path, lambda: {"failed": 1})
    row = journal.model("CloudTaskState").objects.get(key=task.key)
    assert row.status == "failed" and row.failure_code == "domain_job_failed"
    assert full_progress.invoke(task.path, lambda: {"failed": 0}) == {"failed": 0}
    row.refresh_from_db()
    assert row.status == "completed" and row.generation == 2


@pytest.mark.django_db
def test_prepare_uses_one_read_for_existing_tasks():
    tasks = [PeriodicTask(f"existing-{i}", "not.loaded", 5) for i in range(12)]
    journal.prepare(tasks)
    with CaptureQueriesContext(connection) as queries:
        rows = journal.prepare(tasks)
    assert set(rows) == {task.key for task in tasks}
    assert len(queries) == 1


@pytest.mark.django_db
def test_beat_dispatch_refusal_keeps_original_due_time(monkeypatch, settings):
    from apps.operations.cloud_jobs import beat, diagnostics
    from apps.operations.models_scheduling import PeriodicTaskRun

    task = PeriodicTask("beat-dispatch-retry", "not.loaded", 1)
    original = timezone.now() - timedelta(hours=1)
    run = PeriodicTaskRun.objects.create(name=task.key, last_run_at=original)
    job = Mock()
    job.apply_async.side_effect = [RuntimeError("broker down"), None]
    monkeypatch.setattr(PeriodicTask, "resolve", lambda self: job)
    monkeypatch.setattr(beat, "periodic_catalog", lambda: (task,))
    monkeypatch.setattr(diagnostics, "scheduler_heartbeat", Mock())
    settings.CELERY_BEAT_SCHEDULE = {}
    scheduler = object.__new__(beat.DatabaseScheduler)
    scheduler.app = None
    scheduler._leader_context = Mock()
    scheduler._leader = Mock()
    with pytest.raises(RuntimeError, match="broker down"):
        scheduler.tick()
    run.refresh_from_db()
    assert (run.last_run_at, run.last_error) == (original, "DispatchFailure")
    scheduler.tick()
    run.refresh_from_db()
    assert run.last_run_at > original and run.last_error == ""
    assert job.apply_async.call_count == 2


@pytest.mark.django_db
def test_admin_stocktake_noninteger_id_redirects():
    from apps.operations.admin import StocktakeSessionAdmin
    from apps.operations.models import StocktakeSession
    from django.test import RequestFactory

    platform = make_user("line-stocktake-root", account_kind="platform", role=User.Role.SUPERADMIN, is_staff=True)
    request = RequestFactory().get("/control/operations/stocktakesession/abc/count/")
    request.user = platform
    model_admin = StocktakeSessionAdmin(StocktakeSession, AdminSite())
    model_admin.message_user = Mock()
    response = model_admin.count_line_view(request, "abc")
    assert response.status_code == 302
    model_admin.message_user.assert_called_once()


@pytest.mark.django_db
def test_accountability_truncates_restrictions_and_orders_ties():
    from apps.operations.accountability import accountability_data
    from tests.test_accountability_dashboard import _accountability, _request_with_item
    from apps.hardware_requests.models import RequesterAccountability

    space = make_space("line-accountability")
    actor = make_member("line-accountability-manager", space)
    product = make_product(space)
    users = [make_user(f"line-restricted-{i}", access_status=User.AccessStatus.RESTRICTED) for i in range(3)]
    for user in reversed(users):
        request, item = _request_with_item(space, product, user)
        _accountability(space, user, request, item, RequesterAccountability.IssueType.DAMAGED, 1, actor)
    report = accountability_data(space.pk, limit=2)
    assert report["truncated"]["restrictions"] is True
    assert [row["requester_id"] for row in report["restrictions"]] == [user.pk for user in users[:2]]
    assert [row["requester_id"] for row in report["repeat_offenders"]] == [user.pk for user in users[:2]]


@pytest.mark.django_db
def test_showcase_refuses_colliding_account_without_resetting_password():
    from apps.operations.management.commands._showcase_people import member_account

    existing = User.objects.create_user("ravi_kumar", email="existing@example.test", password="original-secret")
    with pytest.raises(CommandError, match="not owned by the showcase seed"):
        member_account("ravi_kumar", "Other Name", "demo-secret")
    existing.refresh_from_db()
    assert existing.check_password("original-secret")


@pytest.mark.django_db
def test_showcase_category_write_rolls_back_if_audit_fails(monkeypatch):
    from apps.operations.management.commands import _showcase_inventory as inventory
    from apps.inventory.models import Category

    space = make_space("line-category-audit")
    actor = make_member("line-category-manager", space)
    monkeypatch.setattr(inventory.audit, "record", Mock(side_effect=RuntimeError("audit failure")))
    with pytest.raises(RuntimeError, match="audit failure"):
        inventory._category(space, actor, "Roll back", "", 0)
    assert not Category.objects.filter(makerspace=space, name="Roll back").exists()


@pytest.mark.django_db
def test_space_legal_timestamp_is_page_specific_and_stale_write_keeps_branding(monkeypatch):
    from apps.makerspaces.models import Makerspace

    space = make_space("line-legal")
    stale = Makerspace.objects.get(pk=space.pk)
    Makerspace.objects.filter(pk=space.pk).update(branding_config={"unrelated": "kept"})
    monkeypatch.setattr(legal_pages, "space_pages_enabled", lambda _: True)
    legal_pages.set_space_override(stale, "privacy", "A notice")
    original = legal_pages.resolve("privacy", makerspace=stale)
    assert original["source"] == "space" and original["updated_at"] is not None
    space.refresh_from_db()
    assert space.branding_config["unrelated"] == "kept"
    space.save(update_fields=["updated_at"])
    assert legal_pages.resolve("privacy", makerspace=space)["updated_at"] == original["updated_at"]


@pytest.mark.django_db
def test_platform_search_only_returns_real_people():
    from apps.operations.platform_cross_space import platform_search

    actual = make_user("line-search-real")
    mock = make_user("line-search-import", is_tenant_dump_stub=True)
    walkin = make_user("line-search-walkin", is_walk_in=True)
    results = [hit["account_id"] for hit in platform_search("line-search") if hit["kind"] == "person"]
    assert results == [actual.pk]
    assert mock.pk not in results and walkin.pk not in results


@pytest.mark.django_db
def test_open_ended_card_report_uses_null_missing_boundary():
    from apps.operations.reports_cards import build_card_issuance
    from apps.operations.views_report_helpers import date_range_from_dates

    space = make_space("line-card-range")
    result = build_card_issuance(space.pk, date_range=date_range_from_dates(date(2026, 7, 1), None))
    assert result.meta["period_start"] is not None and result.meta["period_end"] is None


@pytest.mark.django_db
def test_interrupted_report_delivery_cannot_read_sent(monkeypatch):
    from apps.operations.report_registry import REPORT_REGISTRY

    space = make_space("line-delivery")
    actor = make_member("line-delivery-creator", space)
    schedule = ReportSchedule.objects.create(makerspace=space, report_key="most-lent", format="csv",
        cadence="daily", next_run_at=timezone.now(), created_by=actor)
    for name in ("store_report_object", "signed_download_url"):
        monkeypatch.setattr(report_schedule_services, name, Mock())
    monkeypatch.setattr(report_schedule_services, "_send", Mock(side_effect=SystemExit))
    with pytest.raises(SystemExit):
        report_schedule_services._build_and_deliver(schedule, REPORT_REGISTRY[schedule.report_key], timezone.now(), actor)
    delivery = ReportDelivery.objects.get(schedule=schedule)
    assert (delivery.status, delivery.error) == ("failed", "interrupted")
    assert not AuditLog.objects.filter(action="report_schedule.delivered", meta__delivery_id=delivery.pk).exists()



@pytest.mark.django_db
def test_cash_book_uses_the_tenant_calendar_and_journal_caps_complete_pairs():
    from datetime import UTC, datetime
    from apps.operations.reports_accounting import build_accounting_journal
    from apps.operations.reports_cash_book import build_payment_cash_book
    from apps.operations.views_report_helpers import date_range_from_dates
    from tests.operations.test_finance_reports import cash_payment

    space = make_space("line-cash-calendar")
    space.timezone = "Asia/Kolkata"
    space.save(update_fields=["timezone"])
    actor = make_member("line-cash-finance", space)
    cash_payment(space, actor, at=datetime(2026, 6, 30, 19, 30, tzinfo=UTC), amount="100.00")
    cash_payment(space, actor, at=datetime(2026, 7, 31, 21, 30, tzinfo=UTC), amount="20.00")
    window = date_range_from_dates(date(2026, 7, 1), date(2026, 7, 31))
    assert sum(row["collected_amount"] for row in build_payment_cash_book(space.pk, date_range=window).records) == 100
    records = build_accounting_journal(space.pk, limit=3).records
    assert len(records) == 2
    assert sum(row["debit"] for row in records) == sum(row["credit"] for row in records)


@pytest.mark.django_db
def test_backfill_skips_archived_spaces():
    from django.core.management import call_command
    from apps.operations.models_rollups import ReportRollupCursor

    actor = make_user("line-rollup-root", account_kind="platform", role=User.Role.SUPERADMIN,
                      is_staff=True, is_superuser=True)
    space = make_space("line-rollup-archived")
    space.archived_at = timezone.now()
    space.save(update_fields=["archived_at"])
    call_command("backfill_report_rollups", operator_id=actor.pk, makerspace=space.pk)
    assert not ReportRollupCursor.objects.filter(makerspace=space).exists()
    assert not AuditLog.objects.filter(makerspace=space, action="report.rollup_backfill_completed").exists()



@pytest.mark.django_db
def test_unit_scope_reaches_presence_reports_and_waiting_erasure_count():
    from apps.makerspaces import member_unit_assign
    from apps.makerspaces.models import MakerspaceMembership, MembershipErasureRequest
    from apps.makerspaces.models_member_units import StaffUnitScope
    from apps.operations.dashboard_attention import people
    from apps.operations.reports import report_data
    from apps.presence.models import PresenceSession
    from tests.parity_0120.o_b1.helpers import community_member, tree, units_space

    space, actor = units_space("line-presence-unit")
    south, kochi, north = tree(actor, space)
    space.enabled_modules = sorted(set(space.enabled_modules) | {"presence", "reports"})
    space.save(update_fields=["enabled_modules"])
    now = timezone.now()
    for name, unit in (("line-presence-inside", kochi), ("line-presence-outside", north)):
        member = community_member(space, name)
        member_unit_assign.assign_member_unit(actor, member, unit.pk)
        MembershipErasureRequest.objects.create(makerspace=space, membership=member)
        PresenceSession.objects.create(makerspace=space, member=member.user, account=member.user,
            membership=member, started_at=now - timedelta(minutes=1), expires_at=now + timedelta(hours=1))
    StaffUnitScope.objects.create(makerspace=space, unit=south, membership=MakerspaceMembership.staff_tracks.get(
        makerspace=space, user=actor))
    counts = {item["key"]: item["count"] for item in people(actor, space, now)}
    assert counts["erasure_requests"] == 1
    result = report_data("presence-activity", space.pk, actor=actor)
    fields, row = result["rows"]
    assert dict(zip(fields, row))["visits"] == 1



@pytest.mark.django_db
def test_cash_in_hand_does_not_subtract_post_window_handovers():
    from datetime import UTC, datetime
    from decimal import Decimal
    from apps.operations.reports_cash_in_hand import build_cash_in_hand
    from apps.operations.views_report_helpers import date_range_from_dates
    from apps.payments.cash_handover import record_cash_handover
    from tests.operations.test_finance_reports import cash_payment

    space = make_space("line-cash-in-hand")
    actor = make_member("line-cash-collector", space)
    payment = cash_payment(space, actor, at=datetime(2026, 6, 5, tzinfo=UTC), amount="100.00")
    record_cash_handover(actor=actor, space=space, collector=actor, amount=Decimal("100.00"),
                        currency=payment.currency, entry_date=date(2026, 7, 3))
    window = date_range_from_dates(date(2026, 6, 1), date(2026, 6, 30))
    row, = build_cash_in_hand(space.pk, date_range=window).records
    assert row["handed_over"] == 0 and row["cash_in_hand"] == 100


@pytest.mark.django_db
def test_ledger_sorts_captured_holder_names_before_slicing():
    from apps.operations.ledger_query_querysets import ordered_queryset
    from apps.operations.ledger_units import materialize_rows
    from tests.test_accountability_dashboard import _request_with_item

    space = make_space("line-ledger-sort")
    product = make_product(space)
    for index, label in enumerate(("Zed", "Ada", "Mina")):
        user = make_user(f"line-holder-{index}")
        request, _ = _request_with_item(space, product, user)
        request.requester_name = label
        request.save(update_fields=["requester_name"])
    page = materialize_rows(ordered_queryset(space.pk, filters={"sort": "holder"})[:2])
    assert [row["holder"] for row in page] == ["Ada", "Mina"]


@pytest.mark.django_db
def test_dashboard_outage_counts_share_the_same_time_predicate():
    from apps.bookings.models import BookableSpace
    from apps.maintenance.models import RoomOutage
    from apps.operations.dashboard_attention import bookings
    from apps.operations.dashboard_programmes import _room_outages_week

    space = make_space("line-room-outages")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"bookings"})
    space.enabled_features = sorted(set(space.enabled_features) | {"bookings.room_maintenance"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    actor = make_member("line-room-outage-manager", space)
    now = timezone.now()
    for name, return_in in (("Overdue", -1), ("Expected", 1)):
        room = BookableSpace.objects.create(makerspace=space, name=name)
        RoomOutage.objects.create(makerspace=space, room=room, expected_back_at=now + timedelta(days=return_in))
    attention = {row["key"]: row["count"] for row in bookings(actor, space, now)}
    assert attention["room_outages_week"] == _room_outages_week(space, actor, now=now) == 1

