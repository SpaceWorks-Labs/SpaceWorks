"""Database-free regressions for device and maker-file boundaries."""
from contextlib import nullcontext
from datetime import timedelta
from io import BytesIO
import struct
from sys import get_int_max_str_digits
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

from django.db import DatabaseError
from django.test import SimpleTestCase, override_settings
from django.urls import include, path
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, ValidationError

from apps.devices import (
    adapter_notifications, notifications_p2, services_adapter_admin, services_adapter_config,
    services_adapter_artifacts, services_adapter_credentials, services_adapter_history, services_adapter_label,
    services_adapter_locate, services_adapter_profile, services_adapter_recording, services_adapter_safety,
    services_adapter_webhook, services_integration_bindings, services_printer_bindings,
    services_shelf_check, services_shelf_pointer, shared_authority, telemetry_drops, views_adapter_admin_logs, views_adapter_member,
)
from apps.devices.adapters.schema import CODE
from apps.devices.authentication import _positive
from apps.devices.input_safety import decimal_query_value
from apps.devices.serializers_adapter import BindingSerializer
from apps.devices.serializers_integrations import StatusSnapshotSerializer
from apps.devices.services_adapter_core import AdapterError, check
from apps.devices.urls_7b import urlpatterns as printer_patterns
from apps.maker_formats.errors import FormatError
from apps.maker_formats.range_reader import BytesReader, S3RangeReader
from apps.maker_formats.registry import REGISTRY
from apps.maker_formats.validation import validate


urlpatterns = [path("api/v1/", include((printer_patterns, "devices")))]


