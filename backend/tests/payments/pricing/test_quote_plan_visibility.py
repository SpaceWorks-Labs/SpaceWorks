"""The public price preview quotes only plans the space shows (aud-security-3 PM-F2)."""

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.makerspaces.models import MakerspaceMembershipSettings, MembershipPlan
from tests.payments.pricing.helpers import D, client, member, pricing_space
from tests.payments.pricing.test_quote_api import url

pytestmark = pytest.mark.django_db


def plan(space, name, **extra):
    return MembershipPlan.objects.create(makerspace=space, name=name, amount=D("20.00"), currency="usd", **extra)


def quote(space, row, caller=None):
    return (caller or APIClient()).post(url(space), {"domain": "membership", "plan_id": row.pk}, format="json")


def test_unlisted_and_archived_plans_look_absent():
    space, _ = pricing_space("quote-plans")
    listed = plan(space, "Regular", is_public=True)
    unlisted = plan(space, "Founders", is_public=False)
    archived = plan(space, "Old rate", is_public=True, archived_at=timezone.now())
    assert quote(space, listed).status_code == 200
    for hidden in (unlisted, archived):
        response = quote(space, hidden)
        assert response.status_code == 404 and hidden.name not in str(response.data)
        assert quote(space, hidden, client(member(space))).status_code == 404


def test_the_join_pages_default_plan_stays_quotable():
    space, _ = pricing_space("quote-default-plan")
    default = plan(space, "Standard", is_public=False)
    MakerspaceMembershipSettings.objects.update_or_create(
        makerspace=space, defaults={"default_plan": default, "configured": True})
    assert quote(space, default).status_code == 200


def test_a_joining_quote_uses_the_plans_own_fee():
    """persona-fx-membership-r2 F1: the space's fee never stands beside a plan that sets its own."""
    space, _ = pricing_space("quote-own-fee")
    MakerspaceMembershipSettings.objects.update_or_create(
        makerspace=space, defaults={"configured": True, "joining_fee": D("5.00"), "joining_fee_currency": "usd"})
    for name, fee, total in (("Own", D("25.00"), "45.00"), ("None", D("0.00"), "20.00"), ("Space", None, "25.00")):
        row = plan(space, name, is_public=True, joining_fee=fee)
        answer = APIClient().post(url(space), {"domain": "membership", "plan_id": row.pk, "joining": True}, format="json")
        assert answer.status_code == 200 and D(str(answer.data["quote"]["total"])) == D(total)
