from datetime import UTC, datetime
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from apps.payments.views_tax import Gstr1JsonView
from apps.payments_rail.dispute_ingest import _evidence_deadline
from apps.payments_rail.views_member_checkout import MemberPaymentCheckoutView


class CheckoutAndTaxTests(TestCase):
    def test_invalid_evidence_deadlines_do_not_break_dispute_ingestion(self):
        for value in (0, True, "1767225600", 10**30):
            self.assertIsNone(_evidence_deadline(value))
        self.assertEqual(_evidence_deadline(1767225600), datetime(2026, 1, 1, tzinfo=UTC))

    def test_existing_checkout_is_hidden_when_the_plan_blocks_the_rail(self):
        target = "apps.payments_rail.views_member_checkout"
        payment = SimpleNamespace(pk=42, makerspace=object())
        request = SimpleNamespace(user=object())
        with (
            patch(f"{target}.member_payment_queryset") as queryset,
            patch(f"{target}.require_module"),
            patch(f"{target}.require_payable_subject"),
            patch(f"{target}.settlement_in_progress", return_value=False),
            patch(f"{target}.rail_blocked", return_value=True) as blocked,
            patch(f"{target}.live_checkout_url", return_value="https://example.invalid/checkout"),
            patch(f"{target}.create_checkout_url") as create,
        ):
            queryset.return_value.filter.return_value.first.return_value = payment
            response = MemberPaymentCheckoutView().post(request, makerspace_id=4, payment_id=payment.pk)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data["code"], "payments_unavailable")
        blocked.assert_called_once_with(payment.pk)
        create.assert_not_called()

    def test_gstr1_refuses_a_month_without_a_representable_local_interval(self):
        target = "apps.payments.views_tax"
        policy = SimpleNamespace(mode="gst_india")
        for month in ("9999-12", "0001-01"):
            with (
                self.subTest(month=month),
                patch(f"{target}._space", return_value=SimpleNamespace(pk=1, timezone="Asia/Kolkata")),
                patch(f"{target}.require_space_wide"),  # who may read it is covered by the unit-scope tests
                patch(f"{target}._policy", return_value=policy),
                patch(f"{target}.feature_enabled", return_value=True),
                patch("apps.operations.reports_tax_gst.gstr1_tables") as build,
            ):
                response = Gstr1JsonView().get(
                    SimpleNamespace(user=None, query_params={"month": month}), makerspace_id=1)

                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.data["code"], "month_invalid")
                build.assert_not_called()
