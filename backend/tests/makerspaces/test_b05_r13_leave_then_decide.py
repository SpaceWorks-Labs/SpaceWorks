"""The whole way (PostgreSQL): say "I paid", leave, and staff decide afterwards (backend-B05-r13 F1, F2)."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.account_deletion_blockers import open_obligations
from apps.makerspaces.membership_admission_payments import sweep_admissions
from apps.makerspaces.membership_plan_services import create_term
from apps.makerspaces.membership_revocation import revoke_membership
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
from apps.payments import debits, reconciliation, refund_case_sweeper, reminders
from apps.payments.failure_notifications import record_payment_failure
from apps.payments.models import Payment, RefundCase, RefundPolicy
from apps.payments.offline_claims import confirm_claim, reject_claim, submit_claim
from tests.makerspaces.test_membership_admission_matrix import _setup
from tests.makerspaces.test_membership_j1 import member_role

pytestmark = pytest.mark.django_db(transaction=True)
KINDS = ["makerspace_membership", "membership_request", "membership_term", "membership_term_start"]


def _member_who_owes(kind):
    space, staff, person, plan, _ = _setup("approval", paid=True)
    membership = MakerspaceMembership.objects.create(
        makerspace=space, user=person, assigned_role=member_role(space), role="custom", status="active",
        activated_at=timezone.now())
    row = MembershipRequest.objects.create(
        makerspace=space, user=person, requested_by=person, kind="request", state="active", admission_managed=True)
    term = create_term(staff, membership, plan, admission_request=row)
    subject = {"makerspace_membership": membership, "membership_request": row}.get(kind, term)
    payment = Payment.objects.create(
        makerspace=space, subject_type=kind, subject_id=subject.pk, member=person, created_by=staff,
        amount=Decimal("20.00"), currency="usd", due_at=timezone.now())
    if subject is row:
        MembershipRequest.objects.filter(pk=row.pk).update(admission_payment=payment)
    return space, staff, person, membership, payment


def _claim(person, payment):
    return submit_claim(payment, claimant=person, reference="UTR-B05-R13", paid_on=timezone.localdate())


def _later(monkeypatch, days):
    then = timezone.now() + timedelta(days=days)
    monkeypatch.setattr(timezone, "now", lambda: then)


def _sweep(monkeypatch):
    monkeypatch.setattr(refund_case_sweeper, "sweep_since", lambda now: now - refund_case_sweeper.LOOKBACK)
    refund_case_sweeper.rebuild_missed_refund_cases()


@pytest.mark.parametrize("days", [1, 8])
@pytest.mark.parametrize("policy", [False, True], ids=["no-policy", "policy"])
@pytest.mark.parametrize("net", ["settlement", "sweeper"])
@pytest.mark.parametrize("kind", KINDS)
def test_claim_leave_confirm_opens_exactly_one_refund_case(monkeypatch, kind, net, policy, days):
    space, staff, person, membership, payment = _member_who_owes(kind)
    if policy:
        RefundPolicy.objects.create(makerspace=space, area="membership", full_within_days=3)
    claim = _claim(person, payment)
    revoke_membership(staff, membership)
    payment.refresh_from_db()
    assert payment.status == "pending" and not RefundCase.objects.exists()
    _later(monkeypatch, days)
    if net == "sweeper":  # the step after the settlement was lost
        monkeypatch.setattr(reconciliation, "resume_admission_after_settlement", lambda _payment: None)
    confirm_claim(actor=staff, makerspace_id=space.pk, claim_id=claim.pk)
    assert RefundCase.objects.count() == (1 if net == "settlement" else 0)
    _sweep(monkeypatch)
    _sweep(monkeypatch)
    case = RefundCase.objects.get()
    assert (case.payment_id, case.kind, case.status, case.due_amount) == (payment.pk, "due", "open", Decimal("20.00"))


@pytest.mark.parametrize("kind", KINDS)
def test_a_member_who_stayed_gets_no_case(monkeypatch, kind):
    space, staff, person, _, payment = _member_who_owes(kind)
    confirm_claim(actor=staff, makerspace_id=space.pk, claim_id=_claim(person, payment).pk)
    _sweep(monkeypatch)
    assert Payment.objects.get(pk=payment.pk).status == "paid_offline" and not RefundCase.objects.exists()


def test_dues_paid_before_leaving_stay_a_members_own_request(monkeypatch):
    space, staff, person, membership, payment = _member_who_owes("makerspace_membership")
    confirm_claim(actor=staff, makerspace_id=space.pk, claim_id=_claim(person, payment).pk)
    revoke_membership(staff, membership)
    _sweep(monkeypatch)
    assert not RefundCase.objects.exists()


@pytest.mark.parametrize("way", ["claim", "debit"])
@pytest.mark.parametrize("kind", KINDS)
def test_leave_then_no_money_clears_the_debt(kind, way):
    space, staff, person, membership, payment = _member_who_owes(kind)
    if way == "claim":
        claim = _claim(person, payment)
    else:
        debits.record_started(payment.pk, space.pk)
    revoke_membership(staff, membership)
    sweep_admissions()
    payment.refresh_from_db()
    assert payment.status == "pending", "kept while money may be coming"
    if way == "claim":
        reject_claim(actor=staff, makerspace_id=space.pk, claim_id=claim.pk)
    else:
        record_payment_failure(payment, event_id="evt_failed", provider="stripe")
    sweep_admissions()
    payment.refresh_from_db()
    assert payment.status == "canceled"
    assert not reminders._payments(space).filter(pk=payment.pk).exists()
    assert not [key for key in open_obligations([person.pk], timezone.now()) if key[0] == "unpaid_charges"]


@pytest.mark.parametrize("kind, owed_back", [("makerspace_membership", False), ("membership_request", True),
                                             ("membership_term", True), ("membership_term_start", True)])
@pytest.mark.parametrize("decision", ["confirm", "reject"])
def test_somebody_who_came_back_keeps_their_dues_and_nothing_else(kind, owed_back, decision):
    space, staff, person, membership, payment = _member_who_owes(kind)
    claim = _claim(person, payment)
    revoke_membership(staff, membership)
    MakerspaceMembership.objects.filter(pk=membership.pk).update(
        status="active", revoked_at=None, activated_at=timezone.now())
    decide = confirm_claim if decision == "confirm" else reject_claim
    decide(actor=staff, makerspace_id=space.pk, claim_id=claim.pk)
    sweep_admissions()
    payment.refresh_from_db()
    if decision == "confirm":
        assert payment.status == "paid_offline" and RefundCase.objects.filter(payment=payment).exists() is owed_back
    else:
        assert payment.status == ("canceled" if owed_back else "pending")


def test_a_renewal_owed_back_opens_no_term_when_they_return():
    from apps.makerspaces.membership_renewals import run_membership_renewals
    from apps.makerspaces.models import MembershipTerm

    space, staff, person, membership, payment = _member_who_owes("membership_term")
    claim = _claim(person, payment)
    past = timezone.now() - timedelta(days=1)
    MembershipTerm.objects.filter(membership=membership).update(  # over before they left, so not cancelled
        status="expired", starts_at=past - timedelta(days=30), ends_at=past, renewal_payment=payment)
    revoke_membership(staff, membership)
    confirm_claim(actor=staff, makerspace_id=space.pk, claim_id=claim.pk)
    assert RefundCase.objects.get().due_amount == Decimal("20.00")
    MakerspaceMembership.objects.filter(pk=membership.pk).update(
        status="active", revoked_at=None, activated_at=timezone.now())
    run_membership_renewals(makerspace_id=space.pk)
    assert membership.terms.count() == 1
