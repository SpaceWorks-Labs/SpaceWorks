"""Mutation pins (decision 457, MUT-A): renewal eligibility refusals (exact code and detail) and renew_loan effects."""
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.contrib.auth.models import AnonymousUser
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.hardware_requests import workflow
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem, PublicToolLoan
from apps.hardware_requests.renewal_workflow import check_renewal
from apps.makerspaces.models import MembershipPlan, MembershipTerm
from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
from tests.hardware_requests.loan_policy_helpers import setup_loan
from tests.return_helpers import make_member, make_product, make_user

pytestmark = pytest.mark.django_db


def manager(space):
    """A Space Manager: staff scope sees every borrower's rows, as a staff renewal does."""
    return make_member(f"{space.slug}-mgr", space)


def ok(loan, policy, mgr=None):
    if mgr is None:
        return check_renewal(loan, policy)
    return check_renewal(loan, policy, actor=mgr, staff=True)


def refusal(loan, policy, mgr=None):
    with pytest.raises(ValidationError) as caught:
        ok(loan, policy, mgr)
    return str(caught.value.detail["code"]), str(caught.value.detail["detail"])


def test_a_loan_must_be_issued_with_a_due_date_to_renew():
    space, member, _m, _p, loan, policy, _c = setup_loan("rnp-active")
    check_renewal(loan, policy)
    loan.status = "returned"
    assert refusal(loan, policy) == ("loan_not_active", "Only an issued loan with a due date can be renewed.")
    loan.status = "partially_returned"
    check_renewal(loan, policy)  # a part-returned loan may still be renewed
    loan.return_due_at = None
    assert refusal(loan, policy)[0] == "loan_not_active"


def test_renewals_must_be_in_automatic_mode_and_self_service_must_be_enabled():
    space, member, _m, _p, loan, policy, _c = setup_loan("rnp-modes")
    policy.loan_renewal_mode = MakerspaceLoanPolicy.RenewalMode.OFF
    assert refusal(loan, policy) == ("renewals_off", "Automatic loan renewals are disabled.")
    policy.loan_renewal_mode = MakerspaceLoanPolicy.RenewalMode.AUTO
    space.enabled_modules = [name for name in space.enabled_modules if name not in {"membership", "member_accounts"}]
    space.save(update_fields=["enabled_modules"])
    loan.makerspace.refresh_from_db()
    assert refusal(loan, policy) == ("self_renewal_off", "Self-service renewal is not enabled here. Please ask staff.")


def test_staff_may_renew_where_self_service_is_off_and_the_account_only_switch_admits_borrowers():
    space, member, _m, _p, loan, policy, _c = setup_loan("rnp-account-only")
    space.enabled_modules = [name for name in space.enabled_modules if name != "membership"] + ["member_accounts"]
    space.save(update_fields=["enabled_modules"])
    loan.makerspace.refresh_from_db()
    policy.account_self_renewal = False
    assert refusal(loan, policy)[0] == "self_renewal_off"
    policy.account_self_renewal = True
    check_renewal(loan, policy)  # account-only borrowers self-renew once the Space Manager allows it


@pytest.mark.parametrize("change", [{"is_active": False}, {"access_status": User.AccessStatus.RESTRICTED}])
def test_an_inactive_or_restricted_borrower_cannot_renew(change):
    space, member, _m, _p, loan, policy, _c = setup_loan(f"rnp-borrower-{len(change)}-{next(iter(change))}".replace("_", "-"))
    for field, value in change.items():
        setattr(loan.requester, field, value)
    assert refusal(loan, policy) == ("borrower_restricted", "The borrower is inactive or restricted.")


def test_the_membership_term_must_be_current_when_any_term_exists():
    space, member, membership, _p, loan, policy, _c = setup_loan("rnp-terms")
    mgr = manager(space)
    ok(loan, policy, mgr)  # no term rows at all: nothing to lapse
    now = timezone.now()
    plan = MembershipPlan.objects.create(makerspace=space, name="Plan", interval="monthly")
    MembershipTerm.objects.create(membership=membership, plan=plan, starts_at=now - timedelta(days=40),
                                  ends_at=now - timedelta(days=10))
    assert refusal(loan, policy, mgr) == ("membership_lapsed", "Renew your membership before extending this loan.")
    MembershipTerm.objects.create(membership=membership, plan=plan, starts_at=now - timedelta(days=1),
                                  ends_at=now + timedelta(days=30))
    ok(loan, policy, mgr)


def test_the_renewal_cap_refuses_at_the_cap_and_allows_one_below_it():
    space, member, _m, _p, loan, policy, _c = setup_loan("rnp-cap")
    mgr = manager(space)
    policy.loan_max_renewals = 2
    loan.renewal_count = 1
    ok(loan, policy, mgr)
    loan.renewal_count = 2
    assert refusal(loan, policy, mgr) == ("renewal_limit", "This loan has reached its renewal limit.")


