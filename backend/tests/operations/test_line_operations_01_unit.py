"""Database-free regressions for the operations implementation lane."""
import json
import logging
import os
import tempfile
import time
from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from django.test import override_settings
from openpyxl import load_workbook
from rest_framework.exceptions import ValidationError


class SchedulerTests(TestCase):
    def test_counted_failure_uses_retryable_type(self):
        from apps.operations.cloud_jobs import bounded, contracts, outcomes

        context = contracts.ChunkContext(time.monotonic() + 10, Mock(), {}, None, 1)
        with self.assertRaises(outcomes.TaskReportedFailure):
            bounded.invoke(context, lambda: {"failed": 1})

    def test_reconcile_hook_required(self):
        from apps.operations.cloud_jobs import catalog, outcomes

        task = catalog.PeriodicTask("test-send", "not.loaded", 1, idempotent=False)
        with patch.object(catalog, "all_declarations", return_value=(task,)):
            errors = outcomes.check_reconcile_hooks(None)
        self.assertEqual([error.id for error in errors], ["operations.E006"])

    def test_disabled_task_never_takes_a_guard(self):
        from apps.operations.cloud_jobs import catalog, tick_service

        task = catalog.PeriodicTask("disabled", "not.loaded", 1, free_policy="disabled_in_free_profile", heavy=True)
        with patch.object(tick_service, "task_guard") as guard:
            self.assertEqual(tick_service._attempt(task, time.monotonic() + 10),
                             ("deferred", "disabled_in_free_profile"))
        guard.assert_not_called()

    def test_empty_query_and_malformed_csv_are_classified(self):
        from apps.accounts.models import User
        from apps.operations.cloud_jobs import admission

        self.assertEqual(admission._query_bytes(User.objects.filter(pk__in=[])), 0)
        with tempfile.TemporaryDirectory() as directory, override_settings(SPACEWORKS_DEPLOYMENT_PROFILE="free"):
            path = Path(directory) / "rows.csv"
            # A long cell is valid since the reader takes the portable limit (test_csv_cell_limits).
            for payload in (b"column\r\n\xff", b'column\r\n"never closed'):
                with self.subTest(size=len(payload)):
                    path.write_bytes(payload)
                    with self.assertRaisesRegex(admission.FreeJobTooLarge, "invalid CSV"):
                        admission.assert_archive(directory)

    def test_tick_exception_returns_stable_error_and_logs_type(self):
        from apps.operations.cloud_jobs import tick_views

        with self.assertLogs(tick_views.logger, logging.ERROR) as captured:
            response = tick_views.FreeTickView().handle_exception(RuntimeError("private payload"))
        self.assertEqual((response.status_code, response.data["code"]), (503, "tick_unavailable"))
        self.assertEqual(captured.records[0].error_type, "RuntimeError")
        self.assertNotIn("private payload", str(response.data))

    def test_reminder_phase_failure_saves_progress_and_later_phase_runs(self):
        from apps.operations import reminder_registry, reminder_sweeper
        from apps.operations.cloud_jobs import contracts, reminders

        cursor = Mock()
        context = contracts.ChunkContext(time.monotonic() + 15, Mock(), {}, None, 1, persist_checkpoint=cursor)
        sources = [SimpleNamespace(key=key) for key in ("bad", "good")]

        def sweep(*, limit, source_keys, **_more):
            if source_keys == ("bad",):
                raise RuntimeError("broken phase")
            return {"failed": 0}

        with patch.object(reminder_registry, "registered_sources", return_value=sources), \
             patch.object(reminder_sweeper, "run_reminder_sweep", side_effect=sweep) as run, \
             patch("apps.notifications.retention.run_notification_retention"), \
             patch("apps.integrations.broadcasts_worker.resume_broadcasts"):
            for _ in range(2):
                result = reminders.chunk(context)
                self.assertTrue(result.complete)
                self.assertTrue(result.failed)
                context = replace(context, checkpoint=result.checkpoint)
        self.assertEqual([call.kwargs["source_keys"] for call in run.call_args_list],
                         [("bad",), ("good",), ("bad",), ("good",)])
        self.assertEqual(cursor.call_count, 8)

    def test_failed_discovery_does_not_stop_next_source(self):
        from apps.operations import reminder_sweeper as sweeper

        space = SimpleNamespace(pk=1, timezone="UTC")
        tenant_rows = Mock()
        tenant_rows.order_by.return_value = (space,)
        failed = SimpleNamespace(key="bad", discover=Mock(side_effect=ValueError("bad source")))
        good = SimpleNamespace(key="good", discover=Mock(return_value=()), hands_over_in_claim=True,
                               waits_for_quiet_hours=False)
        with patch.object(sweeper.reminder_registry, "registered_sources", return_value=(failed, good)), \
             patch.object(sweeper.handover, "close_if_settled"), \
             patch.object(sweeper.transaction, "get_connection", return_value=SimpleNamespace(in_atomic_block=False)), \
             patch.object(sweeper.transaction, "get_autocommit", return_value=True), \
             patch.object(sweeper.rbac, "scope_for_scheduled_work", return_value=tenant_rows), \
             patch.object(sweeper, "fanout_tenant_write", return_value=nullcontext(True)), \
             patch.object(sweeper, "_source_enabled", return_value=True), \
             patch.object(sweeper, "_current_tenant", return_value=space), \
             patch.object(sweeper.handover, "due_ids", return_value=()) as due:
            counts = sweeper.run_reminder_sweep(source_keys=("bad", "good"), tz_resolver=lambda _: "UTC")
        self.assertEqual(counts, {"dispatched": 0, "skipped": 0, "failed": 1})
        self.assertIs(due.call_args.args[1], good)


