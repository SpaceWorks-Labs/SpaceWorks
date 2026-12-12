"""Round 24A shard 16 (decisions 627, 760, 898): messaging delivery preparation clocks.

``messaging.worker._prepare`` stamps and defers by ELAPSED time (never a tenant day), on a real ``MessagingDelivery`` of a New York space:

* a template that cannot be rendered fails the delivery at the clock instant (``failed_at = now``, ``template_rejected``)
* a sender that changed between the two resolutions restarts the delivery ``now + 5 s`` later (``pending``, the attempt is given back)
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def _delivery(case):
    from apps.accounts.models import User
    from apps.integrations.models import MessagingDelivery
    world = mk_world(case)
    User.objects.filter(pk=world.member.pk).update(phone_e164="+1415" + str(uuid4().int % 10 ** 7).zfill(7))
    world.member.refresh_from_db()
    return fill(MessagingDelivery, world.ctx, makerspace=world.space, user=world.member, channel="sms", status="pending", attempts=1,
                feature="census-feature", event="census-event", audience="member")


def prepare(invoke, case, patch):
    from apps.integrations.messaging import worker as module
    from apps.integrations.models import MessagingDelivery
    sender = NS(sender_key="k1", provider="twilio", provider_source="platform")
    patch.setattr(module, "claim", lambda pk: "token")
    patch.setattr(module, "eligibility", lambda row: "ok")
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        row = _delivery(case)
        patch.setattr(module, "resolve_sender", lambda space, channel: sender)
        freeze(patch, at)
        assert invoke(row.pk) is None
        failed = MessagingDelivery.objects.get(pk=row.pk)
        assert (failed.status, failed.error_code, failed.failed_at) == ("failed", "template_rejected", at), (case.name, at)  # the clock instant
        row = _delivery(case)
        senders = iter((sender, NS(sender_key="k2", provider="twilio", provider_source="platform")))
        patch.setattr(module, "resolve_sender", lambda space, channel: next(senders))
        assert invoke(row.pk) is None
        restarted = MessagingDelivery.objects.get(pk=row.pk)
        assert (restarted.status, restarted.attempts, restarted.next_attempt_at) == ("pending", 0, at + timedelta(seconds=5)), (case.name, at)  # elapsed 5 s


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((_case("integrations.messaging.worker", "_prepare", prepare),))
DATABASE_CASES = set(CASES)
