"""A retried renewal returns the first due date and records one audit receipt."""
from dataclasses import replace
from datetime import datetime, timedelta
from hashlib import sha256

import pytest
from django.urls import reverse
from rest_framework.exceptions import ErrorDetail

from apps.audit.models import AuditLog
from apps.hardware_requests.models import PublicToolLoan
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network as no_network
from tests.census.inventory_census_D07 import answer
from tests.census.test_shop_census_D02 import observed
from tests.hardware_requests.loan_policy_helpers import setup_loan
from tests.return_helpers import make_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_lending, pytest.mark.area_audit]
CASES = (
    "apps.hardware_requests.renewal_views.MemberLoanRenewView:POST",
    "apps.hardware_requests.renewal_views.StaffLoanRenewView:POST",
)


@pytest.mark.parametrize("staff", [False, True], ids=["borrower", "staff"])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_loan_renewal_replays_one_audit_receipt_and_rejects_changed_body(staff, transport):
    space, borrower, _, _, loan, policy, _ = setup_loan("d02-renewal", linked=not staff)
    actor = make_member("d02-renewal-manager", space) if staff else borrower
    route = "hardware_requests:staff-loan-renew" if staff else "hardware_requests:member-loan-renew"
    path = reverse(route, args=[space.pk, loan.pk])
    request = observed(prepare_replay(world_for(space, actor, loan=loan), path, transport=transport))
    assert request.body is None
    key = request.headers["HTTP_IDEMPOTENCY_KEY"]
    audit = AuditLog.objects.filter(makerspace=space, actor=actor, action="request.renewed", target_id=str(loan.pk))
    old_due = loan.return_due_at
    assert not audit.exists()

    first = request.send()
    assert answer(first) == (200, None), first.data
    loan.refresh_from_db()
    due = old_due + timedelta(days=policy.loan_renewal_days)
    assert (loan.status, loan.return_due_at, loan.renewal_count) == ("issued", due, 1)
    assert (first.data["id"], datetime.fromisoformat(first.data["return_due_at"]), first.data["renewal_count"]) == (
        loan.pk, due, 1,
    )
    if not staff:
        assert PublicToolLoan.objects.get(request=loan).due_at == due
    receipt = audit.get()
    assert receipt.meta == {
        "old_return_due_at": old_due.isoformat(),
        "return_due_at": due.isoformat(),
        "renewal_count": 1,
        "staff": staff,
        "renewal_operation": sha256(key.encode()).hexdigest(),
    }

    before = request.effects()
    replay = request.send()
    assert answer(replay) == (200, None) and replay.data == first.data
    # The policy owns the due date. Exercise the actual HTTP rejection of an
    # added field under the same key even though the shared factory rejects it.
    changed = replace(request, prepared=replace(request.prepared, body={"renewal_days": 2}))
    refused = changed.send()
    assert answer(refused) == (400, None)
    assert refused.data == {"renewal_days": ErrorDetail("Unexpected field.", code="invalid")}
    assert refused.data["renewal_days"].code == "invalid"
    assert audit.get().pk == receipt.pk
    unchanged(before)
