from decimal import Decimal
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from apps.payments.exceptions_refunds import RefundNotAllowed
from apps.payments.services_refund_decisions import _amount
from apps.payments.unit_instructions import resolve_unit_instructions
from apps.payments.unit_payer_scope import narrow_payments, payer_user_ids


class PaymentAuditTests(TestCase):
    def test_a_service_refuses_nonfinite_and_unrepresentable_refund_amounts(self):
        for amount in ("NaN", "sNaN", "Infinity", "1e99"):
            with self.subTest(amount=amount):
                with self.assertRaises(RefundNotAllowed) as raised:
                    _amount(amount, None, SimpleNamespace(currency="usd"), Decimal("20.00"))
                self.assertEqual((raised.exception.status_code, raised.exception.detail["code"]),
                                 (400, "refund_amount_invalid"))

    def test_charge_instructions_use_only_the_nearest_ancestor_in_the_owners_space(self):
        viewer = SimpleNamespace(pk=3, is_authenticated=True)
        payments = [SimpleNamespace(pk=10, member_id=3, makerspace_id=1),
                    SimpleNamespace(pk=20, member_id=3, makerspace_id=2),
                    SimpleNamespace(pk=30, member_id=4, makerspace_id=1)]
        nodes = [SimpleNamespace(pk=1, name="North", code="NORTH", makerspace_id=1, path="/NORTH/",
                                 payment_instructions="First space parent"),
                 SimpleNamespace(pk=2, name="Branch", code="BRANCH", makerspace_id=1, path="/NORTH/BRANCH/",
                                 payment_instructions="First space branch"),
                 SimpleNamespace(pk=3, name="North", code="NORTH", makerspace_id=2, path="/NORTH/",
                                 payment_instructions="Second space parent")]
        with (
            patch("apps.makerspaces.capability_eligibility.feature_enabled_servable_ids", return_value={1, 2}),
            patch("apps.makerspaces.models_member_units.MembershipUnit.objects") as assignments,
            patch("apps.makerspaces.models_member_units.MemberUnit.objects") as units,
        ):
            assignments.filter.return_value.values_list.return_value = [(1, "/NORTH/BRANCH/"), (2, "/NORTH/BRANCH/")]
            units.filter.return_value.exclude.return_value.only.return_value = nodes
            actual = resolve_unit_instructions(payments, viewer)

        self.assertEqual({key: value["text"] for key, value in actual.items()},
                         {10: "First space branch", 20: "Second space parent"})
        units.filter.assert_called_once()

    def test_payer_scope_delegates_to_the_shared_person_filters(self):
        actor = object()
        rows = object()
        with (
            patch("apps.makerspaces.member_unit_scope.allowed_user_ids", return_value={3}) as ids,
            patch("apps.makerspaces.member_unit_scope.narrow_user_queryset") as narrow,
        ):
            self.assertEqual(payer_user_ids(actor, 1, "record_payment"), {3})
            self.assertIs(narrow_payments(rows, actor, 1, "record_payment"), narrow.return_value)
        ids.assert_called_once_with(actor, 1, "record_payment")
        narrow.assert_called_once_with(rows, actor, 1, "member_id", "record_payment")
