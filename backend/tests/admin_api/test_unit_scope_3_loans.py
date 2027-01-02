"""unit-scope-3 F5 and backend-B25 L2 (decision 2242): loan money needs the borrower in the unit.

The cases marked `django_db` need PostgreSQL; the others do not.
"""
from types import SimpleNamespace as NS

import pytest
from django.http import Http404

from apps.makerspaces import member_unit_scope as scope
from tests.admin_api.unit_scope_3_support import (  # noqa: F401
    A, ACTOR, MONEY, limits, three,
)


def test_loan_money_asks_for_the_borrower(monkeypatch):
    from apps.payments import views_loan_charges as loans
    loan = NS(makerspace_id=7, requester_id=55)
    monkeypatch.setattr(loans, "_request", lambda *args, **kwargs: loan)
    seen = []
    monkeypatch.setattr(scope, "require_user_in_scope", lambda *args: seen.append(args))
    assert loans._money_request(ACTOR, 7, 1, None) is loan
    assert seen == [(ACTOR, 7, 55, A.RETURN_REQUEST)]


def test_the_waiver_service_asks_for_the_borrower_itself(limits, monkeypatch):
    from apps.payments.pricing import waivers
    seen = []
    monkeypatch.setattr(scope, "require_user_in_scope", lambda *args: seen.append(args))
    waivers._authorize(ACTOR, NS(makerspace_id=7, requester_id=55))
    assert seen == [(ACTOR, 7, 55, A.RETURN_REQUEST)]


@pytest.mark.django_db(transaction=True)
def test_no_waiver_row_refund_case_or_damage_debt_lands_on_another_units_borrower():
    from apps.hardware_requests.loan_charges_damage import charge_accountability
    from apps.payments.models import LoanFeeWaiver, Payment, RefundCase
    from apps.payments.pricing.waivers import waive_loan
    from tests.return_helpers import make_issued_request, make_product
    world, _lead, _boss, _unlimit = three("us3-paid", *MONEY)
    loan = make_issued_request(world.space, world.boss, [(make_product(world.space), 1)])
    loan.requester = world.far.user
    loan.save(update_fields=["requester"])
    # Paid already, so nothing here passes through the per-payment unit check in `reconciliation.waive`.
    Payment.objects.create(makerspace=world.space, subject_type="loan_late_fee", subject_id=loan.pk,
                           member=world.far.user, amount="4.00", currency="usd", created_by=world.boss,
                           status=Payment.Status.PAID_OFFLINE)
    row = NS(pk=1, makerspace_id=world.space.pk, request_id=loan.pk, issue_type="missing")
    with pytest.raises(Http404):
        waive_loan(loan, world.lead, reason="Goodwill")
    with pytest.raises(Http404):
        charge_accountability(row, world.lead, amount="5.00")
    assert not LoanFeeWaiver.objects.exists() and not RefundCase.objects.exists()
    assert Payment.objects.count() == 1
    assert len(waive_loan(loan, world.boss, reason="Goodwill")["refund_case_ids"]) == 1


@pytest.mark.django_db(transaction=True)
def test_loan_waivers_and_charges_need_the_borrower_in_the_unit():
    from tests.return_helpers import make_issued_request, make_product
    world, lead, boss, unlimit = three("us3-loan", *MONEY)
    loan = make_issued_request(world.space, world.boss, [(make_product(world.space), 1)])
    charges = world.url("loan-charges", request_id=loan.pk)
    waive = charges.replace("/charges", "/fee-waivers")
    for borrower, outside in ((world.far.user, True), (world.near.user, False)):
        loan.requester = borrower
        loan.save(update_fields=["requester"])
        seen = lead.get(charges)  # reading stays with the area role (963)
        assert seen.status_code == 200 and seen.json()["borrower_outside_unit"] is outside
        assert seen.json()["can_waive"] is not outside
        assert boss.get(charges).json()["borrower_outside_unit"] is False
        answer = lead.post(waive, {"reason": "Goodwill"}, format="json")
        assert answer.status_code == (404 if outside else 201), answer.content
    loan.requester = world.far.user
    loan.save(update_fields=["requester"])
    unlimit()
    assert lead.get(charges).json()["borrower_outside_unit"] is False
