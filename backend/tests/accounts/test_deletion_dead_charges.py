"""A charge nobody can pay any more keeps nobody from deleting their account; every real one still does (PostgreSQL)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.account_deletion_blockers import obligations_in_space
from apps.makerspaces.models import Makerspace, MakerspaceMembership, MembershipRequest
from apps.payments import debits
from apps.payments.member_scope import member_payment_queryset
from apps.payments.models import Payment, RefundCase
from apps.payments.offline_claims import reject_claim, submit_claim
from tests.makerspaces.test_b05_r13_leave_then_decide import KINDS, _member_who_owes
from tests.module_helpers import disable_module
from tests.payments.test_borrower_charge_visibility import _loan_deposit

pytestmark = pytest.mark.django_db


def _left_with_membership_off(kind, *, before_leaving=lambda *_: None):
    """They left, nothing cancelled the charge, and the clean-up does not run where Membership is off."""
    space, staff, person, membership, payment = _member_who_owes(kind)
    kept = before_leaving(space, person, payment)
    MakerspaceMembership.objects.filter(pk=membership.pk).update(status="revoked", revoked_at=timezone.now())
    membership.terms.update(status="cancelled")
    disable_module(space, "membership")
    return space, staff, person, payment, kept


def _blocks(person, space):
    return {row["code"]: row["count"] for row in obligations_in_space([person], space.pk)[person.pk]}


@pytest.mark.parametrize("kind", KINDS)
def test_a_dead_charge_is_neither_listed_nor_a_blocker(kind):
    space, _staff, person, _payment, _ = _left_with_membership_off(kind)
    assert not member_payment_queryset(person, space.pk).exists()
    assert _blocks(person, space) == {}


def test_a_closed_application_does_not_block():
    space, _staff, person, payment, _ = _left_with_membership_off("membership_request")
    MembershipRequest.objects.filter(pk=payment.subject_id).update(state="expired")
    assert _blocks(person, space) == {}


def _approved_application(space, _person, payment):
    MembershipRequest.objects.filter(pk=payment.subject_id).update(
        state="awaiting_payment", approved_at=timezone.now(), expires_at=timezone.now() + timedelta(days=7))


def test_an_unfinished_application_blocks_only_while_it_can_be_paid():
    space, _staff, person, payment, _ = _left_with_membership_off(
        "membership_request", before_leaving=_approved_application)
    assert not member_payment_queryset(person, space.pk).exists()
    assert _blocks(person, space) == {}
    Makerspace.objects.filter(pk=space.pk).update(enabled_modules=[*space.enabled_modules, "membership"])
    assert [row.pk for row in member_payment_queryset(person, space.pk)] == [payment.pk]
    assert _blocks(person, space) == {"unpaid_charges": 1}


def test_a_real_old_debt_still_blocks_beside_a_dead_charge():
    space, _staff, person, _payment, debt = _left_with_membership_off(
        "membership_term", before_leaving=lambda space, person, _payment: _loan_deposit(space, person))
    assert [row.pk for row in member_payment_queryset(person, space.pk)] == [debt.pk]
    assert _blocks(person, space) == {"unpaid_charges": 1}


@pytest.mark.parametrize("kind", KINDS)
def test_a_payment_staff_still_check_blocks_until_they_reject_it(kind):
    space, staff, person, _payment, claim = _left_with_membership_off(kind, before_leaving=lambda _space, person, payment: (
        submit_claim(payment, claimant=person, reference="UTR-DEAD-1", paid_on=timezone.localdate())))
    assert _blocks(person, space) == {"unpaid_charges": 1}
    reject_claim(actor=staff, makerspace_id=space.pk, claim_id=claim.pk, note="")
    assert _blocks(person, space) == {}


def test_a_bank_payment_on_its_way_still_blocks():
    space, _staff, person, _payment, _ = _left_with_membership_off(
        "membership_term", before_leaving=lambda space, _person, payment: debits.record_started(payment.pk, space.pk))
    assert _blocks(person, space) == {"unpaid_charges": 1}


def test_an_open_refund_still_blocks():
    space, _staff, person, payment, _ = _left_with_membership_off("membership_term")
    Payment.objects.filter(pk=payment.pk).update(status="paid_offline")
    RefundCase.objects.create(payment=payment, kind="due", area="membership", reason_code="membership_cancelled",
                              due_amount=payment.amount)
    assert _blocks(person, space) == {"refund_under_review": 1}


def test_the_charge_of_an_active_member_still_blocks():
    space, _staff, person, _membership, _payment = _member_who_owes("makerspace_membership")
    assert _blocks(person, space) == {"unpaid_charges": 1}
