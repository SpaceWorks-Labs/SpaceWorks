"""P6-F1: the open-disputes list is ordered by evidence deadline, soonest first, undated last."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.payments.models import PaymentDispute
from tests.accounts.account_factories import make_staff
from tests.l5_local.helpers import dues
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.payments.account_helpers import make_payer

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]


def _dispute(space, payment, ident, *, status, due):
    return PaymentDispute.objects.create(makerspace=space, payment=payment, provider="stripe",
        provider_dispute_id=ident, amount=payment.amount, currency=payment.currency, status=status, evidence_due_at=due)


def test_open_disputes_are_listed_by_evidence_deadline_with_undated_last_and_all_keeps_every_status():
    space = live_space("p6f1-dispute-order", set(MODULE_KEYS))
    staff = make_staff(space, username="p6f1-finance", access_status="active")
    payer = make_payer("p6f1-payer", space)
    payment = dues(space, payer, provider="unclaimed")
    now = timezone.now()
    # Created in an order that differs from the deadline order, so the default ordering cannot pass by accident.
    undated = _dispute(space, payment, "dp_undated", status=PaymentDispute.Status.OPEN, due=None)
    late = _dispute(space, payment, "dp_late", status=PaymentDispute.Status.OPEN, due=now + timedelta(days=9))
    won = _dispute(space, payment, "dp_won", status=PaymentDispute.Status.WON, due=now + timedelta(days=1))
    soon = _dispute(space, payment, "dp_soon", status=PaymentDispute.Status.OPEN, due=now + timedelta(days=2))
    client = client_for(staff, space, False)
    url = reverse("dispute-list", kwargs={"makerspace_id": space.pk})

    opened = client.get(url, {"status": "open"})
    assert opened.status_code == 200, opened.data
    assert [row["id"] for row in opened.data["results"]] == [soon.pk, late.pk, undated.pk]

    everything = client.get(url)
    assert everything.status_code == 200, everything.data
    assert {row["id"] for row in everything.data["results"]} == {undated.pk, late.pk, won.pk, soon.pk}
    assert everything.data["count"] == 4
