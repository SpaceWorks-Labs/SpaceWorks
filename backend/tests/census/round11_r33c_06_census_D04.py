"""Round 33 lane C, shard 06 (decisions 627, 760, 1016): machine-service queue anchors and quote expiry on the ``tests/machines`` job world.

``eta_helpers.world`` (a pooled queue of two machines, a staff member), ``eta_helpers.job`` / ``accept`` (a real submitted and accepted job) and
``test_job_flow.priced`` (a priced machine type, so a job needs a quote) build the rows; anchors are stamped on the accepted peers the way the queue stores them.

* ``job_order.anchor_for_position``    the anchor that puts a job at a 1-based position among its same-urgency accepted peers: one second before the first, the midpoint
  between two peers, one second after the last, and ONE MICROSECOND past an equal neighbour (position clamped to ``[1, peers + 1]``); alone it keeps its own anchor
* ``service_workflow_review.send_quote``  the quote is stamped with the call instant and expires ``QUOTE_VALID_DAYS`` (7) CALENDAR days later in the space zone (decision 1045, as 627/1027): the expiry keeps the
  call's local wall time, checked with an independent ``zoneinfo`` oracle at the scenario edges and at a quote whose week straddles the March 2024 spring change (167 elapsed hours)
"""
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

SECOND = timedelta(seconds=1)
NY = ZoneInfo("America/New_York")


def _accepted(w, title):
    from apps.machines.service_workflow import accept
    from tests.machines.eta_helpers import job, owner
    row = job(w, title, member=owner("r33c-" + uuid4().hex[:6]))
    accept(row, w.staff, estimated_minutes=10)
    return row


def _anchor(row_id, value):
    from apps.machines.models import MachineServiceRequest
    MachineServiceRequest.objects.filter(pk=row_id).update(queued_at=value)


def anchor(invoke, case, patch):
    from apps.machines.models import MachineServiceRequest
    from tests.machines.eta_helpers import world
    end = case.bounds[1]
    w = world("r33c-anchor-" + uuid4().hex[:6])
    mover = _accepted(w, "Mover")
    _anchor(mover.pk, end + 5 * SECOND)
    mover = MachineServiceRequest.objects.get(pk=mover.pk)
    assert invoke(mover, 1) == end + 5 * SECOND, (case.name, "alone keeps its own anchor")
    first, second = _accepted(w, "First"), _accepted(w, "Second")
    _anchor(first.pk, end)
    _anchor(second.pk, end + 10 * SECOND)
    for position, expected in ((1, end - SECOND), (0, end - SECOND), (2, end + 5 * SECOND), (3, end + 11 * SECOND), (9, end + 11 * SECOND)):
        assert invoke(mover, position) == expected, (case.name, position)
    _anchor(second.pk, end)  # equal neighbours leave no room: nudge by one microsecond
    assert invoke(mover, 2) == end + EDGE, (case.name, "equal neighbours")


def quote(invoke, case, patch):
    from apps.machines import job_policy
    from apps.machines.models import MachineServiceRequest
    from tests.machines.eta_helpers import job, owner, world
    from tests.machines.test_job_flow import priced
    w = priced(world("r33c-quote-" + uuid4().hex[:6]))
    end = case.bounds[1]
    from apps.makerspaces.models import Makerspace
    Makerspace.objects.filter(pk=w.space.pk).update(timezone="America/New_York")
    straddle = datetime(2024, 3, 5, 17, 0, tzinfo=UTC)  # 12:00 EST; a week on is 12:00 EDT, 167 elapsed hours later
    for at in (end - EDGE, end, end + EDGE, straddle):
        row = job(w, "Quote " + uuid4().hex[:4], member=owner("r33c-" + uuid4().hex[:6]))
        freeze(patch, at)
        invoke(row, w.staff, estimated_minutes=20)
        stored = MachineServiceRequest.objects.get(pk=row.pk)
        assert stored.quoted_at == at, (case.name, at, stored.quoted_at)
        wall = at.astimezone(NY).replace(tzinfo=None) + timedelta(days=job_policy.QUOTE_VALID_DAYS)
        assert stored.quote_expires_at.astimezone(NY).replace(tzinfo=None) == wall, (case.name, at, stored.quote_expires_at)
        if at == straddle:
            assert stored.quote_expires_at - at == timedelta(hours=167), (case.name, at, stored.quote_expires_at)


_K = (("machines.job_order", "anchor_for_position", anchor), ("machines.service_workflow_review", "send_quote", quote))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
DATABASE_CASES = set(CASES)