class DeviceAuditTests(SimpleTestCase):
    def test_code_requires_whole_string_and_keeps_standard_diagnostic(self):
        self.assertEqual(check(CODE, "ready"), "ready")
        for value, errors in (("ready\n", ["$: not a code"]),
                              ("a" * 48 + "\n", ["$: wrong length", "$: not a code"])):
            with self.subTest(value=value), self.assertRaises(AdapterError) as raised:
                check(CODE, value)
            self.assertEqual(raised.exception.status_code, 400)
            self.assertEqual(raised.exception.detail["code"], "invalid_payload")
            self.assertEqual(raised.exception.detail["errors"], errors)

    def test_numeric_header_requires_whole_string(self):
        for label in ("key version", "timestamp"):
            self.assertEqual(_positive("123", label), 123)
            with self.subTest(label=label), self.assertRaises(AuthenticationFailed) as raised:
                _positive("123\n", label)
            self.assertEqual(raised.exception.status_code, 401)
            self.assertEqual(raised.exception.get_codes(), "authentication_failed")

    def test_time_nonce_requires_whole_string_after_admission(self):
        principal = SimpleNamespace(makerspace_id=1)
        with (patch.object(services_adapter_config, "require_adapters"),
              patch.object(services_adapter_config, "signed_read_admission", return_value=nullcontext(), autospec=True) as admit,
              patch.object(services_adapter_config, "sign") as sign,
              self.assertRaises(AdapterError) as raised):
            services_adapter_config.server_time(principal, "abcdefghijklmnop\n")
        admit.assert_called_once()
        self.assertEqual(raised.exception.status_code, 400)
        self.assertEqual(raised.exception.detail["code"], "invalid_nonce")
        self.assertNotIn("errors", raised.exception.detail)
        sign.assert_not_called()

    def test_snapshot_clamps_large_integers_without_float_conversion(self):
        serializer = StatusSnapshotSerializer(data={
            "schema_version": 1, "observed_at": 1, "state": "idle",
            "progress_percent": 10**400, "temperatures": {"nozzle": -(10**400)},
        })
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["progress_percent"], 100)
        self.assertEqual(serializer.validated_data["temperatures"]["nozzle"], -40.0)

    def test_failed_notification_cache_skips_only_optional_notice(self):
        row = SimpleNamespace(allowed=False, reason="membership_required", binding_id=uuid4())
        with (patch.object(adapter_notifications.cache, "add", side_effect=ConnectionError),
              patch.object(adapter_notifications, "notify_access_denied") as notify,
              self.assertLogs(adapter_notifications.logger, level="WARNING")):
            self.assertIsNone(adapter_notifications.on_access(row))
        notify.assert_not_called()

    def test_detection_captures_owner_before_deferred_notification(self):
        binding, owner = object(), object()
        event = SimpleNamespace(binding=binding, event_type="detection.reported")
        with (patch.object(adapter_notifications, "_job_owner", return_value=owner) as current_owner,
              patch.object(adapter_notifications, "notify_event") as queue):
            adapter_notifications.on_event(event)
        current_owner.assert_called_once_with(binding)
        queue.assert_called_once_with(event, owner)

    def test_binding_status_uses_already_loaded_row(self):
        observed = timezone.now()
        binding = SimpleNamespace(status=SimpleNamespace(state="idle", observed_at=observed, payload={"busy": False}))
        self.assertEqual(services_adapter_admin.binding_status(binding), {
            "state": "idle", "observed_at": observed, "busy": False,
        })
        self.assertIsNone(services_adapter_admin.binding_status(SimpleNamespace()))

    def test_binding_override_field_needs_only_binding_config(self):
        binding = SimpleNamespace(config={"require_area_clear": True})
        self.assertEqual(BindingSerializer().get_config(binding), {"require_area_clear": True})

    def test_notice_replay_uses_the_captured_edge(self):
        now = timezone.now()
        space, device = Mock(pk=1), Mock(pk=uuid4())
        edge = Mock(pk=uuid4(), created_at=now, device_name="Bridge")
        rows = Mock()
        rows.filter.return_value.filter.return_value.first.return_value = edge
        with (patch.object(notifications_p2, "scoped", return_value=rows),
              patch.object(notifications_p2, "fanout") as send,
              patch.object(notifications_p2, "template"), patch.object(notifications_p2, "staff_link"),
              patch.object(notifications_p2, "addressed_context")):
            notifications_p2.notify_device_state.__wrapped__(space, device, "offline", now=now, edge_id=edge.pk)
        rows.filter.return_value.filter.assert_called_once_with(pk=edge.pk)
        rows.filter.return_value.order_by.assert_not_called()
        self.assertIs(send.call_args.kwargs["row"], edge)

    def test_pin_full_match_precedes_strength_check(self):
        with (patch.object(services_adapter_credentials, "authorize_staff"),
              self.assertRaises(AdapterError) as raised):
            services_adapter_credentials.set_credential(Mock(), 1, 2, "pin", "481903\n")
        self.assertEqual(raised.exception.status_code, 400)
        self.assertEqual(raised.exception.detail["code"], "invalid_pin")

    def test_nonfinite_pose_is_refused_with_standard_error(self):
        with self.assertRaises(AdapterError) as raised:
            services_adapter_locate._valid_pose({"position": float("inf")})
        self.assertEqual(raised.exception.status_code, 400)
        self.assertEqual(raised.exception.detail["code"], "invalid_pose")

    def test_nonnumeric_pointer_target_never_queries_storage(self):
        self.assertFalse(services_adapter_locate._target_exists(1, "item", "²"))

    def test_impossible_calendar_date_is_a_typed_filter_error(self):
        value = "2026-02-30T12:00:00Z"
        cases = (lambda: services_adapter_history._when(value, "since"),
                 lambda: views_adapter_admin_logs._window(SimpleNamespace(query_params={"since": value}), None))
        for call in cases:
            with self.subTest(call=call), self.assertRaises(ValidationError) as raised:
                call()
            self.assertEqual(raised.exception.status_code, 400)
            self.assertEqual(raised.exception.get_codes(), {"since": "invalid"})

    def test_optional_decimal_filter_handles_zero_and_malformed_digits(self):
        self.assertEqual(decimal_query_value("0"), 0)
        self.assertEqual(decimal_query_value("१२"), 12)
        self.assertIsNone(decimal_query_value("²"))
        if limit := get_int_max_str_digits():
            self.assertIsNone(decimal_query_value("9" * (limit + 1)))

    def test_viewer_poll_uses_default_for_malformed_cursor(self):
        request = SimpleNamespace(user=object(), query_params={"after": "²"})
        watch_id, data = uuid4(), {"signals": [], "ice_servers": []}
        with patch.object(views_adapter_member.media, "viewer_poll", return_value=data) as poll:
            response = views_adapter_member.ViewerSignalView().get(request, watch_id)
        self.assertEqual((response.status_code, response.data), (200, data))
        poll.assert_called_once_with(request.user, watch_id, 0)

    def test_credential_list_zero_filters_instead_of_returning_everyone(self):
        with (patch.object(services_adapter_credentials, "authorize_staff"),
              patch.object(services_adapter_credentials.AdapterCredential.objects, "filter") as rows,
              patch.object(services_adapter_credentials, "narrow_user_queryset",
                           side_effect=lambda queryset, *_args: queryset) as narrowed):
            actor = Mock()
            found = services_adapter_credentials.list_credentials(actor, 1, 0)
        # The person's own unit limit is applied to the whole space's rows before the one person is picked.
        ordered = rows.return_value.select_related.return_value.order_by.return_value
        narrowed.assert_called_once_with(ordered, actor, 1, "user_id", services_adapter_credentials.SCOPE)
        filtered = rows.return_value.select_related.return_value.order_by.return_value.filter
        filtered.assert_called_once_with(user_id=0)
        self.assertIs(found, filtered.return_value)

    def test_optional_telemetry_uses_a_savepoint(self):
        binding = SimpleNamespace(makerspace_id=1, capabilities=["telemetry.history"])
        with (patch.object(services_adapter_history, "adapters_enabled", return_value=True),
              patch.object(services_adapter_history.transaction, "atomic", return_value=nullcontext()) as savepoint,
              patch.object(services_adapter_history, "_store", side_effect=RuntimeError),
              self.assertLogs(services_adapter_history.logger, level="WARNING")):
            services_adapter_history.record_status(binding, {"telemetry": {"metrics": {"speed": 1}}}, timezone.now())
        savepoint.assert_called_once_with()

    def test_drop_counter_failure_leaves_report_transaction_to_the_caller(self):
        with (patch("apps.makerspaces.models.Makerspace.objects.only"),
              patch("apps.makerspaces.local_time.to_local", return_value=timezone.now()),
              patch.object(telemetry_drops.transaction, "atomic", return_value=nullcontext()) as savepoint,
              patch("apps.devices.models.AdapterTelemetryDrop.objects.get_or_create", side_effect=DatabaseError),
              self.assertLogs(telemetry_drops.logger, level="WARNING")):
            self.assertIsNone(telemetry_drops.record_drop(1, 2))
        savepoint.assert_called_once_with()

    def test_rollup_reloads_candidates_after_acquiring_tenant_lock(self):
        with (patch.object(services_adapter_history.AdapterTelemetryPoint.objects, "filter") as query,
              patch.object(services_adapter_history.transaction, "atomic", return_value=nullcontext()),
              patch("apps.core.lock_order.lock_makerspace_rows", return_value=[], autospec=True) as lock,
              patch.object(services_adapter_history.AdapterTelemetryPoint.objects, "create") as create):
            rows = query.return_value.filter.return_value
            rows.order_by.return_value.values_list.return_value = [(7, 1)]
            rows.filter.return_value = []  # A prior sweep already consumed the candidate.
            self.assertEqual(services_adapter_history._roll(0, 60, timezone.now(), space_id=1), 0)
        self.assertEqual(list(lock.call_args.args[0]), [1])
        self.assertEqual(lock.call_args.kwargs, {"role": "write", "no_key": True, "archived_cleanup": {1}})
        rows.filter.assert_called_once_with(pk__in=[7])
        create.assert_not_called()

    def test_binding_mutation_rechecks_action_after_tenant_lock(self):
        actor = object()
        binding = SimpleNamespace(pk=uuid4(), device_id=uuid4(), makerspace_id=1)
        makerspace = SimpleNamespace(pk=1)
        for mutate in (lambda: services_adapter_admin.unbind(actor, binding),
                       lambda: services_adapter_admin.set_config(actor, binding.pk, {})):
            with (patch("apps.devices.adapter_access.scoped_binding", return_value=binding),
                  patch.object(services_adapter_admin.transaction, "atomic", return_value=nullcontext()),
                  patch.object(services_adapter_admin, "lock_tenant", return_value=makerspace, autospec=True),
                  patch.object(services_adapter_admin.Device.objects, "select_for_update"),
                  patch.object(services_adapter_admin.AdapterBinding.objects, "select_for_update") as rows,
                  patch.object(services_adapter_admin, "authorize_staff", side_effect=PermissionDenied) as authorize,
                  self.assertRaises(PermissionDenied) as raised):
                mutate()
            self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (403, "permission_denied"))
            target = rows.return_value.get.return_value
            authorize.assert_called_once_with(actor, 1, target.machine)
            target.save.assert_not_called()
            target.delete.assert_not_called()

    def test_profile_and_integration_creates_recheck_after_lock(self):
        actor, machine_type = object(), object()
        tenant = SimpleNamespace(pk=1)
        with (patch.object(services_adapter_profile, "_type", return_value=machine_type),
              patch.object(services_adapter_profile, "_covers", return_value=True),
              patch.object(services_adapter_profile, "authorize_staff", side_effect=[None, PermissionDenied]),
              patch.object(services_adapter_profile, "lock_tenant", return_value=tenant, autospec=True) as lock,
              patch.object(services_adapter_profile.transaction, "atomic", return_value=nullcontext()),
              self.assertRaises(PermissionDenied) as raised):
            services_adapter_profile.set_profile(actor, 1, 2, {})
        self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (403, "permission_denied"))
        lock.assert_called_once_with(1)

        with (patch.object(services_integration_bindings, "is_printer_type", return_value=True),
              patch.object(services_integration_bindings, "authorize_type_staff", side_effect=PermissionDenied),
              patch.object(services_integration_bindings, "lock_tenant", return_value=tenant, autospec=True) as lock,
              patch.object(services_integration_bindings.transaction, "atomic", return_value=nullcontext()),
              self.assertRaises(PermissionDenied) as raised):
            services_integration_bindings.create_integration(actor, 1, machine_type, kind="printer_agent",
                                                             enabled=False, config_schema_version=1)
        self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (403, "permission_denied"))
        lock.assert_called_once_with(1)

    def test_credential_edit_rechecks_access_switch_under_lock(self):
        from apps.devices.adapter_access import ACCESS_SWITCH
        from rest_framework.exceptions import NotFound

        actor, member = object(), SimpleNamespace(pk=2)
        with (patch.object(services_adapter_credentials, "authorize_staff", side_effect=[None, NotFound]) as authorize,
              patch("apps.accounts.models.User.objects.filter") as users,
              patch("apps.makerspaces.models.MakerspaceMembership.objects.filter") as memberships,
              patch.object(services_adapter_credentials, "lock_tenant", return_value=SimpleNamespace(pk=1), autospec=True),
              patch.object(services_adapter_credentials.transaction, "atomic", return_value=nullcontext()),
              self.assertRaises(NotFound) as raised):
            users.return_value.first.return_value = member
            memberships.return_value.exists.return_value = True
            services_adapter_credentials.set_credential(actor, 1, 2, "nfc", "test-tag-1")
        self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (404, "not_found"))
        self.assertEqual(authorize.call_count, 2)
        authorize.assert_called_with(actor, 1, child=ACCESS_SWITCH)

    def test_config_push_rechecks_whole_adapter_scope_under_lock(self):
        device = SimpleNamespace(makerspace_id=1)
        with (patch.object(shared_authority, "scoped_adapter", side_effect=[device, PermissionDenied]) as scope,
              patch.object(shared_authority, "require_device_authority") as shared,
              patch.object(services_adapter_config, "lock_tenant", autospec=True) as lock,
              patch.object(services_adapter_config.transaction, "atomic", return_value=nullcontext()),
              self.assertRaises(PermissionDenied) as raised):
            actor, device_id = object(), uuid4()
            services_adapter_config.push(actor, device_id, {})
        self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (403, "permission_denied"))
        self.assertEqual(scope.call_count, 2)
        scope.assert_called_with(actor, device_id, whole=True)
        shared.assert_called_once_with(actor, device)
        lock.assert_called_once_with(1)

    def test_retention_bounds_attempts_even_when_deletion_fails(self):
        cases = ((services_adapter_artifacts, "due_artifacts", "_purge_one", "purge_expired"),
                 (services_adapter_recording, "due_recordings", "_purge_recording", "purge_recordings"))
        for module, due, delete, sweep in cases:
            with (self.subTest(module=module.__name__), patch.object(module, due),
                  patch.object(module, "eligible_retries", return_value=MagicMock()) as retry,
                  patch.object(module, delete, side_effect=OSError) as purge,
                  patch.object(module, "record_delete_failure") as failure,
                  self.assertLogs(module.logger, level="WARNING")):
                ready = retry.return_value.order_by.return_value
                row = SimpleNamespace(pk=uuid4())
                ready.__getitem__.return_value.iterator.return_value = [row]
                self.assertEqual(getattr(module, sweep)(timezone.now()), 0)
            ready.__getitem__.assert_called_once_with(slice(None, 200))
            purge.assert_called_once()
            failure.assert_called_once()

    def test_printer_binding_cancellation_selects_only_live_jobs(self):
        tenant, device, actor = object(), object(), object()
        with (patch.object(services_printer_bindings.DeviceCommand.objects, "filter") as commands,
              patch.object(services_printer_bindings.PrinterJob.objects, "select_for_update") as jobs):
            commands.return_value.select_for_update.return_value.order_by.return_value.iterator.return_value = []
            services_printer_bindings._cancel_binding_jobs(tenant, device, actor)
        commands.assert_called_once_with(device=device, makerspace=tenant,
                                         printer_job__state__in=("awaiting", "reported", "needs_review"))
        jobs.assert_not_called()

    def test_shelf_lookup_ignores_digit_like_item_id(self):
        with (patch.object(services_shelf_pointer, "_live_poses", return_value=[]),
              patch.object(services_shelf_pointer, "_item_locations") as locations):
            self.assertEqual(services_shelf_pointer._resolve(1, [("item", "²")]), {("item", "²"): None})
        locations.assert_not_called()

    def test_shelf_check_only_loads_submitted_locations(self):
        products = Mock()
        products.filter.return_value.values_list.return_value.distinct.return_value = []
        with (patch.object(services_shelf_check, "authorize"), patch.object(services_shelf_check, "lock_tenant", autospec=True),
              patch.object(services_shelf_check, "_products", return_value=products),
              self.assertRaises(AdapterError) as raised):
            # Call the body directly: query construction owes no database transaction in this unit test.
            services_shelf_check.record.__wrapped__(Mock(), 1, "Shelf", [{"location": "Missing", "status": "ok"}])
        products.filter.assert_called_once_with(storage_location__in={"Missing"})
        self.assertEqual((raised.exception.status_code, raised.exception.detail["code"]), (400, "invalid_location"))

    def test_label_command_selects_single_enabled_tenant_binding(self):
        device = Mock(makerspace_id=1)
        label = Mock(item_count_snapshot=1)
        with (patch.object(services_adapter_label.AdapterBinding.objects, "filter") as bindings,
              patch.object(services_adapter_label.AdapterCommand.objects, "create") as create,
              patch.object(services_adapter_label.audit, "record"),
              patch.object(services_adapter_webhook, "wake")):
            services_adapter_label.notify_adapter(Mock(), label, device)
        bindings.assert_called_once_with(device=device, makerspace_id=1, enabled=True,
                                         capabilities__contains=["label.print"])
        self.assertIs(create.call_args.kwargs["binding"], bindings.return_value.first.return_value)

    def test_session_warning_at_five_minutes_reports_five(self):
        now = timezone.now()
        binding = SimpleNamespace(machine_id=1)
        session = SimpleNamespace(started_at=now - timedelta(minutes=5), machine=object())
        with (patch.object(services_adapter_safety, "config_of", return_value={"max_session_minutes": 10}),
              patch.object(services_adapter_safety, "effective_max_seconds", return_value=600),
              patch("apps.machines.models.MachineSession.objects.select_related") as sessions,
              patch.object(adapter_notifications, "notify_session_ending", return_value=True) as notify):
            sessions.return_value.filter.return_value = [session]
            self.assertEqual(services_adapter_safety.enforce_session_limits(binding, now), (0, 1))
        notify.assert_called_once_with(binding, session, 5)

    def test_durable_webhook_uses_robust_after_commit_enqueue(self):
        device = Mock(makerspace_id=1, pk=uuid4())
        with (patch.object(services_adapter_webhook.transaction, "atomic", return_value=nullcontext()),
              patch.object(services_adapter_webhook.transaction, "on_commit") as on_commit,
              patch.object(services_adapter_webhook, "lock_tenant", autospec=True),
              patch.object(services_adapter_webhook.AdapterWebhook.objects, "filter"),
              patch.object(services_adapter_webhook.AdapterWebhookDelivery.objects, "create") as create):
            self.assertIs(services_adapter_webhook.wake(device, "ping"), create.return_value)
        self.assertTrue(on_commit.call_args.kwargs["robust"])

    @override_settings(ROOT_URLCONF=__name__)
    def test_printer_and_command_openapi_operations_have_summaries(self):
        paths = SchemaGenerator().get_schema(public=True)["paths"]
        operations = [operation for value in paths.values() for method, operation in value.items()
                      if method in {"get", "post", "patch", "delete"}]
        self.assertEqual(len(operations), 12)
        self.assertTrue(all(operation["summary"].strip() for operation in operations))


