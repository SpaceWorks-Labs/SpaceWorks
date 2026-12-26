from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import DatabaseError, connections, transaction

from apps.core.db import sqlstate
from apps.payments import reconciliation
from apps.payments.models import Payment
from apps.payments.pricing.waivers import waive_loan
from tests.payments.pricing.helpers import pricing_space
from tests.payments.pricing.test_loan_fee_waivers import charge
from tests.return_helpers import make_issued_request, make_product


@pytest.mark.django_db(transaction=True)
def test_waiver_locks_payment_before_branching_on_its_status(monkeypatch):
    space, manager = pricing_space("line-money-waiver-lock")
    loan = make_issued_request(space, manager, [(make_product(space), 1)])
    payment = charge(space, loan, Payment.SubjectType.LOAN_RENTAL, "20")
    waive = reconciliation.waive

    def probe_payment_lock():
        try:
            with pytest.raises(DatabaseError) as locked, transaction.atomic():
                Payment.objects.select_for_update(nowait=True).get(pk=payment.pk)
            return sqlstate(locked.value)
        finally:
            connections.close_all()

    def waive_after_probe(row, actor):
        with ThreadPoolExecutor(max_workers=1) as executor:
            assert executor.submit(probe_payment_lock).result(timeout=10) == "55P03"
        return waive(row, actor)

    monkeypatch.setattr(reconciliation, "waive", waive_after_probe)
    result = waive_loan(loan, manager, components=["rental"], reason="Goodwill")

    payment.refresh_from_db()
    assert payment.status == Payment.Status.WAIVED
    assert result["waived_payment_ids"] == [payment.pk]
