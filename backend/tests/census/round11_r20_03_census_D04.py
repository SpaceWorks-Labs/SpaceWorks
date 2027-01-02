"""Round 20 shard 03 (decisions 627, 760): the platform money allowance month.

* ``limit_catalogue.amount_usage``  the hosting plan's MONEY allowance is the platform's UTC calendar month (``space_quotas.month_start``, the same deliberate
  deployment-level month every other platform counter uses): a payment created at the first instant of the month counts, one microsecond earlier belongs to the previous
  month; cancelled payments never count; another tenant's payments never count; ``platform_payments_monthly_amount`` narrows to Connect-routed payments.
"""
from datetime import timedelta
from decimal import Decimal
from itertools import count

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, freeze_module, mk_world, stamp, utc_month_start
from tests.census.scenarios_census_D04 import EDGE, key

_SEQUENCE = count(1)


def _payment(world, at, **extra):
    """A pending membership-renewal charge on a FRESH term of ``world``'s member (one charge per term, terms must not overlap)."""
    from apps.makerspaces.models import MakerspaceMembership, MembershipTerm
    from apps.payments.models import Payment
    n = next(_SEQUENCE)
    membership = MakerspaceMembership.objects.get(user=world.member, makerspace=world.space)
    term = MembershipTerm.objects.create(membership=membership, plan=world.plan, starts_at=world.term.ends_at + timedelta(days=1000 * n),
                                         ends_at=world.term.ends_at + timedelta(days=1000 * n + 30))
    values = {"status": Payment.Status.PENDING, "amount": Decimal("10"), "currency": "usd", "subject_type": "membership_term",
              "subject_id": term.pk, "member": world.member, **extra}
    return stamp(fill(Payment, world.ctx, makerspace=world.space, **values), created_at=at)


def amount_usage(invoke, case, patch):
    from apps.managed_hosting import space_quotas
    from apps.payments.models import Payment
    own, other = mk_world(case), mk_world(case)
    at = case.now
    month = utc_month_start(at)
    previous = utc_month_start(month - EDGE)
    _payment(own, previous - EDGE)  # older than the previous month: never counted
    _payment(own, month - EDGE)
    _payment(own, month)
    _payment(own, at)
    _payment(own, month, status=Payment.Status.CANCELED)  # cancelled money is not used
    _payment(other, month)  # another tenant never counts
    _payment(own, month, stripe_provider=Payment.StripeProvider.CONNECT)

    def used(clock, space, name="platform_payments_monthly"):
        freeze_module(patch, space_quotas, clock)
        result = invoke(space, name, None)
        return {row["currency"]: row["used"] for row in result["amounts"]}

    assert used(at, own.space) == {"USD": "30"}, (case.name, "clock in the month: month, now and the Connect payment")
    assert used(month - EDGE, own.space) == {"USD": "40"}, (case.name, "clock one microsecond before the month turns: the previous month joins")
    assert used(at, other.space) == {"USD": "10"}, (case.name, "scoped to the tenant")
    assert used(at, own.space, "platform_payments_monthly_amount") == {"USD": "10"}, (case.name, "Connect only")


_AMOUNT = key("managed_hosting.limit_catalogue", "amount_usage")
CASES = {_AMOUNT: callable_case(_AMOUNT, amount_usage)}
DATABASE_CASES = set(CASES)
