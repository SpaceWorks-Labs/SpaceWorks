"""Round 14 shard 05 (decisions 760, 898): the membership-admission heavy world - an applicant awaiting payment with a live pending payment.

``_awaiting`` builds the full chain the reminder queries join through (a managed admission request in ``awaiting_payment``, its member, a pending PENDING-status membership-request
``Payment`` linked as ``admission_payment``). ``expires_at`` is the payment deadline; windows are ELAPSED durations (decision 898):

* ``membership_payment_reminders.discover_payment_requests``  a request is announced while ``now < expires_at`` (strict) AND ``expires_at <= now + 1 day`` (inclusive): two edges
* ``membership_payment_reminders._current_request``  the build / dispatch recheck needs ``expires_at > now`` (strict) and the scheduled ``due_at`` to equal ``expires_at``
"""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r14_world_census_D04 import at
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.round11_r8_world_census_D04 import ZERO, new_user
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)


def _awaiting(tenant, value):
    from apps.makerspaces.models import MembershipRequest
    from apps.payments.models import Payment
    applicant = new_user("r14-adm")
    with at(value):
        request = MembershipRequest.objects.create(user=applicant, makerspace=tenant.space, kind="request", state="awaiting_payment",
                                                   admission_managed=True, expires_at=value)
        payment = fill(Payment, tenant.ctx, makerspace=tenant.space, status="pending", subject_type="membership_request",
                       subject_id=request.pk, member=applicant, amount=Decimal("10"), currency="usd")
        MembershipRequest.objects.filter(pk=request.pk).update(admission_payment=payment)
    request.refresh_from_db()
    return request


def _discover(invoke, tenant, instant, row):
    found = {subject.subject for subject in invoke(tenant.space, instant, 100, "America/New_York")}
    return {row.pk} if str(row.pk) in found else set()


def _recheck(invoke, tenant, instant, row):
    from apps.operations.membership_payment_reminders import OFFSET
    reminder = NS(kind="payment_due", offset_seconds=OFFSET, subject=str(row.pk), due_at=row.expires_at)
    found = invoke(tenant.space, reminder, instant)
    return {row.pk} if found is not None and found.pk == row.pk else set()


_M = "operations.membership_payment_reminders"
CASES = {
    key(_M, "discover_payment_requests"): liveness(key(_M, "discover_payment_requests"),
                                                   ((_awaiting, "live_gt", ZERO), (_awaiting, "due_lte", -DAY)), _discover, scoped=False),
    key(_M, "_current_request"): liveness(key(_M, "_current_request"), ((_awaiting, "live_gt", ZERO),), _recheck, scoped=False),
}
DATABASE_CASES = set(CASES)
