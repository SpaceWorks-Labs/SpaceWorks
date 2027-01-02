"""Cash refunds replay an existing receipt without recording a second money event."""
from decimal import Decimal

import pytest
from django.urls import reverse
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.adapters.d02_telemetry import for_request
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.inventory_census_D07 import answer

from apps.audit.models import AuditLog
from apps.hardware_requests import workflow
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.payments.models import Payment, Refund
from apps.payments.reconciliation import mark_offline
from tests.payments.test_offline_refunds import cash_deposit, payload
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import (
    make_member,
    make_product,
    make_space,
    settlement_details,
)

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_payments_ledger, pytest.mark.area_audit]
CASES = (
    "apps.payments.views_refunds_offline.PaymentOfflineRefundView:POST",
    "apps.payments.views_refunds_offline.PaymentDepositReleaseView:POST",
)
OFFLINE = "payment-reconciliation-refund-offline"
RELEASE = "payment-deposit-release"


def closed_deposit():
    space = make_space("d02-release-deposit")
    actor = make_member("d02-release-staff", space)
    borrower = community_member(space, "d02-release-borrower").user
    loan = HardwareRequest.objects.create(makerspace=space, requester=borrower, requester_username=borrower.username,
                                         status=HardwareRequest.Status.PENDING_APPROVAL)
    HardwareRequestItem.objects.create(request=loan, product=make_product(space), requested_quantity=1)
    accepted = workflow.accept_request(actor, loan)
    closed = workflow.cancel_request(actor, accepted, by_owner=False, reason="Reservation withdrawn at the desk")
    assert closed.status == HardwareRequest.Status.CANCELLED
    payment = Payment.objects.create(makerspace=space, subject_type=Payment.SubjectType.LOAN_DEPOSIT,
                                     subject_id=closed.pk, member=closed.requester, created_by=actor,
                                     amount=Decimal("10.00"), currency="usd")
    mark_offline(payment, actor, settlement_details())
    return space, actor, payment


@pytest.mark.parametrize("route", [OFFLINE, RELEASE])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_cash_refund_replays_the_receipt_and_changed_amount_conflicts(route, transport):
    space, actor, payment = closed_deposit() if route == RELEASE else cash_deposit("d02-offline-cash")
    world = world_for(space, actor, payment=payment)
    path = reverse(route, args=[space.pk, payment.pk])
    values = payload(reference="D02 receipt")
    request = prepare_replay(world, path, transport=transport, values=values)
    request.telemetry = for_request(world, path, request.prepared.world.native_grant)
    different = request.changed({"amount": "4.01"})
    assert request.headers["HTTP_IDEMPOTENCY_KEY"] == different.headers["HTTP_IDEMPOTENCY_KEY"]
    refunds = Refund.objects.filter(payment=payment)
    payment_row = Payment.objects.filter(pk=payment.pk)
    original = payment_row.values().get()
    audits = AuditLog.objects.filter(makerspace=space, actor=actor, action="payment.refund_recorded",
                                    target_id=str(payment.pk))
    assert refunds.count() == audits.count() == 0

    first = request.send()
    assert answer(first) == (200, None), first.data
    assert (first.data["id"], Decimal(first.data["refunded_amount"])) == (payment.pk, Decimal("4.00"))
    refund = refunds.get()
    assert (refund.amount, refund.currency, refund.provider, refund.status, refund.method, refund.reference) == (
        Decimal("4.00"), "usd", "manual", "succeeded", "cash", "D02 receipt")
    meta = audits.get().meta
    assert (meta["payment_id"], meta["refund_id"], meta["amount"], meta["method"]) == (
        payment.pk, refund.pk, "4.00", "cash")
    assert len(meta["retry_key"]) == len(meta["retry_digest"]) == 64
    assert payment_row.values().get() == original

    before = request.effects()
    replay = request.send()
    assert answer(replay) == (200, None) and replay.data == first.data
    assert "Idempotency-Replayed" not in first.headers and replay.headers["Idempotency-Replayed"]
    conflict = different.send()
    assert answer(conflict) == (409, "idempotency_key_reused"), conflict.data
    assert refunds.count() == audits.count() == 1
    unchanged(before)
