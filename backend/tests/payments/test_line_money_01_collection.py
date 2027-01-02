from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.payments import cash_handover
from apps.payments.area_queue import summary
from apps.payments.models import LedgerEntry, Payment, PaymentClaim
from tests.l5_local.helpers import setup
from tests.return_helpers import make_accepted_request, make_product

pytestmark = pytest.mark.django_db


def test_area_summary_adds_overdue_payments_and_claims_across_subject_types():
    space, manager, _ = setup("line-money-area-summary")
    loan = make_accepted_request(space, make_product(space), 1)
    payer = loan.requester
    now = timezone.now()
    for subject_type in (Payment.SubjectType.LOAN_DEPOSIT, Payment.SubjectType.LOAN_LATE_FEE):
        payment = Payment.objects.create(
            makerspace=space, member=payer, subject_type=subject_type, subject_id=loan.pk,
            amount=Decimal("12.00"), currency="usd", due_at=now - timedelta(days=2), created_by=manager,
        )
        PaymentClaim.objects.create(
            makerspace=space, payment=payment, claimant=payer, reference=subject_type,
            paid_on=now.date(), amount=payment.amount, currency=payment.currency,
        )

    assert summary(manager, space, now) == [
        {"area": "lending", "pending": 2, "overdue": 2, "claims": 2, "owed": {"usd": "24.00"}},
    ]


def test_cash_handover_audit_failure_rolls_back_the_transfer(monkeypatch):
    space, manager, _ = setup("line-money-handover")

    def fail(*args, **kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(cash_handover, "audit", SimpleNamespace(record=fail))
    with pytest.raises(RuntimeError, match="audit unavailable"):
        cash_handover.record_cash_handover(
            actor=manager, space=space, collector=manager, amount=Decimal("12.00"),
            currency="usd", note="Till transfer",
        )

    assert not LedgerEntry.objects.filter(makerspace=space, source_kind=cash_handover.SOURCE_KIND).exists()