def _waiting_request(space, product, status, accepted=0, requester=None):
    requester = requester or make_user(f"rnp-waiter-{HardwareRequest.objects.count()}", access_status="active")
    request = HardwareRequest.objects.create(makerspace=space, requester=requester,
                                             requester_username=requester.username, status=status)
    HardwareRequestItem.objects.create(request=request, product=product, requested_quantity=max(accepted, 1),
                                       accepted_quantity=accepted)
    return request


def test_another_borrower_waiting_for_the_same_item_blocks_a_renewal():
    space, member, _m, product, loan, policy, _c = setup_loan("rnp-waiting")
    other_product = make_product(space, "Other")
    mgr = manager(space)
    ok(loan, policy, mgr)
    _waiting_request(space, product, "pending_approval", requester=member)  # the borrower's own ask never blocks
    _waiting_request(space, other_product, "pending_approval")              # a different item never blocks
    _waiting_request(space, product, "accepted", accepted=0)               # accepted with nothing accepted: no hold
    _waiting_request(space, product, "rejected")
    ok(loan, policy, mgr)
    waiter = _waiting_request(space, product, "pending_approval")
    detail = ("request_waiting", "Another borrower is waiting for an item in this loan.")
    assert refusal(loan, policy, mgr) == detail
    HardwareRequest.objects.filter(pk=waiter.pk).update(status="accepted")
    HardwareRequestItem.objects.filter(request=waiter).update(accepted_quantity=1)
    assert refusal(loan, policy, mgr) == detail


def test_a_waitlisted_borrower_also_blocks_a_renewal():
    space, member, _m, product, loan, policy, _c = setup_loan("rnp-waitlist")
    with patch("apps.hardware_requests.waitlist.someone_waiting", return_value=True) as waiting:
        assert refusal(loan, policy, manager(space))[0] == "request_waiting"
    asked_space, product_ids = waiting.call_args.args
    assert asked_space == space and sorted(product_ids) == [product.pk]


def test_renewing_extends_from_the_old_due_and_audits_every_field():
    space, member, _m, _p, loan, policy, _c = setup_loan("rnp-renew")
    policy.loan_renewal_days = 4
    policy.save()
    loan.return_reminder_sent_at = timezone.now()
    loan.save(update_fields=["return_reminder_sent_at"])
    old = loan.return_due_at
    linked = PublicToolLoan.objects.get(request=loan)
    with patch("apps.hardware_requests.notifications_loans.notify_renewed") as notify:
        renewed = workflow.renew_loan(member, loan)
    new = old + timedelta(days=4)
    assert renewed.return_due_at == new and renewed.renewal_count == 1 and renewed.return_reminder_sent_at is None
    assert PublicToolLoan.objects.get(pk=linked.pk).due_at == new
    log = AuditLog.objects.get(action="request.renewed", target_id=str(loan.pk))
    assert log.meta == {"old_return_due_at": old.isoformat(), "return_due_at": new.isoformat(),
                        "renewal_count": 1, "staff": False}
    assert log.actor_id == member.pk and log.makerspace_id == space.pk
    notify.assert_called_once()
    assert notify.call_args.args[0].pk == loan.pk and notify.call_args.kwargs == {"by_staff": False}


def test_a_staff_renewal_is_audited_as_staff_and_tells_the_notifier():
    from tests.fixed_roles.helpers import staff_account
    space, member, _m, _p, loan, policy, _c = setup_loan("rnp-staff")
    staff = staff_account(space, "rnp-staff-sm", "space_manager")
    with patch("apps.hardware_requests.notifications_loans.notify_renewed") as notify:
        workflow.renew_loan(staff, loan, staff=True)
    assert AuditLog.objects.get(action="request.renewed", target_id=str(loan.pk)).meta["staff"] is True
    assert notify.call_args.kwargs == {"by_staff": True}


@pytest.mark.parametrize("field, value", [
    ("is_active", False), ("access_status", User.AccessStatus.RESTRICTED),
    ("must_change_password", True), ("is_tenant_dump_stub", True),
])
def test_only_an_active_unrestricted_actor_may_renew(field, value):
    space, member, _m, _p, loan, policy, _c = setup_loan(f"rnp-actor-{field}".replace("_", "-"))
    setattr(member, field, value)
    with pytest.raises(PermissionDenied, match="An active, unrestricted actor is required to renew a loan."):
        workflow.renew_loan(member, loan)
    for nobody in (None, AnonymousUser()):
        with pytest.raises(PermissionDenied, match="An active, unrestricted actor is required to renew a loan."):
            workflow.renew_loan(nobody, loan)
    assert HardwareRequest.objects.get(pk=loan.pk).renewal_count == 0


def test_a_member_cannot_renew_a_loan_that_is_not_theirs():
    space, member, _m, _p, loan, policy, _c = setup_loan("rnp-scope")
    other_space, other, _om, _op, _ol, _opol, _oc = setup_loan("rnp-scope-other")
    with pytest.raises(PermissionDenied, match="This loan is outside your renewal scope."):
        workflow.renew_loan(other, loan)
    assert HardwareRequest.objects.get(pk=loan.pk).renewal_count == 0
