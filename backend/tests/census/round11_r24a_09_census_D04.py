"""Round 24A shard 09 (decisions 627, 760, 898): managed-hosting platform quota months.

Platform quotas are counted per DEPLOYMENT UTC calendar month (decision 627's deliberate platform calendar), never the space's New York month: at the UTC month boundary the month moves, at the New
York local midnight it does not.

* ``limit_thresholds.sweep_space``          the period handed to the quota warning is the UTC ``YYYY-MM`` of the instant
* ``platform_limits._charge_beyond_limit``  earlier charges count from the UTC month start (INCLUSIVE ``created_at >= month_start``); a charge one microsecond before it is last month's
"""
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, freeze_module, mk_world, stamp
from tests.census.round11_r22a_world_census_D04 import EDGE
from tests.census.scenarios_census_D04 import key


def _month_start(at):
    return datetime(at.year, at.month, 1, tzinfo=UTC)


def sweep(invoke, case, patch):
    from apps.integrations import operation_failure_policy
    from apps.managed_hosting import limit_thresholds as module
    from apps.makerspaces.models import Makerspace
    seen = []
    row = {"key": "events_monthly", "level": "warning", "used": 5, "limit": 6, "label": "Events", "percent": 83}
    patch.setattr(module, "overview_rows", lambda space, limited_only=True: [row])
    patch.setattr(module, "notify_threshold", lambda *args: None)
    patch.setattr(operation_failure_policy, "quota_warning", lambda space, key_, period, used, limit: seen.append(period))
    midnight = case.bounds[1]
    for at in (midnight - EDGE, midnight, _month_start(case.now) - EDGE, _month_start(case.now)):
        world = mk_world(case)
        Makerspace.objects.filter(pk=world.space.pk).update(resource_limit_overrides={"events_monthly": 6})
        world.space.refresh_from_db()
        freeze_module(patch, module, at)
        result = invoke(world.space)
        assert seen[-1] == at.astimezone(UTC).strftime("%Y-%m"), (case.name, at)  # the UTC month, not the New York one
        assert result["notified"] == [("events_monthly", 80)], (case.name, at)


def charge_beyond_limit(invoke, case, patch):
    from apps.makerspaces.models import Makerspace
    from apps.managed_hosting import platform_limits
    from apps.payments.models import Payment
    at = case.now
    month = _month_start(at)
    freeze_module(patch, platform_limits, at)
    for raised, refused in ((month, True), (month - EDGE, False)):
        world = mk_world(case)
        Makerspace.objects.filter(pk=world.space.pk).update(resource_limit_overrides={"platform_payments_monthly_count": 1})
        world.space.refresh_from_db()
        earlier = fill(Payment, world.ctx, makerspace=world.space, stripe_provider=Payment.StripeProvider.CONNECT, status=Payment.Status.PENDING, currency="usd", amount=Decimal("5"))
        stamp(earlier, created_at=raised)
        charge = NS(created_at=at, pk=10 ** 9, currency="USD", amount=Decimal("5"))
        message = invoke(world.space, charge, "platform_payments_monthly_count")
        assert (message is not None) is refused, (case.name, raised)  # created_at >= UTC month start is counted


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("managed_hosting.limit_thresholds", "sweep_space", sweep),
    _case("managed_hosting.platform_limits", "_charge_beyond_limit", charge_beyond_limit),
))
DATABASE_CASES = set(CASES)
