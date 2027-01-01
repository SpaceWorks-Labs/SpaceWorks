"""Round 29 shard 03 (decisions 627, 760, 996): payment claim date and gateway abandon window.

* ``payments.offline_claims.submit_claim``  a member's "I paid" claim may not be dated after the space's LOCAL today: with the clock at ``end - 1us`` of the New York
  scenario day the dates ``D`` is allowed and ``D + 1`` is refused (``claim_date_invalid``); at ``end`` (the next local midnight) ``D + 1`` is allowed and ``D + 2`` refused.
* ``payments.gateway_poll._poll_attempt``  an unpaid checkout older than ``ABANDON_AFTER`` (7 ELAPSED days from the payment's creation, STRICT) is abandoned: kept at
  ``end - 1us`` and ``end``, abandoned one microsecond later. The provider call and the abandon write are stand-ins (named below); the real comparison decides.
"""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest import mock
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import freeze_module
from tests.census.round11_r24b_world_census_D04 import fill, key
from tests.census.round11_r27_05_census_D04 import staff_charge
from tests.census.round11_r5_world_census_D04 import freeze, liveness, stamp
from tests.census.scenarios_census_D04 import EDGE

DAY = timedelta(days=1)


def charge(case):
    return staff_charge(case, case.bounds[1])


def claim_dates(invoke, case, patch):
    from apps.makerspaces import local_time
    from apps.payments.offline_claims import ClaimConflict
    end = case.bounds[1]
    for at, date, allowed in ((end - EDGE, case.date, True), (end - EDGE, case.date + DAY, False), (end, case.date + DAY, True), (end, case.date + 2 * DAY, False)):
        row = charge(case)
        freeze(patch, at)
        freeze_module(patch, local_time, at)  # ``local_now`` reads ``datetime.now(UTC)``, not ``timezone.now``
        try:
            invoke(row, claimant=row.world.actor, reference="R29" + uuid4().hex[:10], paid_on=date)
        except ClaimConflict as refusal:
            assert not allowed and refusal.detail["code"] == "claim_date_invalid", (case.name, at, date, refusal.detail)
        else:
            assert allowed, (case.name, at, date, "a claim dated in the local future was accepted")


def unpaid_attempt(tenant, value):
    from apps.payments.models import Donation, Payment
    gift = fill(Donation, tenant.ctx, makerspace=tenant.space, amount=Decimal("5"), currency="usd", status="pending", donor=None)
    row = fill(Payment, tenant.ctx, makerspace=tenant.space, status="pending", subject_type="donation", subject_id=gift.pk, amount=Decimal("5"), currency="usd",
               member=None, created_by=tenant.actor)
    stamp(row, created_at=value)
    return type(row).objects.get(pk=row.pk)  # stamp is a queryset UPDATE: re-read, the function reads the instance


def poll_call(invoke, tenant, at, row):
    import apps.payments.gateway_poll as module
    import apps.payments.resolution as resolution
    import apps.payments_rail.provider_poll as provider
    abandoned = []
    with mock.patch.object(resolution, "source_for_payment", lambda payment: object()), \
            mock.patch.object(provider, "poll_checkout", lambda payment, source: provider.PolledCapture(paid=False)), \
            mock.patch.object(module, "_abandon", lambda payment_id, intent_id="": abandoned.append(payment_id) or True):
        invoke(row, at)
    return abandoned


_C, _G = "payments.offline_claims", "payments.gateway_poll"
_claim, _poll = key(_C, "submit_claim"), key(_G, "_poll_attempt")
CASES = {
    _claim: callable_case(_claim, claim_dates),
    _poll: liveness(_poll, ((unpaid_attempt, "due_lt", timedelta(days=7)),), poll_call),
}
DATABASE_CASES = set(CASES)
