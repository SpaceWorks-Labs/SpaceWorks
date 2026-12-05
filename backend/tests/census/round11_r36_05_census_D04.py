"""Round 36, shard 05 (decisions 627, 760, 1016): event reimbursements - the clock stamps of a request and of a direct booking.

The world is ``round11_r33c_13_census_D04._world`` (lane R26B's ``reimb_world`` as a plain function, absent settings defined first; the ``tests/event_reimbursements`` conftest is NOT changed). The request comes from
``helpers.requested`` (a registered participant and the real ``request_workflow.submit``), the booking from the real ``direct_booking.record``. Autocommit (``TRANSACTIONAL_CASES``), as the module's own suite runs.
Both rows only STAMP the clock (no comparison), so each is proven by freezing the clock at the scenario's New York day END, building the row through the real command and reading what was stored.

* ``request_workflow._create_locked``  ``submitted_at`` is the call instant (also echoed, ISO text, in ``estimated_cost.submitted_at``) and the request is born ``requested``; reached through ``submit`` with the real
  function invoked from a spy installed on its module name
* ``direct_booking.record``            the award is born ``closed`` with reason ``direct_booking`` and ``accept_by == closed_at ==`` the call instant (the member never answers an offer, nothing is waiting);
  ``booked_on`` is caller input and is kept as the calendar day the caller gave (never shifted by a zone)
"""
import json
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r26b_world_reimb_census_D04 import fresh
from tests.census.round11_r33c_13_census_D04 import _world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import key


def create_locked(invoke, case, patch):
    from apps.event_reimbursements import request_workflow
    from tests.event_reimbursements.helpers import requested
    world = _world(patch, case.bounds[0])
    end = case.bounds[1]
    freeze(patch, end)
    fresh(world)
    reached = []

    def spy(**given):
        reached.append(given["phase"])
        return invoke(**given)
    patch.setattr(request_workflow, "_create_locked", spy)
    grant = requested(world)
    assert reached == ["after_acceptance"], (case.name, reached)
    assert (grant.state, grant.submitted_at) == ("requested", end), (case.name, grant.state, grant.submitted_at)
    assert json.loads(grant.estimated_cost)["submitted_at"] == end.isoformat(), (case.name, grant.estimated_cost)


def record(invoke, case, patch):
    from apps.event_reimbursements.award_models import GrantAward
    from tests.event_reimbursements.conftest import cmd
    from tests.event_reimbursements.helpers import requested
    world = _world(patch, case.bounds[0])
    grant = requested(world)
    world.pool.refresh_from_db()
    end = case.bounds[1]
    freeze(patch, end)
    fresh(world)
    result = invoke(request=world.finance, event_id=world.event.pk, request_id=grant.pk,
                    data=cmd(grant.version, expected_pool_version=world.pool.version, amount_minor=8000, currency="INR", vendor="Kerala RTC",
                             booked_on=case.date, method="bank_transfer", reference="PNR-" + uuid4().hex[:6]))
    award = GrantAward.objects.get(pk=result["award_id"])
    assert (award.state, award.reason_code, award.amount_minor) == ("closed", "direct_booking", 8000), (case.name, award.state, award.reason_code)
    assert award.accept_by == end and award.closed_at == end, (case.name, award.accept_by, award.closed_at)
    assert award.calculation_snapshot["booked_on"] == case.date.isoformat(), (case.name, award.calculation_snapshot)
    assert award.offered_at == end and award.closed_at - award.offered_at == timedelta(0), (case.name, award.offered_at)


_R = "event_reimbursements."
_K = ((_R + "request_workflow", "_create_locked", create_locked), (_R + "direct_booking", "record", record))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset(CASES)
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
