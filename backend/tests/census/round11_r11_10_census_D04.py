"""Round 11 round-11 shard 10 (decision 832): the free e-mail budget's reset day and the adapter status throttle.

* ``mail_providers.budget.reserve`` / ``settle`` / ``usage``  the budget account resets in ITS OWN configured zone (``reset_timezone``), not UTC
  and not the tenant's: a send reserved at ``end - 1us`` belongs to the scenario's New York day, one reserved AT ``end`` to the next day;
  an accepted send charges the day it was ACCEPTED in that zone; ``usage`` counts it only while the zone's local date is that day
* ``services_adapter_status._store_one``  a status report arriving less than ``MIN_INTERVAL_SECONDS`` (5 ELAPSED seconds) after the previous
  one is ``throttled`` (strict: stored once the gap reaches 5 s)
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import freeze, liveness, tenants
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
HOUR = timedelta(hours=1)


def _account():
    return NS(key="r11-" + uuid4().hex[:10], provider="resend", reset_timezone="America/New_York", daily_cap=100, monthly_cap=None)


def _log(own):
    from apps.integrations.models import EmailLog
    return EmailLog.objects.create(makerspace=own.space, to_email="census@example.test", subject="census")


def _probes(case):
    end = case.bounds[1]
    return ((end - EDGE, case.date), (end, case.date + DAY))


def reserve(invoke, case, patch):
    for at, day in _probes(case):
        own, account = tenants(mk_world(case))[0], _account()
        freeze(patch, at)
        receipt = invoke(account, log=_log(own), attempt_key="r11:" + uuid4().hex, recipients=1, now=at)
        assert (receipt.day, receipt.month, receipt.state) == (day, day.replace(day=1), "reserved"), (case.name, at)


def settle(invoke, case, patch):
    from apps.integrations.mail_providers import budget
    for at, day in _probes(case):
        own, account = tenants(mk_world(case))[0], _account()
        log = _log(own)
        freeze(patch, case.bounds[0])
        receipt = budget.reserve(account, log=log, attempt_key="r11:" + uuid4().hex, recipients=1, now=case.bounds[0])
        freeze(patch, at)
        invoke(receipt, "accepted", log=log, now=at)
        receipt.refresh_from_db()
        assert (receipt.accepted_day, receipt.accepted_month, receipt.state) == (day, day.replace(day=1), "accepted"), (case.name, at)


def usage(invoke, case, patch):
    from apps.operations.models import CloudEmailBudgetAccount, CloudEmailReservation
    account = _account()
    row = CloudEmailBudgetAccount.objects.create(key=account.key, provider=account.provider, reset_timezone=account.reset_timezone)
    CloudEmailReservation.objects.create(account=row, attempt_key="r11:" + uuid4().hex, provider="resend", day=case.date,
                                         month=case.date.replace(day=1), accepted_day=case.date,
                                         accepted_month=case.date.replace(day=1), recipients=3, state="accepted")
    for at, day in _probes(case):
        assert invoke(account, now=at)["accepted"] == (3 if day == case.date else 0), (case.name, at)


def _stored_status(tenant, value):
    from apps.devices.models import AdapterBinding, AdapterStatus
    binding = fill(AdapterBinding, tenant.ctx, makerspace=tenant.space, capabilities=[])
    return fill(AdapterStatus, tenant.ctx, binding=binding, makerspace=tenant.space, state="idle", payload={},
                observed_at=value - HOUR, received_at=value)


def _report(invoke, tenant, at, row):
    item = {"binding_id": str(row.binding_id), "observed_at": row.received_at.timestamp(), "state": "idle"}
    return [row.pk] if invoke(row.binding, item, at, row.received_at) == "stored" else []


_B, _S = "integrations.mail_providers.budget", "devices.services_adapter_status"
CASES = {key(_B, name): callable_case(key(_B, name), exercise) for name, exercise in (
    ("reserve", reserve), ("settle", settle), ("usage", usage))}
CASES[key(_S, "_store_one")] = liveness(
    key(_S, "_store_one"), ((_stored_status, "due_lte", timedelta(seconds=5)),), _report, scoped=False, per_probe=True)
DATABASE_CASES = set(CASES)
