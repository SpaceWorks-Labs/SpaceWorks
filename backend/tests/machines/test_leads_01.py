from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.machines import models_service_files, role_scope_grants, service_manual_usage
from apps.machines import service_queue_position, views_public


class MachineLeadTests(SimpleTestCase):
    def test_direct_grant_queries_refuse_inactive_suspended_and_dump_accounts(self):
        for values in ({"is_active": False}, {"access_status": User.AccessStatus.SUSPENDED},
                       {"is_tenant_dump_stub": True}):
            actor = SimpleNamespace(**({"is_authenticated": True, "is_active": True,
                                       "access_status": User.AccessStatus.ACTIVE} | values))
            with self.subTest(values=values):
                self.assertEqual(role_scope_grants.makerspaces_granting_directly(
                    actor, role_scope_grants.Action.MANAGE_MACHINES,
                ), set())

    def test_attached_file_owner_anchors_cannot_change(self):
        File = models_service_files.ServiceRequestFile
        saved = File(pk=8, service_request_id=12, makerspace_id=3, queue_id=4, machine_id=5, attached_at=object())
        new = File(pk=8, service_request_id=13, makerspace_id=3, queue_id=4, machine_id=5, attached_at=saved.attached_at)
        with (
            patch.object(File.objects, "only") as only,
            self.assertRaisesMessage(RuntimeError, "Attached ServiceRequestFile metadata is immutable."),
        ):
            only.return_value.get.return_value = saved
            new.save()

    def test_manual_usage_refuses_boolean_duration_and_completion(self):
        machine = SimpleNamespace(makerspace_id=3, pk=9)
        for duration, percent, field in ((True, 20, "duration_minutes"), (2, False, "percent_complete")):
            with (
                self.subTest(field=field),
                patch.object(service_manual_usage, "lock_makerspaces", autospec=True),
                patch.object(service_manual_usage.Machine.objects, "select_for_update"),
                patch.object(service_manual_usage, "_retired"),
                self.assertRaises(ValidationError) as raised,
            ):
                service_manual_usage.log_typed_manual_usage.__wrapped__(
                    machine, object(), duration_minutes=duration, outcome="success", percent_complete=percent,
                )
                self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (400, {field: "invalid"}))

    def test_waiting_rows_pin_each_queue_or_bucket_to_its_tenant(self):
        with patch.object(service_queue_position.MachineServiceRequest.objects, "filter") as rows:
            service_queue_position._waiting_rows({(3, "queue", 12), (7, "bucket", 5)})
        scope = rows.call_args.args[0]
        self.assertEqual({predicate.children[0] for predicate in scope.children if hasattr(predicate, "children")},
                         {("makerspace_id", 3), ("makerspace_id", 7)})

    def test_public_name_search_is_opt_in(self):
        from apps.makerspaces.models import Makerspace

        space = Makerspace(pk=4, public_site_enabled=True)
        view = views_public.PublicMachineListView()
        view.kwargs = {"makerspace_slug": "demo"}
        view.request = SimpleNamespace(query_params={"q": "label"})
        for enabled, options in ((False, {}), (True, {"vector_field": "public_search_vector"})):
            with (
                self.subTest(enabled=enabled),
                override_settings(PUBLIC_MACHINE_SEARCH_NAME_ONLY=enabled),
                patch.object(views_public, "get_public_makerspace", return_value=space),
                patch.object(views_public, "require_public_surface"),
                patch.object(views_public, "require_module_for_servable"),
                patch.object(views_public, "public_kinds", return_value=[]),
                patch.object(views_public, "annotate_machine_usage", return_value=Mock()) as annotate,
                patch.object(views_public, "apply_q") as apply,
            ):
                view.get_queryset()
                apply.assert_called_once_with(
                    annotate.return_value.annotate.return_value if enabled else annotate.return_value, "label", **options,
                )

    def test_job_reminder_revision_survives_irrelevant_save(self):
        from apps.machines.notifications_job_flow import _version

        job = SimpleNamespace(status="quoted", quoted_at=1, quote_expires_at=3, quote_approved_at=None, updated_at=1)
        original = _version(job, "quote_reminder")
        job.updated_at = 2
        self.assertEqual(_version(job, "quote_reminder"), original)
        job.quote_approved_at = 2
        self.assertNotEqual(_version(job, "quote_reminder"), original)

    def test_reconciling_a_cleared_generic_reservation_never_locks_or_debits_the_pool(self):
        from contextlib import nullcontext

        from apps.machines import service_metering

        job = SimpleNamespace(makerspace_id=4, pk=6, run_consumable_pool_id=7, reserved_quantity=Decimal(0))
        with (
            patch.object(service_metering.transaction, "atomic", return_value=nullcontext()),
            patch.object(service_metering, "lock_makerspaces", autospec=True),
            patch.object(service_metering.MachineServiceRequest.objects, "select_for_update") as lock,
            patch.object(service_metering, "_apply") as apply,
        ):
            lock.return_value.select_related.return_value.get.return_value = job
            result = service_metering.reconcile_request(Mock(), job, object(), actual_quantity=Decimal("1"))
        self.assertIs(result, job)
        apply.assert_not_called()

    def test_cancellation_notice_does_not_promise_a_prepaid_job_was_free(self):
        from apps.machines import notifications_p2_service_notices as notices

        job = SimpleNamespace(pk=6, prepay=True, makerspace=object())
        with patch.object(notices, "_machine_type"), patch.object(notices, "local_link", return_value="/account/"):
            self.assertEqual(notices.default_content(job, "cancelled")["text"],
                             "Your machine service request #6 was cancelled.")

    def test_session_assignment_rechecks_authority_under_the_review_lock(self):
        from contextlib import nullcontext

        from rest_framework.exceptions import PermissionDenied

        from apps.machines import sessions_service

        row = SimpleNamespace(makerspace_id=4, machine=object(), member_id=None)
        with (
            patch.object(sessions_service.transaction, "atomic", return_value=nullcontext()),
            patch.object(sessions_service, "_fence"),
            patch.object(sessions_service, "_reviewable", return_value=row) as review,
            patch.object(sessions_service.rbac, "can", return_value=False) as can,
            self.assertRaises(PermissionDenied) as raised,
        ):
            sessions_service.assign(row, object(), member=object(), reason="Match member")
        self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (403, "permission_denied"))
        review.assert_called_once_with(row)
        self.assertEqual(can.call_args.args[1:], (sessions_service.rbac.Action.MANAGE_MACHINES, 4))

    def test_consumable_related_field_refuses_hidden_product_before_mixed_errors(self):
        from apps.inventory.models import InventoryProduct
        from apps.machines.serializers_consumables import LinkMachineConsumableSerializer
        from rest_framework.exceptions import NotFound

        with patch.object(InventoryProduct.objects, "filter") as products:
            products.return_value.get.side_effect = InventoryProduct.DoesNotExist
            payload = LinkMachineConsumableSerializer(
                data={"measurement": "bad", "product_id": 808}, context={"makerspace_id": 4},
            )
            with self.assertRaises(NotFound) as raised:
                payload.is_valid(raise_exception=True)
        products.assert_any_call(makerspace_id=4)
        self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (404, "not_found"))

    def test_direct_consumable_quantity_matches_model_precision(self):
        from apps.machines.services_consumables import _decimal

        self.assertEqual(_decimal("9999999999.99", "remaining"), Decimal("9999999999.99"))
        for value, code in (("1.001", "max_decimal_places"), ("10000000000", "max_whole_digits")):
            with self.subTest(value=value), self.assertRaises(ValidationError) as raised:
                _decimal(value, "remaining")
            self.assertEqual((raised.exception.status_code, raised.exception.get_codes()),
                             (400, {"remaining": [code]}))

    def test_cancelled_job_replay_checks_the_service_gate(self):
        from contextlib import nullcontext

        from apps.machines import service_workflow_cancel as workflow
        from apps.makerspaces.guards import SurfaceOff

        job = SimpleNamespace(makerspace=object(), status=workflow.Status.CANCELLED, refresh_from_db=Mock())
        with (
            patch.object(workflow.transaction, "atomic", return_value=nullcontext()),
            patch.object(workflow, "_assert_request_write_allowed"),
            patch.object(workflow, "_locked_request", return_value=job),
            patch.object(workflow, "_assert_authority"),
            patch.object(workflow, "_require_module", side_effect=SurfaceOff("module", "machine_service")) as gate,
            self.assertRaises(SurfaceOff) as raised,
        ):
            workflow.cancel(job, object())
        gate.assert_called_once_with(job.makerspace)
        self.assertEqual((raised.exception.status_code, raised.exception.detail["code"]), (404, "module_disabled"))

    def test_session_delivery_keeps_managers_with_access_to_this_machine(self):
        from apps.accounts.models import User
        from apps.machines import access, models, notifications_sessions, sessions_state

        machine = object()
        session = SimpleNamespace(ended_at=object(), stop_reason="max_length", machine=machine)
        envelope = SimpleNamespace(makerspace_id=3, source_id=10, audience="staff",
                                   recipient_id=7, makerspace=object(), revision=notifications_sessions._version(session))
        with (
            patch.object(models.MachineSession.objects, "all"),
            patch.object(notifications_sessions.rbac, "scope_notification_policy") as rows,
            patch.object(sessions_state, "sessions_on", return_value=True),
            patch.object(User.objects, "filter") as users,
            patch.object(access, "can_manage_machine", return_value=True) as may_manage,
        ):
            rows.return_value.select_related.return_value.filter.return_value.first.return_value = session
            users.return_value.first.return_value = recipient = object()
            self.assertTrue(notifications_sessions.eligible(envelope))
            may_manage.assert_called_once_with(recipient, machine)

    def test_assigned_service_notification_uses_exact_machine_management(self):
        from apps.accounts.models import User
        from apps.machines import access, notifications_p2_service as notices

        machine = object()
        job = SimpleNamespace(status="accepted", updated_at=1, member_id=8, requester_id=8, queue_id=10,
                              bucket_id=None, assigned_machine_id=9, assigned_machine=machine, handled_by=object())
        envelope = SimpleNamespace(makerspace_id=3, makerspace=object(), source_id=11, event="accepted",
                                   revision=notices.version(job), audience="staff", recipient_id=7)
        with (
            patch.object(notices.rbac, "scope_notification_policy") as rows,
            patch.object(notices, "module_enabled", return_value=True),
            patch.object(User.objects, "filter") as users,
            patch.object(access, "can_operate_machine", return_value=True),
            patch.object(access, "can_manage_machine", return_value=True) as may_manage,
            patch.object(access, "can_create_machine", return_value=False) as may_create,
        ):
            rows.return_value.select_related.return_value.filter.return_value.first.return_value = job
            users.return_value.first.return_value = recipient = object()
            self.assertTrue(notices.eligible(envelope))
            may_manage.assert_called_once_with(recipient, machine)
            may_create.assert_not_called()

    def test_stock_notice_uses_the_exact_result_machine_for_recipient_scope(self):
        from apps.accounts.models import User
        from apps.machines import access, notifications_p2_stock as notices

        machine = SimpleNamespace(makerspace_id=3)
        item = SimpleNamespace(updated_at=1, status="received", machine_type_id=5, kind="printing",
                               makerspace=object(), resulting_machine_id=9, resulting_machine=machine)
        envelope = SimpleNamespace(makerspace_id=3, source_id=11, event="procurement_received",
                                   revision=notices.version(item), audience="staff", recipient_id=7)
        with (
            patch.object(notices.rbac, "scope_notification_policy") as rows,
            patch("apps.makerspaces.folded_capabilities.capability_on", return_value=True),
            patch.object(User.objects, "filter") as users,
            patch.object(access, "can_manage_machine", return_value=True) as may_manage,
            patch.object(notices, "staff_allowed", return_value=False) as type_scope,
        ):
            rows.return_value.filter.return_value.first.return_value = item
            users.return_value.first.return_value = recipient = object()
            self.assertTrue(notices.eligible(envelope))
            may_manage.assert_called_once_with(recipient, machine)
            type_scope.assert_not_called()

    def test_member_quiz_progress_only_fetches_distinct_quizzes_for_visible_machines(self):
        from apps.machines import views_member_machine_access as views

        quiz = SimpleNamespace(title="Lathe exam", archived_at=None)
        machine = SimpleNamespace(pk=6, name="Lathe", required_quiz_id=8, required_quiz=quiz)
        with (
            patch.object(views.Machine.objects, "filter") as machines,
            patch.object(views, "membership_feature_on", return_value=True),
            patch.object(views, "passing_quiz_ids") as passed,
        ):
            machines.return_value.select_related.return_value.order_by.return_value = [machine]
            visible = passed.return_value.filter
            visible.return_value.values_list.return_value.distinct.return_value = [8]
            output = views._required_tests(object(), object(), {6}, set())
        visible.assert_called_once_with(quiz_id__in={8})
        visible.return_value.values_list.return_value.distinct.assert_called_once()
        self.assertEqual(output, [{"machine_id": 6, "machine_name": "Lathe", "quiz_id": 8,
                                   "quiz_title": "Lathe exam", "passed": True}])
