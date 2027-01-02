"""Round 33 lane C, shard 15 (decisions 627, 760, 1016): event reimbursements - claim window default and claim reminder discovery.

Both use ``round11_r26b_world_reimb_census_D04.reimb_world`` (the ``tests/event_reimbursements`` ``make_world`` fixture as a plain function, built at the scenario day start; the conftest is NOT changed) and run in autocommit
(``TRANSACTIONAL_CASES``) like the module's own suite.

* ``programme_workflow.create_or_get``  LEFT the D04 inventory with decision 1045: its only time signal was ``timedelta(days=30)``, now ``add_local_days`` (30 calendar days in the space zone). Its proof is
  ``tests/event_reimbursements/test_claim_due_local_days.py`` (America/New_York spring and fall plus a UTC control)
* ``reminders.discover_claims``         an open claim is announced while ``effective_due_at > now`` (strict): announced at ``due - 1us``, not at ``due``; the claim is opened by the real
  ``sweep_deadlines_task`` after the event, from an accepted award (``helpers.accepted``)
"""
from datetime import timedelta
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r33c_13_census_D04 import _world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def discover_claims(invoke, case, patch):
    from django.utils import timezone
    from apps.event_reimbursements.models import ReimbursementClaim
    from apps.event_reimbursements.tasks import sweep_deadlines_task
    from tests.event_reimbursements.helpers import accepted
    world = _world(patch, case.bounds[0])
    award = accepted(world)
    freeze(patch, world.event.ends_at + DAY)
    sweep_deadlines_task()
    claim = ReimbursementClaim.objects.get(award=award)
    assert claim.state == "open", (case.name, claim.state)
    due = claim.effective_due_at
    for at, announced in ((due - EDGE, True), (due, False)):
        freeze(patch, at)
        found = list(invoke(world.space, timezone.now(), 100, ZoneInfo("America/New_York")))
        assert bool(found) is announced, (case.name, at, found)


_K = (("reminders", "discover_claims", discover_claims),)
CASES = {key("event_reimbursements." + module, name): callable_case(key("event_reimbursements." + module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset(CASES)
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
