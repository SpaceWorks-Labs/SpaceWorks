"""B14-F1 over HTTP: saving a plan without changing its price opens no refund case."""
from decimal import Decimal

import pytest

from apps.payments.price_drop import triggers

pytestmark = pytest.mark.django_db


def test_resending_the_same_price_does_not_run_the_price_drop_finder(monkeypatch):
    from apps.makerspaces.models import Makerspace, MembershipPlan
    from tests.return_helpers import authenticated_client, make_member, make_space

    space = make_space("b14-plan-price")
    Makerspace.objects.filter(pk=space.pk).update(enabled_modules=[*space.enabled_modules, "membership"])
    staff = make_member("b14-plan-price-staff", space)
    plan = MembershipPlan.objects.create(makerspace=space, name="Yearly", slug="yearly", amount=Decimal("1000"),
                                         currency="usd")
    calls = []
    monkeypatch.setattr(triggers, "after_plan_price", lambda actor, row: calls.append(row.pk))
    client = authenticated_client(staff)
    url = f"/api/v1/admin/membership-plans/{plan.pk}"

    assert client.patch(url, {"name": "Annual", "amount": "1000.00"}, format="json").status_code == 200
    assert calls == []
    assert client.patch(url, {"amount": "900.00"}, format="json").status_code == 200
    assert calls == [plan.pk]
