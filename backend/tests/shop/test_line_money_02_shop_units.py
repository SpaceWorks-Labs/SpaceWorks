from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.pii_presentation import MASK
from apps.shop.receipts import receipt_payload
from apps.shop.serializers_staff import ShopStaffOrderSerializer
from apps.shop.services_pos import _receipt
from apps.shop.tax_lines import frozen_tax
from apps.shop.views_member import MemberShopOrderListView
from apps.shop.views_staff_catalogue import ShopMovementListView
from apps.shop.views_staff_orders import ShopOrderReceiptView
from apps.shop.views_staff_pos import ShopReportView


class ShopAuditTests(TestCase):
    def test_a_receipt_uses_the_document_supplier_identity(self):
        order = SimpleNamespace(
            makerspace=SimpleNamespace(name="Shop"), lines=SimpleNamespace(all=lambda: []), pk=1, paid_at=None,
            is_guest=False, pickup_code="ABCD23", channel="pos", currency="inr", subtotal=Decimal("20"),
            discount_total=Decimal("0"), tax_total=Decimal("2"), amount_due=Decimal("20"), total=Decimal("20"), status="collected",
        )
        document = SimpleNamespace(tax_breakdown={"supplier_gstin": "frozen supplier", "title": "Tax invoice"})
        with (
            patch("apps.shop.receipts.order_payment", return_value=None),
            patch("apps.shop.receipts._document", return_value=document),
            patch("apps.shop.receipts.feature_enabled", return_value=False),
            patch("apps.payments.tax.models_tax.MakerspaceTaxSettings.objects") as live_settings,
        ):
            live_settings.filter.return_value.first.return_value = SimpleNamespace(gstin="current supplier")
            self.assertEqual(receipt_payload(order)["supplier_gstin"], "frozen supplier")

    def test_a_desk_receipt_cannot_claim_money_from_the_future(self):
        with self.assertRaises(ValidationError) as raised:
            _receipt("cash", "", timezone.now() + timedelta(hours=1))
        self.assertEqual(raised.exception.status_code, 400)
        self.assertEqual(raised.exception.detail["received_at"][0].code, "invalid")

    def test_receipt_view_uses_the_space_pii_window_for_the_guest_name(self):
        target = "apps.shop.views_staff_orders"
        order = SimpleNamespace(makerspace=object(), makerspace_id=3)
        request = SimpleNamespace(user=object())
        for window_open, expected in ((False, MASK), (True, "Guest buyer")):
            with (
                self.subTest(window_open=window_open),
                patch(f"{target}.order_for", return_value=order),
                patch(f"{target}.require_feature"),
                patch(f"{target}.pii_visible", return_value=window_open) as visible,
                patch("apps.shop.receipts.receipt_payload", return_value={"buyer_name": "Guest buyer"}),
                patch(f"{target}.ShopReceiptSerializer", side_effect=lambda payload: SimpleNamespace(data=payload)),
            ):
                response = ShopOrderReceiptView().get(request, pk=9)
                self.assertEqual((response.status_code, response.data["buyer_name"]), (200, expected))
                visible.assert_called_once_with(request.user, 3)

    def test_an_odd_gst_rate_is_frozen_with_both_component_rates(self):
        row = {"rate_bps": 1801, "hsn_code": "1234", "taxable": Decimal("82"), "tax": Decimal("18")}
        with (
            patch("apps.shop.tax_lines._policy", return_value=object()),
            patch("apps.shop.tax_lines._base", return_value={"mode": "gst_india", "supply_type": "intra"}),
        ):
            _, snapshot = frozen_tax(object(), [row], Decimal("100"), "inr")
        self.assertEqual({part["code"]: part["rate_bps"] for part in snapshot["figures"]["components"]},
                         {"cgst": 900, "sgst": 901})

    def test_order_list_uses_the_payment_status_from_the_query(self):
        with patch("apps.shop.orders_core.order_payment") as lookup:
            for status, expected in (("paid_offline", "paid_offline"), (None, "none")):
                order = SimpleNamespace(payment_status_for_list=status)
                self.assertEqual(ShopStaffOrderSerializer().get_payment_status(order), expected)
            lookup.assert_not_called()

    def test_invalid_report_dates_do_not_trigger_an_unbounded_export(self):
        with (
            patch("apps.shop.views_staff_pos.staff_space", return_value=SimpleNamespace(pk=1, timezone="UTC")),
            patch("apps.makerspaces.member_unit_scope.require_space_wide"),
            patch("apps.operations.reports_shop.shop_summary") as summary,
        ):
            for value in ("invalid", "2026-02-30", "9999-12-31"):
                response = ShopReportView().get(SimpleNamespace(user=object(), query_params={"to": value}), 1)
                self.assertEqual((response.status_code, response.data["code"]), (400, "invalid_date"))
        summary.assert_not_called()

    def test_shop_filters_use_an_empty_query_for_invalid_numeric_ids(self):
        request = SimpleNamespace(user=object(), query_params={"makerspace_id": "²", "variant_id": "²"})
        with (
            patch("apps.shop.views_member.my_orders") as orders,
            patch("apps.shop.views_member.PageNumberPagination") as pagination,
            patch("apps.shop.views_staff_catalogue.staff_space"),
            patch("apps.shop.views_staff_catalogue.ShopStockMovement") as movement,
            patch("apps.shop.views_staff_catalogue.page") as page,
        ):
            pagination.return_value.paginate_queryset.return_value = []
            MemberShopOrderListView().get(request)
            ShopMovementListView().get(request, makerspace_id=1)

        members = orders.return_value
        stocks = movement.objects.filter.return_value.select_related.return_value
        members.filter.assert_not_called()
        stocks.filter.assert_not_called()
        self.assertIs(pagination.return_value.paginate_queryset.call_args.args[0], members.none.return_value.order_by.return_value)
        self.assertIs(page.call_args.args[1], stocks.none.return_value)
