"""aud-security-3-r4 F2: a pass is accepted only at the price and under the name the person read (no database)."""
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace as Row

import pytest

from apps.makerspaces import guest_pass_staff_invites as offers
from apps.makerspaces.serializers_guest_invites import GuestInvitationAcceptSerializer


def _row(amount="5", currency="EUR", name="Day", free=False):
    product = None if free else Row(name=name, amount=Decimal(amount), currency=currency)
    return Row(id=7, day=date(2026, 12, 30), valid_until=datetime(2026, 12, 31, tzinfo=timezone.utc), sponsor=None,
               product=product, product_id=None if free else 3, makerspace=None)


def _read(**body):
    data = GuestInvitationAcceptSerializer(data=body)
    assert data.is_valid(), data.errors
    return {"product_name": None, **data.validated_data}


READ = {"amount": "5.00", "currency": "EUR", "product_name": "Day"}


@pytest.mark.parametrize(("row", "read"), [
    (_row(), READ), (_row(), {"amount": "5", "currency": "eur"}), (_row(free=True), {}),
    (_row(free=True), {"amount": "0", "currency": "", "product_name": ""}), (_row(amount="0"), {})])
def test_the_offer_the_person_read_is_accepted(row, read):
    offers._require_as_read(row, **_read(**read))


@pytest.mark.parametrize(("row", "read"), [
    (_row(amount="9"), READ), (_row(currency="USD"), READ), (_row(name="Other"), READ), (_row(), {}),
    (_row(), {"amount": "5.00"}), (_row(free=True), READ), (_row(amount="4"), READ)])
def test_any_other_offer_answers_409_with_the_present_one(row, read):
    with pytest.raises(offers.OfferChanged) as refused:
        offers._require_as_read(row, **_read(**read))
    assert (refused.value.status_code, refused.value.error_code) == (409, "offer_changed")
    assert refused.value.detail["offer"]["product_name"] == (row.product.name if row.product else "")
