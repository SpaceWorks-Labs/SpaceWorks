"""Round 11 round-9 shard 05 (decision 832): plain-object clock readers whose value is an absolute instant or its encoding.

None of them involves a calendar: they turn the clock (or a stored instant) into an epoch second, an ISO string or a signed
token age. The oracle is built from the scenario literals (``epoch`` seconds, a hand-written ISO string), never from the
function under test; the clock sits at the local day START, ``end - 1us`` and ``end`` of every scenario.

* ``card_designs.email_delivery.revision``  the card revision is the integer epoch second of ``issued_at`` (else
  ``created_at``, else the clock), truncated, never rounded
* ``backup.host_run_ledger._now``  the ledger stamp is the UTC clock as ISO-8601 with a ``Z`` suffix
* ``integrations.notification_whatsapp_consent.proof_observed_at``  the journal time wins when one is set, otherwise the clock
* ``accounts.security_not_me._payload``  a security-alert link is valid for ``SECURITY_ALERT_LINK_TTL_DAYS`` ABSOLUTE days of
  signed-token age (whole seconds, inclusive) and not one second longer
* ``makerspaces.membership_plan_policy.joining_fee_for``  after-lapse rejoin rule: the fee is owed once the person has been
  away MORE than ``rejoin_after_days`` whole absolute days (``timedelta.days``: exactly N days and N days + 23:59:59.999999
  are still free, N + 1 days is owed), and always on a first join, when never away, or under the each-join rule
"""
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest
from django.conf import settings
from django.core import signing
from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import freeze_module
from tests.census.scenarios_census_D04 import EDGE, key

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def clocks(case):
    start, end = case.bounds
    return (start, end - EDGE, end)


def epoch_second(moment):
    return str((moment - EPOCH) // timedelta(seconds=1))


def card_revision(invoke, case, patch):
    for at in clocks(case):
        freeze(patch, at)
        stored = at - timedelta(days=3)
        assert invoke(NS(issued_at=at, created_at=stored)) == epoch_second(at), (case.name, "issued_at wins")
        assert invoke(NS(issued_at=None, created_at=at)) == epoch_second(at), (case.name, "created_at next")
        assert invoke(NS()) == epoch_second(at), (case.name, "the clock last")


def ledger_stamp(invoke, case, patch):
    from apps.backup import host_run_ledger
    for at in clocks(case):
        freeze_module(patch, host_run_ledger, at)
        fraction = f".{at.microsecond:06d}" if at.microsecond else ""
        assert invoke() == at.strftime("%Y-%m-%dT%H:%M:%S") + fraction + "Z", (case.name, at)


def observed_at(invoke, case, patch):
    from apps.integrations import notification_whatsapp_consent as consent
    for at in clocks(case):
        freeze(patch, at)
        assert invoke() == at, (case.name, "the clock")
        token = consent._proof_received_at.set(at - timedelta(hours=5))
        try:
            assert invoke() == at - timedelta(hours=5), (case.name, "the journal time")
        finally:
            consent._proof_received_at.reset(token)


def alert_link_age(invoke, case, patch):
    from apps.accounts.security_alerts import TOKEN_SALT
    from apps.accounts.security_not_me import SecurityAlertUsed
    ttl = int(timedelta(days=settings.SECURITY_ALERT_LINK_TTL_DAYS).total_seconds())
    for signed_at in clocks(case):
        seconds = int(signed_at.timestamp())
        patch.setattr(signing.time, "time", lambda seconds=seconds: float(seconds))
        token = signing.dumps({"a": 7, "n": "nonce"}, salt=TOKEN_SALT)
        patch.setattr(signing.time, "time", lambda seconds=seconds: float(seconds + ttl))
        assert invoke(token) == (7, "nonce"), (case.name, "exactly the TTL")
        patch.setattr(signing.time, "time", lambda seconds=seconds: float(seconds + ttl + 1))
        with pytest.raises(SecurityAlertUsed):
            invoke(token)


def joining_fee(invoke, case, patch):
    from apps.makerspaces import membership_plan_policy as policy
    from apps.makerspaces.models_membership_rules import RejoinRule
    fee, away_days = Decimal("25.00"), 30
    plan = NS(rejoin_rule=RejoinRule.AFTER_LAPSE, rejoin_after_days=away_days, joining_fee=fee, currency="USD")
    owed, free = (fee, "USD"), (policy.ZERO, "USD")
    covered = case.bounds[0]
    patch.setattr(policy, "last_covered", lambda makerspace, user: covered)
    day = timedelta(days=1)
    for now, expected in ((covered + away_days * day, free), (covered + (away_days + 1) * day - EDGE, free),
                          (covered + (away_days + 1) * day, owed), (covered + (away_days + 1) * day + EDGE, owed)):
        assert invoke(None, None, plan, None, rejoining=True, now=now) == expected, (case.name, now)
    freeze(patch, covered + (away_days + 1) * day)
    assert invoke(None, None, plan, None, rejoining=True) == owed, (case.name, "the default clock")
    assert invoke(None, None, plan, None, rejoining=False, now=covered) == owed, (case.name, "first join")
    patch.setattr(policy, "last_covered", lambda makerspace, user: None)
    assert invoke(None, None, plan, None, rejoining=True, now=covered) == owed, (case.name, "never covered")
    each = NS(rejoin_rule=RejoinRule.EACH_JOIN, rejoin_after_days=None, joining_fee=fee, currency="USD")
    assert invoke(None, None, each, None, rejoining=True, now=covered) == owed
    never = NS(rejoin_rule=RejoinRule.NEVER, rejoin_after_days=None, joining_fee=fee, currency="USD")
    assert invoke(None, None, never, None, rejoining=True, now=covered) == free


_TABLE = (
    ("makerspaces.membership_plan_policy", "joining_fee_for", joining_fee),
    ("card_designs.email_delivery", "revision", card_revision),
    ("backup.host_run_ledger", "_now", ledger_stamp),
    ("integrations.notification_whatsapp_consent", "proof_observed_at", observed_at),
    ("accounts.security_not_me", "_payload", alert_link_age),
)
CASES = {key(module, name): callable_case(key(module, name), exercise) for module, name, exercise in _TABLE}
DATABASE_CASES = set()