class ReportTests(TestCase):
    def test_export_sanitizes_after_control_cleanup_and_labels_local_time(self):
        from apps.operations.report_exports import xlsx_bytes
        from apps.operations.report_exports_provenance import build_provenance

        stamp = datetime(2026, 7, 1, tzinfo=UTC)
        provenance = build_provenance("test", version=1, makerspace_id=1, generated_by="test",
                                      timezone_name="Asia/Kolkata", now=stamp)
        payload = xlsx_bytes([("\x00=1\x1f", stamp)], provenance=provenance)
        workbook = load_workbook(BytesIO(payload), read_only=True)
        try:
            values = list(workbook["Report"].values)
            self.assertEqual(values, [("'=1", datetime(2026, 7, 1, 5, 30))])
            self.assertEqual(dict(workbook["Provenance"].values)["timezone"], "Asia/Kolkata")
        finally:
            workbook.close()

    def test_feedback_snapshot_parser_handles_corrupt_values(self):
        from apps.operations.reports_event_quality import parse_feedback_snapshot

        self.assertEqual(parse_feedback_snapshot(""), {})
        self.assertEqual(parse_feedback_snapshot('{"answers":[]}'), {"answers": []})

    def test_oversized_windows_have_exact_api_code(self):
        from apps.operations.report_request_contract import validate_report_dates
        from apps.operations.views_report_helpers import date_range_from_dates

        with self.assertRaises(ValidationError) as error:
            date_range_from_dates(date(2000, 1, 1), date(9999, 12, 31))
        self.assertEqual((error.exception.status_code, error.exception.detail["code"]), (400, "report_window_too_wide"))
        with self.assertRaises(ValidationError) as error:
            validate_report_dates(date(2025, 1, 1), date(2026, 2, 5), "booking-occupancy")
        self.assertEqual((error.exception.status_code, error.exception.detail["code"]), (400, "report_window_too_wide"))

    def test_deployment_funnel_allows_no_subject_only(self):
        from rest_framework.exceptions import PermissionDenied
        from apps.operations.report_registry import REPORT_REGISTRY
        from apps.operations.reports import _authorize_subject

        definition = REPORT_REGISTRY["join-funnel"]
        self.assertIsNone(_authorize_subject(None, None, definition, {}))
        with self.assertRaises(PermissionDenied) as denied:
            _authorize_subject(None, None, definition, {"subject_kind": "event", "subject_id": 1})
        self.assertEqual((denied.exception.status_code, denied.exception.get_codes()), (403, "permission_denied"))

    def test_registry_forwards_actors_for_named_member_and_money_reports(self):
        # What the builders actually return is proved row by row in test_b10_unit_scope_postgres.
        from apps.operations.report_member_scope import SCOPED_MEMBER_REPORT_KEYS, SCOPED_MONEY_REPORT_KEYS
        from apps.operations.report_registry import REPORT_DEFINITIONS

        for definition in REPORT_DEFINITIONS:
            kind = ("members" if definition.key in SCOPED_MEMBER_REPORT_KEYS else
                    "money" if definition.key in SCOPED_MONEY_REPORT_KEYS else None)
            if kind is not None:
                with self.subTest(report=definition.key):
                    self.assertEqual(definition.scope_kind, kind)
                    self.assertTrue(definition.passes_actor)

    def test_contact_reports_are_identity_bearing(self):
        from apps.operations.report_registry import REPORT_REGISTRY

        for key in ("event-registrations", "event-orders", "booking-reservations"):
            with self.subTest(report=key):
                self.assertTrue(REPORT_REGISTRY[key].identity_bearing)

    def test_receipts_payments_includes_pre_window_money_in_opening(self):
        from apps.operations import reports_bookkeeping_fy as fy
        from apps.operations.views_report_helpers import date_range_from_dates

        space = SimpleNamespace(pk=1, timezone="Asia/Kolkata", financial_year_start_month=4)
        rows = [
            SimpleNamespace(at=datetime(2026, 4, 10, tzinfo=UTC), column="income",
                            currency="usd", account="cash", amount=Decimal("500")),
            SimpleNamespace(at=datetime(2026, 6, 30, 19, 30, tzinfo=UTC), column="income",
                            currency="usd", account="cash", amount=Decimal("200")),
        ]
        opening = SimpleNamespace(currency="usd", cash_amount=Decimal("1000"), bank_amount=Decimal("0"))
        with patch.object(fy, "_spaces", return_value=[space]), \
             patch.object(fy, "money_rows", return_value=rows), \
             patch.object(fy, "payer_user_ids", return_value=None), \
             patch("apps.payments.ledger_entries.opening_balances", return_value=[opening]), \
             patch.object(fy, "fy_start", return_value=date(2026, 4, 1)):
            result = fy.build_receipts_payments(
                space.pk, date_range=date_range_from_dates(date(2026, 7, 1), date(2026, 9, 30)),
            )
        cash = next(row for row in result.records if row["account"] == "cash")
        self.assertEqual((cash["opening"], cash["receipts"], cash["closing"]), (1500, 200, 1700))