class MakerFileAuditTests(SimpleTestCase):
    def test_null_storage_version_uses_etag_for_exact_range(self):
        client = Mock()
        client.get_object.return_value = {"Body": BytesIO(b"ab"), "ContentRange": "bytes 0-1/2", "ContentLength": 2}
        reader = S3RangeReader(client, bucket="private", key="example", size=2, version_id="null", etag='"etag"')
        self.assertEqual(reader.read(0, 2), b"ab")
        client.get_object.assert_called_once_with(Bucket="private", Key="example", Range="bytes=0-1", IfMatch='"etag"')

    def test_null_storage_version_alone_does_not_pin_source(self):
        with self.assertRaises(FormatError) as raised:
            S3RangeReader(Mock(), bucket="private", key="example", size=2, version_id="null")
        self.assertEqual((raised.exception.status, raised.exception.code), (400, "immutable_source_required"))

    def test_uf2_reads_ranges_in_chunks_and_checks_all_blocks(self):
        count = 128
        blocks = [struct.pack("<7I", 0x0a324655, 0x9e5d5157, 0, 0, 1, index, count)
                  + bytes(480) + b"\x30\x6f\xb1\x0a" for index in range(count)]
        reader = BytesReader(b"".join(blocks))
        with patch.object(reader, "read", wraps=reader.read) as read:
            self.assertEqual(validate(reader, REGISTRY["uf2", "uf2"]).subtype, "uf2")
        self.assertEqual(read.call_count, 3)
        with self.assertRaises(FormatError) as raised:
            validate(BytesReader(reader.data[:-1] + b"\x00"), REGISTRY["uf2", "uf2"])
        self.assertEqual((raised.exception.status, raised.exception.code), (400, "binary_subtype_mismatch"))

    def test_explicit_zero_limit_cannot_select_full_format_limit(self):
        with self.assertRaises(FormatError) as raised:
            validate(BytesReader(b"cube(2);"), REGISTRY["scad", "scad"], effective_cap=0)
        self.assertEqual((raised.exception.status, raised.exception.code), (400, "invalid_cap"))
