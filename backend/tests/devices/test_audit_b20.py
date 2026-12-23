"""Audit backend-B20, devices: F5 (naive date-time), F3 (camera binding) and F10 (logged cause)."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from django.utils import timezone

from apps.devices import services_adapter_history, services_adapter_media, services_printer_apply


class AuditB20Tests(TestCase):
    def test_a_date_time_without_an_offset_is_made_aware(self):
        value = services_adapter_history._when("2026-12-01T00:00:00", "since")
        self.assertTrue(timezone.is_aware(value))

    def test_job_owner_watch_picks_the_binding_that_has_a_camera(self):
        controller = SimpleNamespace(capabilities=["control"], makerspace_id=1, device=object())
        camera = SimpleNamespace(capabilities=["media.stream"], makerspace_id=1, device=object())
        request = SimpleNamespace(pk=7, member_id=5, requester_id=None, assigned_machine_id=3, makerspace_id=1,
                                  status="in_progress")
        actor = SimpleNamespace(pk=5)
        with (patch("apps.machines.models.MachineServiceRequest.objects.filter") as requests,
              patch.object(services_adapter_media.AdapterBinding.objects, "select_related") as bindings,
              patch.object(services_adapter_media, "require_adapters"),
              patch.object(services_adapter_media.transaction, "atomic", return_value=nullcontext()),
              patch.object(services_adapter_media, "audit"),
              patch.object(services_adapter_media, "_open",
                           return_value=SimpleNamespace(pk=uuid4(), makerspace=None)) as opened):
            requests.return_value.first.return_value = request
            bindings.return_value.filter.return_value = [controller, camera]
            services_adapter_media.start_for_job_owner(actor, 7)
        self.assertIs(opened.call_args.args[1], camera)

    def test_a_failed_result_application_logs_the_exception_class(self):
        def fail(*_args, **_kwargs):
            raise services_printer_apply.WorkflowApplicationFailed() from TypeError("private detail")

        principal = SimpleNamespace(device_id=uuid4())
        with (patch.object(services_printer_apply, "_apply", side_effect=fail),
              patch.object(services_printer_apply.transaction, "atomic", return_value=nullcontext()),
              patch.object(services_printer_apply, "_application_device", side_effect=LookupError),
              self.assertLogs(services_printer_apply.logger, level="WARNING") as logs):
            with self.assertRaises(LookupError):
                services_printer_apply.apply_report(principal, uuid4())
        self.assertEqual(logs.records[0].exception_class, "TypeError")
