"""Round 24A shard 18 (decisions 627, 760, 898): mail admission counters.

Two calendars meet in mail admission and must not be mixed: the PLATFORM quota month is the deployment UTC month, the tenant's daily allowance is the SPACE-local day.

* ``dispatch_outbox._reserve_email``      the daily counter is keyed by the space-local day of the clock (one microsecond before the New York midnight is still the scenario day, AT it the next day,
                                          whatever the UTC date says)
* ``services.readmit_platform_slot``      a re-reserved platform slot is stamped with the deployment UTC month (``platform_quota_month``), never the New York month
"""
from datetime import UTC, datetime, timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, freeze_module, mk_world
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def reserve(invoke, case, patch):
    from apps.integrations import dispatch_outbox as module
    from apps.makerspaces.models import Makerspace
    from apps.managed_hosting import platform_limits
    seen = []
    patch.setattr(platform_limits, "uses_own_email", lambda space: True)
    patch.setattr(module, "_create_email_log", lambda **kw: seen.append(kw) or kw)
    end = case.bounds[1]
    for at, local_day in ((end - EDGE, case.date), (end, case.date + timedelta(days=1))):
        world = mk_world(case)
        Makerspace.objects.filter(pk=world.space.pk).update(resource_limit_overrides={"email": 10})
        freeze(patch, at)
        invoke({"makerspace": world.space, "connection_kind": "makerspace"})
        counter = module.DailyEmailCounter.objects.get(makerspace=world.space)
        assert (counter.day, counter.count) == (local_day, 1), (case.name, at, counter.day)  # the space-local day, not the UTC date


def readmit(invoke, case, patch):
    from apps.integrations import dispatch_outbox, delivery_lease
    from apps.integrations.mail_providers import outbox
    from apps.integrations.models import EmailLog
    from apps.managed_hosting import platform_limits, platform_switch
    patch.setattr(platform_switch, "platform_allowed", lambda space, name: True)
    patch.setattr(outbox, "claim_due", lambda row: True)
    patch.setattr(dispatch_outbox, "email_skip_reason", lambda *a, **k: None)
    patch.setattr(delivery_lease, "refresh_keeping_lease", lambda log: None)
    end = case.bounds[1]
    for at in (end - EDGE, end, datetime(case.now.year, case.now.month, 1, tzinfo=UTC) - EDGE, datetime(case.now.year, case.now.month, 1, tzinfo=UTC)):
        world = mk_world(case)
        log = fill(EmailLog, world.ctx, makerspace=world.space, source_kind="events.ticket_claim", source_metadata={"quota_admission": "reserved"},
                   status=EmailLog.Status.FAILED, provider_source="platform")
        freeze_module(patch, platform_limits, at)
        assert invoke(log, platform_path=True) is True, (case.name, at)
        stored = EmailLog.objects.get(pk=log.pk).source_metadata
        assert stored["platform_quota_month"] == datetime(at.year, at.month, 1, tzinfo=UTC).date().isoformat(), (case.name, at, stored)  # the UTC month


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("integrations.dispatch_outbox", "_reserve_email", reserve),
    _case("integrations.services", "readmit_platform_slot", readmit),
))
DATABASE_CASES = set(CASES)
