"""FLOW-MEMBER (decision 1139): a PREPAID renewal opens whatever auto-renew says; auto-renew only governs new charges.

The member has already paid for the next term, so switching `membership.auto_renew` off, clearing the plan's
`auto_renew`, or uninstalling and reinstalling the module must not leave them lapsing while the money is held.
A member who cancelled renewal after paying goes to the refund path, never to a silent open.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.makerspaces.membership_plan_services import run_membership_renewals
from apps.makerspaces.models import MembershipTerm
from apps.payments.models import Payment
from apps.payments.reconciliation import mark_offline
from tests.makerspaces.test_membership_renewal_automation import renewal_setup  # noqa: F401
from tests.return_helpers import settlement_details

pytestmark = pytest.mark.django_db(transaction=True)


def _paid(renewal_setup):  # noqa: F811
    space, manager, membership, plan, term = renewal_setup
    now = term.ends_at - timedelta(days=7)
    assert run_membership_renewals(now=now)["charged"] == 1
    term.refresh_from_db()
    mark_offline(term.renewal_payment, manager, settlement_details())
    return space, manager, membership, plan, term, now


def _switch_off(space):
    space.refresh_from_db()
    space.enabled_features = sorted(set(space.enabled_features) - {"membership.auto_renew"})
    space.save(update_fields=["enabled_features"])


def test_paid_then_the_auto_renew_switch_is_turned_off_still_opens_the_term(renewal_setup):  # noqa: F811
    space, _m, _ms, _plan, term, now = _paid(renewal_setup)
    _switch_off(space)
    assert run_membership_renewals(now=now)["opened"] == 1
    assert MembershipTerm.objects.filter(renewed_from=term).count() == 1
    assert run_membership_renewals(now=now)["opened"] == 0  # exactly once


def test_paid_then_the_plan_auto_renew_flag_is_cleared_still_opens_the_term(renewal_setup):  # noqa: F811
    _space, _m, _ms, plan, term, now = _paid(renewal_setup)
    plan.auto_renew = False
    plan.save(update_fields=["auto_renew"])
    assert run_membership_renewals(now=now)["opened"] == 1
    assert MembershipTerm.objects.filter(renewed_from=term).count() == 1


def test_paid_term_that_already_expired_is_still_picked_up_with_auto_renew_off(renewal_setup):  # noqa: F811
    space, _m, _ms, plan, term, now = _paid(renewal_setup)
    plan.auto_renew = False
    plan.save(update_fields=["auto_renew"])
    _switch_off(space)
    later = term.ends_at + timedelta(days=2)
    assert run_membership_renewals(now=later)["opened"] == 1
    assert MembershipTerm.objects.filter(renewed_from=term).count() == 1


def test_unpaid_with_auto_renew_off_opens_no_term(renewal_setup):  # noqa: F811
    space, _m, _ms, plan, term = renewal_setup
    plan.auto_renew = False
    plan.save(update_fields=["auto_renew"])
    _switch_off(space)
    now = term.ends_at - timedelta(days=7)
    assert run_membership_renewals(now=now)["opened"] == 0
    assert not MembershipTerm.objects.filter(renewed_from=term).exists()
    assert Payment.objects.filter(makerspace=space).count() == 0  # decision 1148 (extended): no automatic charge


def test_paid_then_renewal_cancelled_does_not_open_a_term(renewal_setup):  # noqa: F811
    _space, _m, membership, _plan, term, now = _paid(renewal_setup)
    membership.renewal_cancelled_at = timezone.now()
    membership.save(update_fields=["renewal_cancelled_at"])
    assert run_membership_renewals(now=now)["opened"] == 0
    assert not MembershipTerm.objects.filter(renewed_from=term).exists()
    assert Payment.objects.get(pk=term.renewal_payment_id).status == "paid_offline"  # money kept for the refund path
