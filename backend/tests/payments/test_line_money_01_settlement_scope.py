import pytest
from django.urls import reverse
from rest_framework.exceptions import NotFound

from apps.payments.models import ManualSettlement, RefundCase
from apps.payments.reconciliation import mark_offline
from apps.payments.refund_case_access import get_visible_case, visible_cases
from tests.parity_0120.o_b3p2.test_unit_money_and_leagues_o_b3p2 import _charge, _setup
from tests.return_helpers import authenticated_client, settlement_details


@pytest.mark.django_db
def test_settlement_amendment_conceals_receipts_from_another_unit():
    space, manager, actor, (inside, outside, _), _ = _setup("line-money-amend")
    mine, theirs = _charge(space, inside), _charge(space, outside)
    for payment in (mine, theirs):
        mark_offline(payment, manager, settlement_details(reference="original"))
    client = authenticated_client(actor)
    body = {"settlement": settlement_details(reference="corrected")}
    body["settlement"]["received_at"] = body["settlement"]["received_at"].isoformat()

    def amend(payment_id):
        return client.post(reverse("payment-settlement-amend", args=[space.pk, payment_id]),
                           data=body, format="json")

    rejected = amend(theirs.pk)
    missing = amend(0)
    assert (rejected.status_code, rejected.json()["code"]) == (404, "not_found")
    assert rejected.json() == missing.json()
    assert ManualSettlement.effective_for(theirs).reference == "original"
    assert amend(mine.pk).status_code == 200
    assert ManualSettlement.effective_for(mine).reference == "corrected"


@pytest.mark.django_db
def test_refund_case_list_and_detail_apply_the_payer_unit_scope():
    space, _, actor, (inside, outside, _), _ = _setup("line-money-refund-scope")
    mine = RefundCase.objects.create(payment=_charge(space, inside), kind=RefundCase.Kind.REQUEST,
                                     area=RefundCase.Area.MEMBERSHIP)
    theirs = RefundCase.objects.create(payment=_charge(space, outside), kind=RefundCase.Kind.REQUEST,
                                       area=RefundCase.Area.MEMBERSHIP)

    assert list(visible_cases(actor, space.pk).values_list("pk", flat=True)) == [mine.pk]
    assert get_visible_case(actor, space.pk, mine.pk).pk == mine.pk
    with pytest.raises(NotFound) as hidden:
        get_visible_case(actor, space.pk, theirs.pk)
    with pytest.raises(NotFound) as missing:
        get_visible_case(actor, space.pk, 0)
    assert (hidden.value.status_code, hidden.value.get_codes()) == (404, "not_found")
    assert hidden.value.detail == missing.value.detail