class AdminAndLiveTests(TestCase):
    def test_showcase_credentials_are_exclusive_and_owner_only(self):
        from django.core.management.base import CommandError
        from apps.operations.management.commands.seed_showcase import Command

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "credentials.txt"
            Command()._write_credentials(path, "example-password")
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(CommandError):
                Command()._write_credentials(path, "different-password")
            self.assertIn("example-password", path.read_text(encoding="utf-8"))

    def test_overview_cache_stores_through_lock(self):
        from apps.operations import platform_overview_cache as overview

        window = Mock()
        window.cache_part.return_value = "test"
        cache = Mock()
        with patch.object(overview, "cache", cache), \
             patch("apps.operations.platform_overview.build_platform_overview", return_value={"status": "ready"}):
            overview.compute_and_store(window, False)
        self.assertEqual([call[0] for call in cache.mock_calls], ["set", "delete"])

    def test_tick_of_redis_publish_cooldown_avoids_second_connection(self):
        from apps.operations import live

        with patch.object(live, "_publish_retry", ("", 0)), \
             patch.object(live, "live_redis_url", return_value="redis://unit.invalid"), \
             patch("redis.Redis.from_url", side_effect=TimeoutError) as client:
            self.assertFalse(live.publish("one", "message"))
            self.assertFalse(live.publish("two", "message"))
        client.assert_called_once()

    def test_live_redactor_drops_ids_after_scope_refresh(self):
        from apps.operations import live, live_scope
        from apps.audit import areas

        actor = SimpleNamespace(pk=5)
        channel = live.makerspace_channel(7)
        payload = json.dumps({"actor_id": 6, "target_id": "3", "kind": "payment.paid"})
        with patch.object(live_scope.rbac, "_is_superadmin", return_value=False), \
             patch.object(live_scope, "stream_areas", side_effect=[{areas.PLATFORM}, set()]), \
             patch.object(live_scope.time, "monotonic", side_effect=[100, 100 + live_scope.SCOPE_REFRESH_SECONDS]):
            redact = live_scope.redactor_for(actor)
            self.assertEqual(redact(channel, payload), payload)
            self.assertEqual(json.loads(redact(channel, payload))["target_id"], "")

    def test_raw_notifications_do_not_query_previous_value(self):
        from django.db.models.signals import pre_save
        from apps.maintenance.models import WorkOrder
        from apps.operations import notice_wiring_signals as signals

        signals.register()
        with patch.object(signals, "_previous") as previous:
            pre_save.send(sender=WorkOrder, instance=WorkOrder(pk=100), raw=True)
        previous.assert_not_called()

    def test_print_unknown_fields_use_the_message_catalogue(self):
        from apps.operations import printable_serializers

        with patch.object(printable_serializers, "gettext", return_value="translated") as translate:
            with self.assertRaises(ValidationError) as error:
                printable_serializers.PrintInputSerializer().to_internal_value({"extra": "ignored"})
        translate.assert_called_once_with("Unexpected field.")
        self.assertEqual(error.exception.detail["extra"], "translated")



    def test_operator_refusal_logs_only_error_class(self):
        from django.core.management.base import CommandError
        from apps.operations.management.commands import reconcile_cloud_outbox as command

        with patch("django.contrib.auth.get_user_model") as model, \
             patch("apps.operations.cloud_quotas.operator.require_operator", side_effect=ValueError("private input")), \
             self.assertLogs(command.logger, "WARNING") as captured:
            model.return_value.objects.get.return_value = Mock()
            with self.assertRaises(CommandError) as refused:
                command.Command().handle(operator_id=1)
        self.assertNotIn("private input", str(refused.exception))
        self.assertEqual(captured.records[0].error_type, "ValueError")
        self.assertEqual(captured.records[0].command, "reconcile_cloud_outbox")

    def test_attention_counter_failure_keeps_other_items_and_logs_type(self):
        from apps.operations import dashboard_attention as dashboard
        from apps.operations import dashboard_attention_wiring as wiring

        base = [{"key": "queued", "count": 1}]
        with patch.object(dashboard, "AREAS", (("machines", lambda *_: base),)), \
             patch.object(wiring, "EXTRAS", {"machines": Mock(side_effect=ValueError("private detail"))}), \
             self.assertLogs(dashboard.logger, "ERROR") as captured:
            result = dashboard.build_attention(Mock(), SimpleNamespace(pk=1))
        self.assertEqual(result["areas"][0]["items"], base)
        self.assertEqual(result["errors"], ["machines"])
        self.assertIsNone(captured.records[0].exc_info)
        self.assertEqual(captured.records[0].error_type, "ValueError")

    @override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
    def test_dashboard_reuses_usage_snapshot_on_repeat_read(self):
        from django.core.cache import cache
        from apps.operations import platform_dashboard as dashboard

        space = SimpleNamespace(pk=1, name="Test", slug="test", updated_at="version1")
        cache.clear()
        try:
            with patch.object(dashboard, "module_enabled", return_value=True), \
                 patch.object(dashboard, "usage_snapshots", return_value={1: {
                     "resources": [{"key": "machines", "used": 3}],
                 }}) as snapshot:
                first = dashboard._usage_block([space])
                second = dashboard._usage_block([space])
            self.assertEqual(first, second)
            self.assertEqual(second[0], {"machines": 3})
            snapshot.assert_called_once_with([space])
        finally:
            cache.clear()

    def test_insights_operation_has_a_summary(self):
        from apps.operations.platform_insights import PlatformInsightsView

        annotation = PlatformInsightsView.get.kwargs["schema"]
        schema = annotation()
        schema.view = Mock(kwargs={})
        schema.view.determine_version.return_value = None, None
        self.assertTrue(schema.get_summary())

    def test_related_facts_withholds_subject_and_filters_counts(self):
        from apps.operations import related_facts_sections as facts

        space = SimpleNamespace(pk=1)
        rows = Mock()
        scoped = rows.filter.return_value
        scoped.count.return_value = 2
        scoped.order_by.return_value.values.return_value.distinct.return_value.count.return_value = 1
        with patch.object(facts, "presence_available", return_value=True), \
             patch.object(facts, "_presence_overlapping", return_value=rows), \
             patch.object(facts, "allowed_user_ids", return_value={10}):
            result = facts.presence_section(Mock(), space, None, None, person_id=99)
        self.assertEqual(result["subject_person_presence"], "withheld")
        self.assertEqual(result["sessions_overlapping"], 2)
        self.assertEqual(result["distinct_people"], 1)
        rows.filter.assert_called_once_with(account_id__in={10})

    def test_report_url_or_export_identity_gate_returns_exact_code(self):
        from apps.operations.report_registry import REPORT_REGISTRY
        from apps.operations.report_subjects import require_report_action
        from rest_framework.exceptions import PermissionDenied

        with patch("apps.operations.report_subjects.report_action_allowed", return_value=True), \
             patch("apps.accounts.pii_presentation.pii_visible", return_value=False):
            with self.assertRaises(PermissionDenied) as error:
                require_report_action(Mock(), REPORT_REGISTRY["event-registrations"], 7)
        self.assertEqual(error.exception.status_code, 403)
        self.assertEqual(error.exception.detail["code"], "pii_access_required")



    def test_report_notice_eligibility_resolves_only_its_own_recipient(self):
        from apps.operations import notifications_p2_reports as notices

        schedule = SimpleNamespace(report_key="most-lent", is_active=True)
        delivery = SimpleNamespace(schedule=schedule, object_key="ready",
                                   expires_at=datetime(2099, 1, 1, tzinfo=UTC))
        envelope = SimpleNamespace(event="scheduled_report", revision="r", recipient_id=14)
        with patch.object(notices, "load", return_value=delivery), \
             patch.object(notices, "source_revision", return_value="r"), \
             patch.object(notices, "recipients", return_value=iter([SimpleNamespace(pk=14)])) as resolve, \
             patch("apps.operations.report_schedule_services._skip_reason", return_value=""):
            self.assertTrue(notices.eligible(envelope))
        resolve.assert_called_once_with(schedule, notices.REPORT_REGISTRY["most-lent"], user_id=14)

    def test_pdf_uses_translation_for_title_record_and_page(self):
        from apps.operations import report_pdf

        with patch.object(report_pdf, "gettext", side_effect=lambda value: value) as translate:
            payload = report_pdf.render_pdf([("name",), ("first",)], provenance={}, title="Test report")
        self.assertTrue(payload.startswith(b"%PDF"))
        self.assertEqual([call.args[0] for call in translate.call_args_list if call.args[0] != "Money"
                          and call.args[0] != "Spending"], ["Test report", "Record {index}", "Page {page}"])



    def test_resume_failure_has_no_handoff_success_audit(self):
        from contextlib import contextmanager
        from django.core.management.base import CommandError
        from apps.operations.management.commands.resume_cloud_storage import Command

        @contextmanager
        def capture(*_args):
            yield
            raise RuntimeError("resume failed")

        receipt = SimpleNamespace(role="private", pause_owner="owner", destination_identity="verified", pk=13)
        contracts = {"private": SimpleNamespace(identity=SimpleNamespace(fingerprint="verified"))}
        with patch("django.contrib.auth.get_user_model"), \
             patch("apps.operations.cloud_quotas.operator.require_operator", return_value=Mock()), \
             patch("apps.operations.models.CloudStorageMigrationReceipt.objects.get", return_value=receipt), \
             patch("apps.storage_capabilities.runtime.configured_contracts", return_value=contracts), \
             patch("apps.backup.operation_lock.deployment_operation_lock", return_value=nullcontext(Mock())), \
             patch("apps.backup.cloud_continuity.operation_guard", return_value=nullcontext()), \
             patch("apps.backup.managed.capture.capture_pause", side_effect=capture), \
             patch("apps.operations.storage_qualification.verify_bindings"), \
             patch("apps.audit.services.record") as record:
            with self.assertRaises(CommandError):
                Command().handle(operator_id=1, receipt_id=13, pause_owner="owner")
        record.assert_not_called()

