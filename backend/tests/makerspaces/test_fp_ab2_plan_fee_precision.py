from decimal import Decimal

import pytest
from django.urls import reverse

from apps.makerspaces.models import MembershipPlan
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(("currency", "amount", "status"), [
    ("jpy", "100.5", 400),
    ("usd", "10.25", 201),
    ("kwd", "1.250", 201),
])
def test_membership_plan_fee_respects_plan_currency(currency, amount, status):
    space = make_space("plan-precision")
    client = authenticated_client(make_member("plan-precision-manager", space))
    response = client.post(reverse("admin-membership-plans", args=[space.pk]), {
        "name": "Monthly", "interval": "monthly", "amount": amount, "currency": currency,
    }, format="json")

    assert response.status_code == status, response.data
    plans = MembershipPlan.objects.filter(makerspace=space)
    if status == 400:
        assert response.data["code"] == "invalid_amount_precision"
        assert response.data["field"] == ["amount"]
        assert not plans.exists()
    else:
        saved = plans.get(pk=response.data["id"])
        assert saved.currency == currency
        assert saved.amount == Decimal(amount)


@pytest.mark.parametrize("field", ["renewal_amount", "joining_fee"])
def test_changing_plan_currency_validates_existing_fees(field):
    space = make_space("plan-precision-change")
    client = authenticated_client(make_member("plan-precision-change-manager", space))
    plan = MembershipPlan.objects.create(
        makerspace=space, name="Monthly", interval="monthly", currency="usd", amount=100,
        **{field: Decimal("10.25")},
    )
    response = client.patch(reverse("admin-membership-plan-detail", args=[plan.pk]), {
        "currency": "jpy",
    }, format="json")

    assert response.status_code == 400, response.data
    assert response.data["code"] == "invalid_amount_precision"
    assert response.data["field"] == [field]
    plan.refresh_from_db()
    assert plan.currency == "usd"
    assert getattr(plan, field) == Decimal("10.25")
