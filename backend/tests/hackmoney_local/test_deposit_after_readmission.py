"""A cancellation that was taken back decides nothing about the deposit (PostgreSQL)."""
from decimal import Decimal

import pytest

from apps.events.judging import deposits
from apps.events.models import EventRegistration
from apps.payments.models import Payment, RefundCase
from apps.payments.services_refund_decisions import decline_case
from tests.hackmoney_local.helpers import world  # noqa: F401
from tests.hackmoney_local.test_deposits import deposit, deposits_on, place

pytestmark = pytest.mark.django_db


def test_the_deposit_of_a_readmitted_person_who_came_is_returned(world):  # noqa: F811
    deposits_on(world)
    row = place(world)
    payment = deposit(row)
    Payment.objects.filter(pk=payment.pk).update(status="paid_offline")
    deposits._close(world.event.pk, world.manager, [(payment.pk, row.pk)], "registration_cancelled")
    assert deposits.plan(world.event)[0]["outcome"] == "none"  # staff decide the cancellation

    assert deposits.raise_deposit(row, world.manager).pk == payment.pk
    EventRegistration.objects.filter(pk=row.pk).update(status="attended")
    assert deposits.plan(world.event)[0]["outcome"] == "return"

    deposits._close(world.event.pk, world.manager, [(payment.pk, row.pk)], "deposit_returned")
    assert deposits.plan(world.event)[0]["outcome"] == "none"
    assert RefundCase.objects.get(payment=payment, status="open").due_amount == Decimal("500.00")

    # Staff decline it: that is the decision. It is stored as a request, because the voided case was there first.
    decline_case(RefundCase.objects.get(payment=payment, status="open"), actor=world.manager, note="They left early.")
    assert deposits.plan(world.event)[0]["outcome"] == "none"
    assert deposits._decisions().filter(payment=payment).exists()
