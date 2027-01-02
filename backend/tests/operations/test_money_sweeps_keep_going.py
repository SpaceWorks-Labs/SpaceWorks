"""One loan or one space that fails never keeps a money sweep from the ones behind it."""
from datetime import timedelta
from decimal import Decimal

import pytest
from cryptography.fernet import Fernet
from django.utils import timezone

from apps.operations import sweep_isolation

pytestmark = pytest.mark.django_db


def test_a_loan_whose_charge_fails_does_not_hold_up_the_other_loans(monkeypatch, settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    from apps.hardware_requests import loan_charges_issue
    from apps.hardware_requests.models import HardwareRequest
    from apps.hardware_requests.tasks_loans import sweep_missing_loan_charges
    from tests.hardware_requests.test_loan_payments import loan_space
    from tests.return_helpers import make_issued_request, make_product

    space, staff = loan_space("keep-going-loans", loan_deposit_mode="fixed", loan_deposit_amount=Decimal("5"))
    loans = [make_issued_request(space, staff, [(make_product(space, name=f"Drill {number}"), 1)])
             for number in range(3)]
    HardwareRequest.objects.update(issued_at=timezone.now() - timedelta(hours=1))
    served = []

    def charge(loan_id, _actor):
        if loan_id == loans[1].pk:
            raise RuntimeError("broken loan")
        served.append(loan_id)

    monkeypatch.setattr(loan_charges_issue, "on_request_issued", charge)
    with sweep_isolation.collect() as failures:
        sweep_missing_loan_charges()
    assert served == [loans[0].pk, loans[2].pk]
    assert failures.summary == "failed=1 job=loans.missing_charges first_error=RuntimeError"


def test_a_space_whose_overdue_check_fails_does_not_hold_up_the_others(monkeypatch):
    from apps.managed_hosting import availability, billing
    from apps.space_controls.models import SpaceControlState
    from tests.return_helpers import make_space

    spaces = [make_space(f"overdue-{number}") for number in range(3)]
    for space in spaces:
        SpaceControlState.objects.update_or_create(makerspace=space, defaults={
            "read_only_at": timezone.now(), "read_only_source": SpaceControlState.ReadOnlySource.PAYMENT_OVERDUE})
    monkeypatch.setattr(availability, "plans_enabled", lambda: True)

    def check(space_id, *_args, **_kwargs):
        if space_id == spaces[1].pk:
            raise RuntimeError("broken space")
        return object()

    monkeypatch.setattr(billing, "_reconcile_overdue", check)
    with sweep_isolation.collect() as failures:
        assert billing.enforce_overdue() == 2
    assert failures.summary == "failed=1 job=hosting.overdue_enforcement first_error=RuntimeError"
