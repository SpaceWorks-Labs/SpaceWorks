"""The payment subject registry cannot outgrow the real loan-charge rail matrix."""
from decimal import Decimal
from unittest.mock import Mock

import pytest

from apps.payments.models import Payment
from tests.hardware_requests import test_mod1b_loan_money_rail as rail_matrix
from tests.hardware_requests.test_loan_payments import quiet_storage_and_stripe  # noqa: F401
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_request_workflow,
              pytest.mark.area_lending, pytest.mark.area_guest_handover]
EXPECTED = {"loan_deposit": Decimal("5.00"), "loan_rental": Decimal("3.00"),
            "loan_late_fee": Decimal("15.00"), "loan_damage": Decimal("4.00"),
            "loan_lost": Decimal("9.00")}
SUBJECTS = frozenset(value for value in Payment.SubjectType.values if value.startswith("loan_"))


def test_every_registered_loan_charge_subject_has_a_behavioral_case():
    assert SUBJECTS == set(EXPECTED)


def lost_charge(space, actor, callbacks):
    loan = rail_matrix.damaged_return(space, actor, rail_matrix.make_product(space),
        damaged=0, missing=1, callbacks=callbacks)
    accountability = rail_matrix.RequesterAccountability.objects.get(request=loan)
    with callbacks(execute=True):
        response = rail_matrix.client(actor).post(rail_matrix.charge_url(space, loan, accountability),
            {"amount": "9.00"}, format="json")
    return response, accountability


@pytest.mark.parametrize("rail", [False, True], ids=["unclaimed", "online"])
def test_all_registered_loan_charges_have_exact_rows_amounts_currency_and_provider(
        rail, monkeypatch, django_capture_on_commit_callbacks):
    checkout = Mock()
    monkeypatch.setattr(rail_matrix.loan_charges_common, "create_checkout", checkout)
    # Reuse the real issue/return/accountability matrix; no second copy of its
    # setup or financial decisions. It also asserts each seam's exact audit count.
    rail_matrix.test_each_loan_charge_follows_the_rail_switch_exactly(
        rail, checkout, django_capture_on_commit_callbacks)
    damage = Payment.objects.get(subject_type="loan_damage")
    response, accountability = lost_charge(damage.makerspace, damage.created_by, django_capture_on_commit_callbacks)
    assert response_pair(response) == (200, None)
    assert Payment.objects.get(subject_type="loan_lost").subject_id == accountability.pk
    assert rail_matrix.AuditLog.objects.filter(action="loan.lost_charged", meta__accountability_id=accountability.pk).count() == 1
    rows = list(Payment.objects.order_by("subject_type").values_list(
        "subject_type", "amount", "currency", "provider", "status"))
    # The test fixtures create already-issued loans. Return recovers the missed checkout-time rental
    # for each of the late, damaged and lost loans, in addition to the rental charged at issue above.
    expected_subjects = sorted([*SUBJECTS, "loan_rental", "loan_rental", "loan_rental"])
    assert rows == [(subject, EXPECTED[subject], "usd", "stripe" if rail else "unclaimed", "pending")
                    for subject in expected_subjects]
    assert checkout.call_count == (len(expected_subjects) if rail else 0)


@pytest.mark.parametrize("disabled", ["charges.enabled", "charges.loans"])
def test_master_and_domain_off_leave_no_registered_loan_charge_or_checkout(
        disabled, monkeypatch, django_capture_on_commit_callbacks):
    checkout = Mock()
    monkeypatch.setattr(rail_matrix.loan_charges_common, "create_checkout", checkout)
    rail_matrix.test_charges_off_records_no_loan_money_and_never_blocks_the_handover(
        disabled, checkout, django_capture_on_commit_callbacks)
    from apps.accounts.models import User
    actor = User.objects.get(username="mod1b-off-m-" + disabled)
    from apps.makerspaces.models import Makerspace
    space = Makerspace.objects.get(slug="mod1b-off-" + disabled)
    response, _ = lost_charge(space, actor, django_capture_on_commit_callbacks)
    assert response_pair(response) == (404, "charges_off")
    assert list(Payment.objects.filter(subject_type__in=SUBJECTS).values_list("pk", flat=True)) == []
    checkout.assert_not_called()
