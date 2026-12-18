"""Decision 1148 (extended): auto-renew off raises NO automatic renewal charge; on raises exactly one.

Before the fix `membership_renewals._process` raised a "manual-renewal invoice" 7 days before term end when
either the plan's `auto_renew` flag or the `membership.auto_renew` switch was off. Those govern new charges.
"""
from datetime import timedelta

import pytest

from apps.makerspaces.membership_plan_services import run_membership_renewals
from apps.makerspaces.models import MembershipTerm
from apps.payments.models import Payment
from apps.payments.reconciliation import mark_offline
from tests.makerspaces.test_membership_renewal_automation import renewal_setup  # noqa: F401
from tests.return_helpers import settlement_details

pytestmark = pytest.mark.django_db(transaction=True)


def _payments(space):
    return Payment.objects.filter(makerspace=space, subject_type=Payment.SubjectType.MEMBERSHIP_TERM).count()


def test_plan_auto_renew_off_raises_no_renewal_charge(renewal_setup):  # noqa: F811
    space, _m, _ms, plan, term = renewal_setup
    plan.auto_renew = False
    plan.save(update_fields=["auto_renew"])
    for days in (14, 7, 3):
        counts = run_membership_renewals(now=term.ends_at - timedelta(days=days))
        assert counts["charged"] == 0
    assert _payments(space) == 0
    term.refresh_from_db()
    assert term.renewal_payment_id is None


def test_switch_off_raises_no_renewal_charge(renewal_setup):  # noqa: F811
    space, _m, _ms, _plan, term = renewal_setup
    space.enabled_features = sorted(set(space.enabled_features) - {"membership.auto_renew"})
    space.save(update_fields=["enabled_features"])
    assert run_membership_renewals(now=term.ends_at - timedelta(days=7))["charged"] == 0
    assert _payments(space) == 0


def test_auto_on_raises_exactly_one_charge(renewal_setup):  # noqa: F811
    space, _m, _ms, _plan, term = renewal_setup
    now = term.ends_at - timedelta(days=7)
    assert run_membership_renewals(now=now)["charged"] == 1
    assert run_membership_renewals(now=now)["charged"] == 0
    assert _payments(space) == 1


def test_prepaid_term_still_opens_with_auto_off(renewal_setup):  # noqa: F811
    space, manager, _ms, plan, term = renewal_setup
    now = term.ends_at - timedelta(days=7)
    assert run_membership_renewals(now=now)["charged"] == 1
    term.refresh_from_db()
    mark_offline(term.renewal_payment, manager, settlement_details())
    plan.auto_renew = False
    plan.save(update_fields=["auto_renew"])
    assert run_membership_renewals(now=now)["opened"] == 1
    assert MembershipTerm.objects.filter(renewed_from=term).count() == 1
    assert _payments(space) == 1
