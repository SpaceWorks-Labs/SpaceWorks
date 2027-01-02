"""Round 33 lane C, shard 21 (decisions 627, 760, 1016): the reimbursement request window rechecked inside the locked submit.

The world is ``round11_r33c_13_census_D04._world`` (lane R26B's ``reimb_world`` with the absent settings defined first; the ``tests/event_reimbursements`` conftest is NOT changed); the request is
prepared by the real ``request_form_adapter.prepare`` for a registered participant (``helpers.participate`` / ``helpers.block``) and the programme's window columns are set by a queryset update (the
version the prepared request pins is untouched). Autocommit (``TRANSACTIONAL_CASES``), as the module's own suite runs.

* ``request_form_adapter.recheck_locked``  a request is accepted only inside ``request_opens_at <= now < request_closes_at``: the open instant is INCLUSIVE and the close instant EXCLUSIVE
  (typed refusal ``reimbursement_request_window_closed`` otherwise)
"""
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r26b_world_reimb_census_D04 import refused
from tests.census.round11_r33c_13_census_D04 import _world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def recheck(invoke, case, patch):
    from apps.event_reimbursements.config_models import ReimbursementProgramme
    from apps.event_reimbursements.request_form_adapter import prepare
    from tests.event_reimbursements.helpers import block, participate
    world = _world(patch, case.bounds[0])
    participate(world)
    prepared = prepare(programme=world.programme, event=world.event, actor=world.owner, operation_id=uuid4(), block=block(world))
    end = case.bounds[1]
    for field, probes in (("request_closes_at", ((end - EDGE, None), (end, "reimbursement_request_window_closed"), (end + EDGE, "reimbursement_request_window_closed"))),
                          ("request_opens_at", ((end - EDGE, "reimbursement_request_window_closed"), (end, None), (end + EDGE, None)))):
        ReimbursementProgramme.objects.filter(pk=world.programme.pk).update(**{"request_opens_at": None, "request_closes_at": None, field: end})
        programme = ReimbursementProgramme.objects.get(pk=world.programme.pk)
        for at, code in probes:
            freeze(patch, at)
            got = refused(lambda: invoke(prepared, programme=programme, event=world.event, actor=world.owner, phase=programme.request_phase))
            assert got == code, (case.name, field, at, got)


_R = key("event_reimbursements.request_form_adapter", "recheck_locked")
CASES = {_R: callable_case(_R, recheck)}
TRANSACTIONAL_CASES = frozenset(CASES)
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
