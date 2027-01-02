from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.hardware_requests import handover_workflow, issue_blocks
from apps.hardware_requests.management.commands.send_return_reminders import Command
from apps.hardware_requests.models import HardwareRequest


class LoanLeadTests(SimpleTestCase):
    def test_reviewed_issue_rechecks_guest_pass_after_evidence_promotion(self):
        from apps.makerspaces.guest_pass_policy import GuestPassError

        request = SimpleNamespace(makerspace_id=3, status=HardwareRequest.Status.ACCEPTED)
        locked = SimpleNamespace(makerspace=object(), requester=object(), status=HardwareRequest.Status.ACCEPTED)
        actor = object()
        refusal = GuestPassError("guest_pass_required", "Pass required.", status_code=403)
        with (
            patch.object(issue_blocks.loan_payments, "require_deposit_settled"),
            patch.object(issue_blocks.guest_lending, "require_checked_in"),
            patch.object(issue_blocks, "require_issue_demands", autospec=True),  # decision 2401: its own cases
            patch.object(handover_workflow.guest_lending, "guest_issue_gate", side_effect=[None, refusal]) as admit,
            patch.object(handover_workflow.EvidencePhoto.objects, "filter") as photos,
            patch.object(handover_workflow.storage, "finalize_upload", return_value=object()) as finalize,
            patch.object(handover_workflow.transaction, "atomic", return_value=nullcontext()),
            patch.object(handover_workflow, "lock_makerspace", autospec=True),
            patch.object(handover_workflow, "locked_request", return_value=locked),
            patch.object(issue_blocks, "lock_active_borrower", autospec=True),
            patch.object(handover_workflow, "lock_issue_box", autospec=True) as inventory,
            self.assertRaises(GuestPassError) as raised,
        ):
            handover_workflow.issue_request(actor, request, evidence_id=4)
        finalize.assert_called_once()
        self.assertEqual(admit.call_args_list[0].args, (request, actor))
        self.assertEqual(admit.call_args_list[1].args, (locked, actor))
        self.assertEqual((raised.exception.status_code, raised.exception.detail["code"]), (403, "guest_pass_required"))
        inventory.assert_not_called()

    def test_return_reminder_limit_help_describes_both_selection_caps(self):
        parser = Command().create_parser("manage.py", "send_return_reminders")
        help_text = " ".join(parser.format_help().split())
        self.assertIn("globally for legacy reminders", help_text)
        self.assertIn("per makerspace and", help_text)
        self.assertIn("source for the reminder ladder", help_text)

    def test_signed_in_contact_otp_request_uses_the_same_ip_bucket(self):
        from apps.hardware_requests.public_contact_views import RequestContactCodeView
        from apps.hardware_requests.throttles import AnonymousRequestIpBurstThrottle

        throttle = AnonymousRequestIpBurstThrottle()
        with patch.object(throttle, "get_ident", return_value="192.0.2.1"):
            guest = SimpleNamespace(user=SimpleNamespace(is_authenticated=False))
            staff = SimpleNamespace(user=SimpleNamespace(is_authenticated=True))
            key = throttle.get_cache_key(guest, RequestContactCodeView())
            self.assertIsNotNone(key)
            self.assertEqual(throttle.get_cache_key(staff, RequestContactCodeView()), key)
            self.assertIsNone(throttle.get_cache_key(staff, object()))

    def test_strict_public_box_preview_reuses_checkout_eligibility(self):
        from django.http import Http404
        from django.test import override_settings
        from rest_framework.views import exception_handler

        from apps.hardware_requests import kit_preview

        maker = SimpleNamespace(pk=3)
        box = object()
        qr = SimpleNamespace(target_type=kit_preview.QrCode.TargetType.BOX, target_id=5)
        with (
            override_settings(PUBLIC_KIT_PREVIEW_REQUIRE_ELIGIBLE_TARGET=True),
            patch.object(kit_preview.QrCode.objects, "filter"),
            patch.object(kit_preview, "inventory_qr_codes"),
            patch.object(kit_preview.InventoryAsset.objects, "filter"),
            patch.object(kit_preview.InventoryProduct.objects, "filter"),
            patch.object(kit_preview.Box.objects, "all"),
            patch.object(kit_preview, "scanned_or_404", return_value=qr),
            patch.object(kit_preview, "get_object_or_404", return_value=box),
            patch("apps.hardware_requests.handover_boxes.reviewed_box_holder", return_value=None),
            patch("apps.hardware_requests.handover_boxes.active_public_container_loan_exists", return_value=False),
            patch.object(kit_preview, "box_checkout_contents",
                         side_effect=kit_preview.RequestValidationError("Box contents ineligible.")) as check,
            self.assertRaises(Http404) as raised,
        ):
            kit_preview.preview_targets(None, maker, qr_payloads=["box-label"], public=True)
        check.assert_called_once_with(box, require_public=True)
        response = exception_handler(raised.exception, {})
        self.assertEqual((response.status_code, response.data["detail"].code), (404, "not_found"))
