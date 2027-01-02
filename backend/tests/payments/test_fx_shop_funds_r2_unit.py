"""persona-fx-shop-funds round 2: a gift's month, returned money, references and date limits (no database)."""
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

import pytest
from rest_framework import serializers

from apps.payments.donations import settlement
from apps.payments.donations.models import Donation
from apps.payments.donations.period import method_and_reference, period_bounds
from apps.payments.donations.serializers_staff import DonationSerializer

NOVEMBER = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)


def _marked(status, receipt_day):
    gift = MagicMock(status=Donation.Status.PENDING, pk=3)
    with patch.object(settlement, "transaction"), patch.object(settlement, "require_fundraising_locked"), \
            patch.object(settlement, "audit"), patch.object(Donation, "objects") as rows, \
            patch.object(settlement, "received_on_receipt", return_value=receipt_day), \
            patch("apps.payments.donations.tax_receipts.freeze") as freeze, \
            patch("apps.payments.donations.notices.notify_receipt"):
        rows.filter.return_value.values_list.return_value.first.return_value = 9
        locked = rows.select_related.return_value.select_for_update.return_value.filter
        locked.return_value.first.return_value = gift
        freeze.side_effect = lambda donation: {"paid_at": donation.paid_at}
        settlement.mark_gift(3, status)
    return gift


def test_an_offline_gift_belongs_to_the_day_on_its_receipt_and_so_does_its_tax_receipt():
    assert _marked("paid_offline", NOVEMBER).paid_at == NOVEMBER


def test_an_online_gift_is_received_when_it_is_paid():
    assert _marked("paid_online", NOVEMBER).paid_at != NOVEMBER


def test_a_corrected_receipt_moves_a_gift_and_nothing_else():
    with patch.object(Donation, "objects") as rows:
        settlement.follow_receipt_date(NS(subject_type="shop_order", subject_id=1, makerspace_id=2), NS())
        rows.filter.assert_not_called()
        settlement.follow_receipt_date(NS(subject_type="donation", subject_id=1, makerspace_id=2),
                                       NS(received_at=NOVEMBER))
        rows.filter.return_value.update.assert_called_once_with(paid_at=NOVEMBER)


def test_every_provider_gives_a_reference():
    def payment(pk, provider, stripe, external):
        return NS(pk=pk, status="paid_online", provider=provider, stripe_payment_intent_id=stripe,
                  external_payment_id=external)

    with patch("apps.payments.models.ManualSettlement.objects") as receipts:
        receipts.filter.return_value.values_list.return_value = []
        found = method_and_reference({1: payment(11, "stripe", "pi_1", "cs_1"),
                                      2: payment(12, "razorpay", "", "pay_2")})
    assert found == {1: ("stripe", "pi_1"), 2: ("razorpay", "pay_2")}


@pytest.mark.parametrize("name", ["from", "to"])
def test_the_last_possible_date_is_a_field_error(name):
    with pytest.raises(serializers.ValidationError) as refused:
        period_bounds(NS(timezone="Asia/Kolkata"), {name: "9999-12-31"})
    assert name in refused.value.detail


def test_a_gift_row_says_what_was_given_back():
    serializer = DonationSerializer(context={"returned": {5: Decimal("100.00")}})
    assert serializer.get_returned_amount(NS(pk=5)) == "100.00"
    assert serializer.get_returned_amount(NS(pk=6)) == "0"
