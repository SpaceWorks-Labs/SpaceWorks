"""Round 22A shard 25 (decisions 627, 760, 898): webhook receipt backoff.

* ``notification_ingress._process_serialized``  an unresolved receipt is re-armed ``min(60 * 2 ** min(attempts, 10), 86400)`` ELAPSED seconds after the clock (a held receipt, never a local day)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r22a_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import key


def process_serialized(invoke, case, patch):
    from apps.integrations.models_cutover import NotificationIngress
    end = case.bounds[1]
    freeze(patch, end)
    for attempts in (0, 3, 10, 12):
        world = mk_world(case)
        row = NotificationIngress(makerspace=world.space, channel="whatsapp", provider="twilio", transport="legacy", sender_key="r22a-" + uuid4().hex[:8], dedupe_key=uuid4().hex,
                                  attempts=attempts)
        row.set_payload({})
        row.save()
        assert invoke(row.pk) is False, (case.name, attempts)
        row = NotificationIngress.objects.get(pk=row.pk)
        assert row.state == "held" and row.attempts == attempts + 1, (case.name, attempts)
        assert row.next_attempt_at == end + timedelta(seconds=min(60 * 2 ** min(attempts, 10), 86400)), (case.name, attempts)  # elapsed seconds


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("integrations.notification_ingress", "_process_serialized", process_serialized),
))
DATABASE_CASES = set(CASES)
