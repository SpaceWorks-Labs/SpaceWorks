from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.devices import services_adapter_hello, services_adapter_watch, views_integrations, views_shelf


class DeviceLeadTests(SimpleTestCase):
    def test_hello_bumps_config_for_version_change_but_not_for_reordering(self):
        profile = SimpleNamespace(adapter_kind="generic", config_version=4, capabilities=[
            {"name": "sample.one", "version": 1}, {"name": "sample.two", "version": 2},
        ])
        device = SimpleNamespace(pk="device", makerspace_id=4, makerspace=object())
        data = {"adapter_kind": "generic", "protocol_version": 1}
        with (
            patch.object(services_adapter_hello, "CAPABILITIES", {"sample.one", "sample.two"}),
            patch.object(services_adapter_hello, "check"),
            patch.object(services_adapter_hello.transaction, "atomic", return_value=nullcontext()),
            patch.object(services_adapter_hello, "adapter_device", return_value=device),
            patch.object(services_adapter_hello, "bindings_for", return_value=[]),
            patch.object(services_adapter_hello, "cache_keys", return_value=[]),
            patch.object(services_adapter_hello.AdapterProfile.objects, "select_for_update") as select,
            patch.object(services_adapter_hello.AdapterProfile.objects, "update_or_create", return_value=(profile, False)) as update,
            patch.object(services_adapter_hello, "audit_adapter"),
        ):
            select.return_value.filter.return_value.first.return_value = profile
            services_adapter_hello.hello(object(), {**data, "capabilities": list(reversed(profile.capabilities))})
            self.assertNotIn("config_version", update.call_args.kwargs["defaults"])
            services_adapter_hello.hello(
                object(), {**data, "capabilities": [{**profile.capabilities[0], "version": 3}, profile.capabilities[1]]},
            )
            self.assertEqual(update.call_args.kwargs["defaults"]["config_version"], 5)

    def test_integration_patch_checks_scope_before_validation(self):
        request = SimpleNamespace(user=object(), data={"enabled": []})
        with (
            patch.object(views_integrations, "integration_to_change", side_effect=NotFound()),
            patch.object(views_integrations, "TypeIntegrationUpdateSerializer") as serializer,
            self.assertRaises(NotFound) as raised,
        ):
            views_integrations.TypeIntegrationDetailView().patch(request, 11)
        self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (404, "not_found"))
        serializer.assert_not_called()

    def test_shelf_writes_authorize_before_deserializing_invalid_data(self):
        request = SimpleNamespace(user=object(), data={})
        for view in (views_shelf.ShelfShowView, views_shelf.ShelfClearView, views_shelf.ShelfCheckListView):
            with (
                self.subTest(view=view),
                patch.object(views_shelf.shelf, "authorize", side_effect=PermissionDenied()),
                patch.object(views_shelf.checks, "authorize", side_effect=PermissionDenied()),
                patch.object(views_shelf, "_valid") as validate,
                self.assertRaises(PermissionDenied) as raised,
            ):
                view().post(request, 4)
            self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (403, "permission_denied"))
            validate.assert_not_called()

    def test_watch_continuation_requires_the_original_running_job(self):
        from apps.machines.models import MachineServiceRequest

        viewer = SimpleNamespace(pk=9, is_active=True)
        binding = SimpleNamespace(makerspace_id=4, machine_id=3, target_type="machine", enabled=True)
        with (
            patch.object(MachineServiceRequest.objects, "filter") as select,
            self.assertRaises(NotFound) as raised,
        ):
            select.return_value.exists.return_value = False
            services_adapter_watch.require_live_viewer(viewer, binding, 16)
        self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (404, "not_found"))
        self.assertEqual(select.call_args.kwargs, {
            "pk": 16, "makerspace_id": 4, "assigned_machine_id": 3,
            "status": MachineServiceRequest.Status.IN_PROGRESS,
        })

    def test_watch_continuation_conceals_loss_of_staff_authority(self):
        viewer = SimpleNamespace(is_active=True)
        binding = SimpleNamespace(makerspace_id=4, machine_id=3, machine=object(), target_type="machine", enabled=True)
        with (
            patch.object(services_adapter_watch, "authorize_staff", side_effect=PermissionDenied()) as authorize,
            self.assertRaises(NotFound) as raised,
        ):
            services_adapter_watch.require_live_viewer(viewer, binding, None)
        self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (404, "not_found"))
        authorize.assert_called_once_with(viewer, 4, binding.machine, child=services_adapter_watch.VIDEO_SWITCH)

    def test_ineligible_nfc_credentials_do_not_consume_offline_cache_slots(self):
        from apps.devices import services_adapter_offline as offline

        bad = SimpleNamespace(user=object(), digest="ineligible")
        good = SimpleNamespace(user=object(), digest="eligible")
        binding = SimpleNamespace(makerspace_id=4)
        with (
            patch.object(offline, "MAX_ENTRIES", 1),
            patch.object(offline.AdapterCredential.objects, "select_related") as select,
            patch.object(offline, "_member_allowed", side_effect=lambda _, user, __: user is good.user),
            patch.object(offline, "_grant_until", return_value=None),
        ):
            rows = select.return_value.filter.return_value.order_by.return_value
            rows.iterator.return_value = iter([bad, bad, good])
            self.assertEqual(offline.allowed_entries(binding, object()), {"eligible": None})
            rows.iterator.return_value = iter([good, SimpleNamespace(user=good.user, digest="second")])
            with self.assertRaises(offline.AdapterError) as raised:
                offline.allowed_entries(binding, object())
        self.assertEqual((raised.exception.status_code, raised.exception.detail["code"]), (409, "cache_too_large"))

    def test_detection_owner_windows_do_not_share_a_partial_second(self):
        from datetime import datetime, timedelta, timezone

        from apps.devices.services_adapter_detect import run_window

        boundary = datetime(2026, 12, 1, 11, tzinfo=timezone.utc)
        earlier = SimpleNamespace(started_at=boundary - timedelta(seconds=2),
                                  completed_at=boundary + timedelta(microseconds=100), failed_at=None, cancelled_at=None)
        following = SimpleNamespace(started_at=boundary + timedelta(microseconds=200),
                                     completed_at=None, failed_at=None, cancelled_at=None)
        self.assertEqual(run_window(earlier), (earlier.started_at, boundary))
        self.assertEqual(run_window(following), (boundary + timedelta(seconds=1), None))

    def test_revoked_staff_authority_blocks_identity_mutation_under_tenant_lock(self):
        from apps.devices import services_identity, services_locks

        actor = object()
        space = SimpleNamespace(pk=4)
        with (
            patch.object(services_identity, "_device_makerspace_id", return_value=space.pk),
            patch.object(services_identity.transaction, "atomic", return_value=nullcontext()),
            patch.object(services_identity, "lock_tenant", return_value=space, autospec=True) as lock,
            patch.object(services_locks, "require_module"),
            patch.object(services_locks.rbac, "can", return_value=False),
            patch.object(services_identity.Device.objects, "select_for_update") as devices,
            self.assertRaises(PermissionDenied) as raised,
        ):
            services_identity.update_device(actor, 25, {"name": "New label"})
        self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (403, "permission_denied"))
        lock.assert_called_once_with(space.pk)
        devices.assert_not_called()

    def test_adapter_label_audit_reference_identifies_the_label_row(self):
        from apps.tenant_migration.audit_references_adapter import EDGES, S
        from apps.tenant_migration.audit_references_targets import AuditReference

        self.assertEqual(
            EDGES["devices.adapter_label_queued", "label_command_id"],
            AuditReference(S, "devices.LabelPrintCommand"),
        )

    def test_authentication_guide_lists_actual_signed_adapter_budgets(self):
        from pathlib import Path

        from apps.devices.throttles import AdapterCredentialThrottle, AdapterDeviceThrottle

        documentation = Path(__file__).resolve().parents[3] / "docs/device-adapters/authentication.md"
        for throttle in (AdapterDeviceThrottle, AdapterCredentialThrottle):
            count, interval = throttle.default_rate.split("/")
            self.assertEqual(interval, "min")
            self.assertIn(count, documentation.read_text(encoding="utf-8"))

    def test_new_adapter_label_is_refused_before_commands_when_integrations_are_off(self):
        from apps.devices import adapter_access, services_label_commands as labels
        from apps.devices.models_commands import DeviceCommand

        device = SimpleNamespace(pk=5, kind=labels.Device.Kind.ADAPTER, status=labels.Device.Status.ACTIVE)
        batch = SimpleNamespace(pk=6, status=labels.QrPrintBatch.Status.PRINTED)
        with (
            patch.object(labels.transaction, "atomic", return_value=nullcontext()),
            patch.object(labels, "scoped_batches"),
            patch.object(labels, "get_object_or_404", side_effect=[{"makerspace_id": 4}, device, batch]),
            patch.object(labels, "lock_tenant", return_value=SimpleNamespace(pk=4), autospec=True),
            patch.object(labels, "authorize_staff"),
            patch.object(labels.rbac, "scope_by_action") as scope,
            patch.object(labels, "prints_labels", return_value=True),
            patch.object(adapter_access, "adapters_enabled", return_value=False),
            patch.object(DeviceCommand.objects, "create") as create,
            self.assertRaises(NotFound) as raised,
        ):
            scope.return_value.filter.return_value.first.return_value = None
            labels.create_label_command(object(), 6, device_id=5, request_id="new")
        self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (404, "not_found"))
        create.assert_not_called()

    def test_print_queue_checks_generation_for_all_candidates_in_one_lookup(self):
        from apps.devices import services_integration_queue as queue

        device = SimpleNamespace(makerspace_id=4, key_version=9)
        machine = SimpleNamespace(pk=5, machine_type_id=6)
        integration = SimpleNamespace(kind="printer_agent", config_schema_version=1)
        booking = SimpleNamespace(pk=7, status="accepted", assigned_machine_id=None, estimated_minutes=10,
                                  planned_grams=2, accepted_at=None, started_at=None)
        candidates = [SimpleNamespace(pk=12, service_request_id=7), SimpleNamespace(pk=13, service_request_id=7)]
        from unittest.mock import MagicMock
        query = MagicMock()
        query.filter.return_value.order_by.return_value.__getitem__.return_value = [booking]
        with (
            patch.object(queue, "signed_read_admission", return_value=nullcontext(device), autospec=True),
            patch.object(queue, "device_binding", return_value=(SimpleNamespace(created_at=1), machine, integration)),
            patch.object(queue.MachineServiceRequest.objects, "filter", return_value=query),
            patch.object(queue, "jobs_in_command_scope") as jobs,
            patch.object(queue, "job_generation_scopes", return_value={"12": "current", "13": "retired"}) as proofs,
            patch.object(queue, "binding_generation", return_value="current"),
            patch.object(queue, "held_out", return_value=False),
        ):
            jobs.return_value.filter.return_value = candidates
            output = queue.job_queue(object())
        proofs.assert_called_once_with(device, candidates)
        self.assertEqual(output["jobs"][0]["printer_job_id"], 12)
