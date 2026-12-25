"""persona-fx-shop-funds F9: a returned gift is not money raised (no database)."""
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from apps.payments.donations import views_public
from apps.payments.donations.net import kept
from apps.payments.donations.views_staff_area import donors


def test_the_public_bar_takes_returned_money_off():
    rows = MagicMock()
    rows.values_list.return_value = [(1, Decimal("100.00")), (2, Decimal("50.00"))]
    with patch("apps.payments.donations.models_donations.Donation.objects.filter", return_value=rows), \
            patch.object(views_public, "returned_amounts", return_value={1: Decimal("100.00"), 2: Decimal("20.00")}):
        assert views_public.raised(SimpleNamespace(makerspace_id=9, currency="inr")) == Decimal("30.00")


def test_a_gift_returned_in_full_is_no_gift_in_the_donor_list():
    def gift(pk, amount):
        return SimpleNamespace(pk=pk, donor_id=7, donor_email="", donor_name="A", amount=Decimal(amount),
                               currency="inr", status="paid", recognize_publicly=True, created_at=pk)
    rows = donors([gift(1, "100"), gift(2, "50")], set(), masked=False, returned={1: Decimal("100")})
    assert rows[0]["gift_count"] == 1 and rows[0]["totals"] == {"inr": "50"}


def test_more_returned_than_given_is_never_negative():
    assert kept(Decimal("10"), Decimal("12")) == 0


def test_desk_gifts_without_an_email_stay_separate_givers():
    def gift(pk, name):
        return SimpleNamespace(pk=pk, donor_id=None, donor_email="", donor_name=name, amount=Decimal("5"),
                               currency="inr", status="paid", recognize_publicly=False, created_at=pk)
    rows = donors([gift(1, "Asha"), gift(2, "Ben")], set(), masked=False)
    assert [row["name"] for row in rows] == ["Ben", "Asha"]
    assert all(row["is_guest"] and row["gift_count"] == 1 for row in rows)
