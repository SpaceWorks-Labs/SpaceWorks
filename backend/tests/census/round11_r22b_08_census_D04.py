"""Round 22B shard 08 (decisions 627, 760, 898): payments / donations clocks in a persisted non-UTC space.

* ``donations.reports._campaign_rows``    paid gifts count in ``[start, end)`` of ``paid_at`` (``window_case`` differential)
* ``donations.reports._pledge_rows``      a pledge's gift counts in ``[start, end)`` of its ``created_at``; pending gifts likewise in ``_campaign_rows``
* ``donations.pledges.change_pledge``     RESUME never back-charges: ``next_due_on`` advances to the first step on / after the space's LOCAL today
* ``donations.sponsors.archive_sponsor`` / ``fulfil_perk``  the stored instant is exactly ``now`` (the local day is derived from it elsewhere)
* ``donations.services._pending_twin``    an identical unpaid gift is a twin while ``created_at >= now - REPEAT_WINDOW`` (inclusive)
* ``checkout_provider._checkout_idempotency_key``  one microsecond of expiry changes the key (no float collision), unset expiry is generation 0
"""
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_op_world_census_D04 import NY
from tests.census.round11_r22b_world_census_D04 import HALF_OPEN, freeze, window_case
from tests.census.round11_r5_world_census_D04 import tenants
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def paid_gift(tenant, at, i):
    from apps.payments.donations.models_donations import Donation
    return fill(Donation, tenant.ctx, makerspace=tenant.space, amount=Decimal("5"), currency="usd", status="paid", paid_at=at)


def pending_gift(tenant, at, i):
    from apps.payments.donations.models_donations import Donation
    gift = fill(Donation, tenant.ctx, makerspace=tenant.space, amount=Decimal("5"), currency="usd", status="pending")
    return stamp(gift, created_at=at)  # created_at is auto_now_add: moved to the probe instant after the insert


def pledge_of(tenant):
    from apps.payments.donations.models_donations import DonationPledge
    tenant.pledge = fill(DonationPledge, tenant.ctx, makerspace=tenant.space, amount=5, currency="usd", interval="monthly",
                         starts_on=date(2023, 1, 1), next_due_on=date(2030, 1, 1), created_by=tenant.actor)


def period_gift(tenant, at, i):
    from apps.payments.donations.models_donations import Donation
    gift = fill(Donation, tenant.ctx, makerspace=tenant.space, amount=Decimal("5"), currency="usd", status="paid", pledge=tenant.pledge,
                period_start=date(2024, 1, 1 + i))
    return stamp(gift, created_at=at)


def campaign_rows(invoke, tenant, window):
    return invoke(tenant.space, window)


def resume(invoke, case, patch):
    from apps.payments.donations import pledges
    from apps.payments.donations.models_donations import DonationPledge
    patch.setattr(pledges, "require_fundraising_locked", lambda *args, **kwargs: None)
    own, _ = tenants(mk_world(case))
    end = case.bounds[1]
    step = pledges.STEP["monthly"]
    for now, today in ((end - EDGE, case.date), (end, case.date + DAY), (end + EDGE, case.date + DAY)):
        freeze(patch, now)
        paused = fill(DonationPledge, own.ctx, makerspace=own.space, amount=5, currency="usd", interval="monthly", status="paused",
                      starts_on=case.date - 400 * DAY, next_due_on=case.date - 100 * DAY, created_by=own.actor)
        expected = paused.next_due_on
        while expected < now.astimezone(NY).date():
            expected += step
        out = invoke(paused, actor=own.actor, action="resume")
        assert out.status == "active" and out.next_due_on == expected, (case.name, now, out.next_due_on, expected)
        assert out.next_due_on >= today and out.next_due_on - step < today, (case.name, now)


def _stamp_exercise(call, column):
    def exercise(invoke, case, patch):
        from apps.payments.donations import sponsors
        patch.setattr(sponsors, "require_fundraising_locked", lambda *args, **kwargs: None)
        own, _ = tenants(mk_world(case))
        for now in (case.bounds[0] - EDGE, case.bounds[1] - EDGE, case.bounds[1]):
            freeze(patch, now)
            row = call(own)
            result = invoke(row, actor=own.actor)
            result.refresh_from_db()
            assert getattr(result, column) == now, (case.name, now)
    return exercise


def _sponsor(tenant):
    from apps.payments.donations.models_sponsors import Sponsor
    return fill(Sponsor, tenant.ctx, makerspace=tenant.space, name="Census sponsor")


def _perk(tenant):
    from apps.payments.donations.models_sponsors import SponsorPerk
    return fill(SponsorPerk, tenant.ctx, makerspace=tenant.space, sponsor=_sponsor(tenant), description="perk")


def pending_twin(invoke, case, patch):
    from apps.payments.donations import services
    from apps.payments.donations.models_donations import Donation
    from apps.payments.models import Payment
    own, _ = tenants(mk_world(case))
    end = case.bounds[1]
    window = timedelta(minutes=services.REPEAT_WINDOW_MINUTES)
    donor = NS(account=own.member)
    for now, twin in ((end - EDGE, True), (end, True), (end + EDGE, False)):
        freeze(patch, now)
        gift = fill(Donation, own.ctx, makerspace=own.space, amount=Decimal("5"), currency="usd", status="pending", donor=own.member)
        stamp(gift, created_at=end - window)  # now - window == created_at exactly when now == end
        fill(Payment, own.ctx, makerspace=own.space, subject_type="donation", subject_id=gift.pk, amount=Decimal("5"), currency="usd",
             status="pending", member=own.member)
        got = invoke(own.space, donor, Decimal("5"), None, False)
        assert (got is not None and got[0].pk == gift.pk) is twin, (case.name, now)
        stamp(gift, status="cancelled")  # the next probe must not see this row


def idempotency_key(invoke, case, patch):
    at = case.bounds[1]
    plain = invoke(NS(pk=7, stripe_checkout_session_expired_at=None))
    assert plain == "payment-checkout-7-0"
    keys = {invoke(NS(pk=7, stripe_checkout_session_expired_at=value)) for value in (at - EDGE, at, at + EDGE, at + 2 * EDGE)}
    assert len(keys) == 4 and plain not in keys, (case.name, keys)
    assert invoke(NS(pk=7, stripe_checkout_session_expired_at=at)) == invoke(NS(pk=7, stripe_checkout_session_expired_at=at))


def _case(module, name, exercise):
    operation = key("payments." + module, name)
    return operation, callable_case(operation, exercise)


CASES = dict([
    (key("payments.donations.reports", "_campaign_rows"),
     window_case(key("payments.donations.reports", "_campaign_rows"), campaign_rows, ((paid_gift, HALF_OPEN), (pending_gift, HALF_OPEN)))),
    (key("payments.donations.reports", "_pledge_rows"),
     window_case(key("payments.donations.reports", "_pledge_rows"), campaign_rows, ((period_gift, HALF_OPEN),), setup=pledge_of)),
    _case("donations.pledges", "change_pledge", resume),
    _case("donations.sponsors", "archive_sponsor", _stamp_exercise(_sponsor, "archived_at")),
    _case("donations.sponsors", "fulfil_perk", _stamp_exercise(_perk, "fulfilled_at")),
    _case("donations.services", "_pending_twin", pending_twin),
    _case("checkout_provider", "_checkout_idempotency_key", idempotency_key),
])
DATABASE_CASES = {operation for operation in CASES if "checkout_provider" not in operation}
