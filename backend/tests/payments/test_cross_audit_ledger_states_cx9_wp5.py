"""Exact terminal-state and built-in-role refusals preserve the cash book."""
from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.payments.models import ManualSettlement, Payment
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_object_helpers import client_for
from tests.payments.ledger_fixtures_cx11b_g5 import seed
from tests.payments.route_support_cx11b_g5 import no_domain_writes, personal_client
from tests.return_helpers import settlement_payload

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]
ROLES = ["space_manager", "inventory_manager", "machine_manager", "event_manager", "booking_manager",
         "handover", "technician", "shop_manager", "fundraising", "member"]


def snapshot():
    return tuple(list(model.objects.order_by("pk").values()) for model in (Payment, ManualSettlement, AuditLog))


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("status", ["paid_offline", "paid_online", "waived", "canceled"])
@pytest.mark.parametrize("action", ["mark-offline", "waive"])
def test_terminal_payment_cannot_transition_or_append_receipt(native, status, action):
    s = seed(native)
    Payment.objects.filter(pk=s.payment.pk).update(status=status)
    before = snapshot()
    body = settlement_payload() if action == "mark-offline" else {}
    with no_domain_writes():
        result = s.client.post(f"/api/v1/admin/makerspace/{s.space.pk}/payments/{s.payment.pk}/{action}",
                               body, format="json")
    assert (result.status_code, result.json()["code"]) == (409, "payment_terminal")
    assert result.json()["payment_ids"] == [s.payment.pk]
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("role", ROLES)
def test_membership_cash_settlement_needs_its_own_authority_for_every_builtin(native, role):
    s = seed(False)
    actor = staff_account(s.space, "wp5-cash-" + role, role)
    caller = personal_client(actor, s.space, native) if role == "member" else client_for(actor, s.space, native)
    before = snapshot()
    url = f"/api/v1/admin/makerspace/{s.space.pk}/payments/{s.payment.pk}/mark-offline"
    if role == "space_manager":
        first = caller.post(url, settlement_payload(reference="سند 🔧"), format="json")
        assert first.status_code == 200
        receipt = ManualSettlement.objects.get(payment=s.payment)
        assert (receipt.amount, receipt.currency, receipt.reference, receipt.recorded_by_id) == (
            Decimal("100"), "inr", "سند 🔧", actor.pk)
        assert AuditLog.objects.filter(action="payment.paid_offline", target_id=str(s.payment.pk)).count() == 1
        before = snapshot()
        with no_domain_writes():
            replay = caller.post(url, settlement_payload(), format="json")
        assert (replay.status_code, replay.json()["code"]) == (409, "payment_terminal")
    else:
        with no_domain_writes():
            refused = caller.post(url, settlement_payload(), format="json")
        assert (refused.status_code, refused.json()["code"]) == (403, "permission_denied")
    assert snapshot() == before
