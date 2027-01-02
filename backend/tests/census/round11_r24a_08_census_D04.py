"""Round 24A shard 08 (decisions 627, 760, 898): messaging report days and the provider budget reset zone.

* ``reports_messaging.messaging_rows``      held webhook receipts are bucketed by the SPACE-local day: a receipt one microsecond before the local midnight belongs to the scenario day,
                                            one AT the local midnight to the next (the real period expression runs in Postgres; nothing is read as a UTC day)
* ``budget_config.account_budget``          the provider account's allowance reset is a ZONE NAME that is validated and carried through unchanged (default ``UTC``; an unknown zone is refused);
                                            it is an account property, never the tenant's zone
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest
from django.conf import settings

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_r22a_world_census_D04 import EDGE
from tests.census.scenarios_census_D04 import key


def messaging(invoke, case, patch):
    from apps.integrations.models_cutover import NotificationIngress
    end = case.bounds[1]
    world = mk_world(case)
    for at in (end - EDGE, end):
        row = fill(NotificationIngress, world.ctx, makerspace=world.space, channel="sms", state="held", dedupe_key=uuid4().hex, provider="twilio", transport="webhook")
        stamp(row, received_at=at)
    rows = invoke(world.space, grain="day", actor=world.actor)
    held = {row["period"]: row["held_webhook_count"] for row in rows if row["channel"] == "sms" and row["measurement"] == "webhook_receipts" and row.get("held_webhook_count")}
    assert held == {case.date.isoformat(): 1, (case.date + timedelta(days=1)).isoformat(): 1}, (case.name, held)  # the local midnight splits the two receipts


def account_budget(invoke, case, patch):
    from django.core.exceptions import ImproperlyConfigured
    from apps.integrations.mail_providers import budget_config
    patch.setattr(budget_config, "credential_fingerprint", lambda config: "fp")
    config = NS(provider="resend", account_key="acct_1")
    for zone in ("America/New_York", "UTC", None):
        values = {"provider": "resend", "daily_cap": 100, "monthly_cap": 3000, "credential_fingerprints": ["fp"]}
        if zone is not None:
            values["reset_timezone"] = zone
        patch.setattr(settings, "FREE_EMAIL_ACCOUNTS", {"acct_1": values}, raising=False)
        budget = invoke(config)
        assert budget.reset_timezone == (zone or "UTC") and (budget.daily_cap, budget.monthly_cap) == (100, 3000), (case.name, zone)
    patch.setattr(settings, "FREE_EMAIL_ACCOUNTS", {"acct_1": {**values, "reset_timezone": "Mars/Base"}}, raising=False)
    with pytest.raises(ImproperlyConfigured):
        invoke(config)


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("integrations.reports_messaging", "messaging_rows", messaging),
    _case("integrations.mail_providers.budget_config", "account_budget", account_budget),
))
DATABASE_CASES = {key("integrations.reports_messaging", "messaging_rows")}
