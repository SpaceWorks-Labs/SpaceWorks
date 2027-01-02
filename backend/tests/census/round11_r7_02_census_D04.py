"""Round 11 round-7 shard 02 (decision 760): the notification delivery work-queue predicate (``runnable_deliveries``).

``runnable_deliveries(rows)`` keeps a delivery that is not ``held``, whose lease (``claim_until``) is empty or has ended
(``<= now``), and that is either retrying with no / a reached ``next_attempt_at`` (``<= now``) or has an ended lease.
Every comparison is ``<=`` (due AT the instant), so each stored column gets the ``due_lte`` contract of
``round11_r5_world_census_D04.liveness`` at ``end - 1us`` / ``end`` / ``end + 1us`` of the New York scenario day; a
``held`` delivery is never runnable, whatever its columns say.
"""
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import ZERO, liveness, make
from tests.census.scenarios_census_D04 import key

DELIVERY = "apps.integrations.models_contract.NotificationDelivery"


def _envelope(tenant, value):
    from apps.integrations.models_contract import NotificationEnvelope
    return fill(NotificationEnvelope, tenant.ctx, dedup_key="census-" + uuid4().hex, source_kind="census",
                feature="events", event="census")


def _delivery(column, **extra):
    return make(DELIVERY, column, envelope=_envelope, provider="census", **extra)


def _queue(invoke, tenant, at, row):
    from apps.integrations.models_contract import NotificationDelivery
    return invoke(NotificationDelivery.objects.all())


_CHECKS = (
    (_delivery("next_attempt_at", state="retrying"), "due_lte", ZERO),
    (_delivery("claim_until", state="accepted", next_attempt_at=None), "due_lte", ZERO),
    (_delivery("claim_until", state="retrying", next_attempt_at=None), "due_lte", ZERO),
    (_delivery("next_attempt_at", state="held"), "never", ZERO),
)

CASES = {key("integrations.notification_tasks", "runnable_deliveries"):
         liveness(key("integrations.notification_tasks", "runnable_deliveries"), _CHECKS, _queue, scoped=False)}
DATABASE_CASES = set(CASES)
