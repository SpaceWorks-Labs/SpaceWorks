"""Round 32 lane B shard 11 (decisions 627, 760, 1016): optional membership renewals around the grace boundary.

World: the ``tests/makerspaces/test_membership_renewal_automation.py`` setup (an auto-renewing 30-day plan, lifecycle mail on), with the space moved to America/New_York; one term ending at the scenario's local start.

* ``membership_renewal_reminders._current``  the ``lapsed`` reminder is current from ``grace_end`` (inclusive); the ``grace_started`` reminder while ``ends_at <= now < grace_end``.
* ``membership_renewal_charges.attempt_checkout``  a claimed attempt runs only while ``now < grace_end(term)``: one microsecond before the grace end the retry claim is consumed, at the grace end it is left untouched.
* ``membership_renewal_charges.raise_renewal``  the renewal debt is recorded once and is due when the current term ends; a second call is ``skipped``.
"""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def renewal_world(case):
    from apps.makerspaces.membership_plan_services import create_term
    from apps.makerspaces.models import MembershipPlan
    from tests.makerspaces.test_membership_plans import member
    from tests.return_helpers import make_member, make_space
    tag = uuid4().hex[:8]
    space = make_space("ren-" + tag)
    space.enabled_modules = sorted(set(space.enabled_modules) | {"membership", "member_accounts", "notifications"})
    space.enabled_features = sorted(set(space.enabled_features) | {"membership.auto_renew", "membership.lifecycle_mail", "charges.enabled", "charges.membership"})
    space.timezone = "America/New_York"
    space.save()
    manager, membership = make_member("ren-mgr-" + tag, space), member("ren-p-" + tag, space)
    plan = MembershipPlan.objects.create(makerspace=space, name="Thirty days " + tag, interval="custom_days", custom_days=30, amount=Decimal("10.00"),
                                         currency="usd", auto_renew=True, renewal_open_days=14, renewal_grace_days=3, renewal_retries=2,
                                         reminder_days_before=[14, 7, 1], reminder_days_after=[1, 2])
    term = create_term(manager, membership, plan, starts_at=case.bounds[0] - timedelta(days=30))
    return space, manager, term


def current(case, patch):
    from apps.makerspaces.membership_renewal_reminders import _current, _steps
    from apps.makerspaces.membership_renewals import grace_end
    freeze(patch, case.bounds[0] - timedelta(days=30))  # a term stored after it ended never gets reminders
    space, _manager, term = renewal_world(case)
    grace = grace_end(term)
    steps = dict(_steps(space, term))
    assert grace > term.ends_at, case.name
    lapsed = NS(kind="lapsed", subject=str(term.pk), due_at=steps["lapsed"])
    started = NS(kind="grace_started", subject=str(term.pk), due_at=steps["grace_started"])
    for at, kind, expected in ((grace - EDGE, lapsed, False), (grace, lapsed, True),
                               (term.ends_at - EDGE, started, False), (term.ends_at, started, True),
                               (grace - EDGE, started, False), (grace, started, False)):
        assert (_current(space, kind, at) is not None) is expected, (case.name, kind.kind, at)


def attempt(case, patch):
    from apps.makerspaces.membership_renewal_charges import attempt_checkout
    from apps.makerspaces.membership_plan_services import run_membership_renewals
    from apps.makerspaces.membership_renewals import grace_end
    from apps.makerspaces.models import MembershipTerm
    space, _manager, term = renewal_world(case)
    assert run_membership_renewals(now=term.ends_at - timedelta(days=7))["charged"] == 1, case.name
    grace = grace_end(term)
    for at, consumed in ((grace, False), (grace - EDGE, True)):
        claim = at - timedelta(hours=1)
        MembershipTerm.objects.filter(pk=term.pk).update(renewal_retry_at=claim, renewal_attempts=0)
        freeze(patch, at)
        attempt_checkout(term.pk, at)
        retry = MembershipTerm.objects.get(pk=term.pk).renewal_retry_at
        assert (retry != claim) is consumed, (case.name, at, retry, claim)


def raise_it(case, patch):
    from apps.makerspaces.membership_renewal_charges import raise_renewal
    from apps.payments.models import Payment
    _space, _manager, term = renewal_world(case)
    freeze(patch, term.ends_at - timedelta(days=7))
    assert raise_renewal(term) == "charged", case.name
    payment = Payment.objects.get(subject_type="membership_term", subject_id=term.pk)
    assert payment.due_at == term.ends_at, (case.name, payment.due_at, term.ends_at)
    assert raise_renewal(term) == "skipped", case.name
    assert Payment.objects.filter(subject_type="membership_term", subject_id=term.pk).count() == 1, case.name


_R, _C = "makerspaces.membership_renewal_reminders", "makerspaces.membership_renewal_charges"
CASES = {
    key(_R, "_current"): current,
    key(_C, "attempt_checkout"): attempt,
    key(_C, "raise_renewal"): raise_it,
}
TRANSACTIONAL_CASES = set(CASES)
