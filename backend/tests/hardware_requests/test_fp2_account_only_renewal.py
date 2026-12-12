import pytest

from apps.audit.models import AuditLog
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
from apps.makerspaces.models import MakerspaceMembership
from tests.hardware_requests.loan_policy_helpers import setup_loan
from tests.hardware_requests.test_account_self_renewal import account_only, renew
from tests.return_helpers import make_user

pytestmark = pytest.mark.django_db


def test_account_only_borrower_can_renew_only_their_own_loan():
    space, member, membership, _, loan, policy, client = setup_loan("fp2-account-renewal")
    account_only(space)
    membership.delete()
    assert not MakerspaceMembership.objects.filter(makerspace=space, user=member).exists()
    policy.account_self_renewal = True
    policy.save(update_fields=["account_self_renewal"])
    other_member = make_user("fp2-other-borrower")
    other_loan = HardwareRequest.objects.create(
        makerspace=space, requester=other_member, requester_username=other_member.username,
        status=HardwareRequest.Status.ISSUED, issued_at=loan.issued_at, return_due_at=loan.return_due_at,
    )
    old_due = loan.return_due_at
    before = AuditLog.objects.count()

    refused = renew(client, space, other_loan)
    assert (refused.status_code, refused.json()["code"]) == (404, "not_found")
    other_loan.refresh_from_db()
    assert (other_loan.renewal_count, other_loan.return_due_at, AuditLog.objects.count()) == (0, old_due, before)

    response = renew(client, space, loan)
    assert (response.status_code, response.json().get("code")) == (200, None)
    loan.refresh_from_db()
    assert response.json()["renewal_count"] == loan.renewal_count == 1
    assert loan.return_due_at > old_due
    assert PublicToolLoan.objects.get(request=loan).due_at == loan.return_due_at
    assert AuditLog.objects.filter(makerspace=space, actor=member, action="request.renewed", target_id=str(loan.pk)).count() == 1
