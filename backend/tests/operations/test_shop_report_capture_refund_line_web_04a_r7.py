"""line-web-04a-r7 F2: a refund of a separate capture gives back money that came in on top of the charge. That
money was never in sales, so the shop reports leave the refund out; the finance report still shows it. DB-free: the
real `shop_refunds` builds its query on a stubbed manager."""

from unittest import mock

from apps.operations import reports_shop


def test_shop_refunds_ask_only_for_refunds_of_the_charge_itself():
    with mock.patch("apps.payments.models.Refund.objects.filter") as refunds:
        reports_shop.shop_refunds(object(), None)
    assert refunds.call_args.kwargs["capture_payment_key"] == ""
