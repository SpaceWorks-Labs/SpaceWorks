"""Round 33 lane C, shard 16 (decisions 627, 760, 1016): starting a machine session needs an unexpired access grant.

The world is ``tests/machines/test_guest_machine_modes_223`` (a space with the guest-pass and membership switches, a machine of a laser type) with a tenured member of
``tests/makerspaces/test_guest_passes`` who is genuinely checked in (the real ``presence.services.start_session`` inside the geofence, started with the clock frozen so the session spans every probe).

* ``sessions_rules.require_can_start``  a member may start only while a ``MachineAccessGrant`` is unexpired: ``expires_at > now`` (strict). Allowed at ``expires_at - 1us``; at ``expires_at``
  the typed refusal is ``machine_access_expired`` (403)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def can_start(invoke, case, patch):
    from apps.machines.models import MachineAccessGrant
    from apps.machines.sessions_rules import SessionRefused
    from apps.presence import services
    from tests.machines.test_guest_machine_modes_223 import _machine
    from tests.makerspaces.test_guest_passes import _space, _sponsor
    from tests.presence.fence_helpers import INSIDE, fence
    slug = "r33c-" + uuid4().hex[:8]
    space = _space(slug)
    machine = _machine(space, slug)
    type(machine).objects.filter(pk=machine.pk).update(open_to_all_members=False)  # an open machine needs no grant
    machine.refresh_from_db()
    member = _sponsor(space, slug + "-m")
    fence(space)
    end = case.bounds[1]
    MachineAccessGrant.objects.create(makerspace=space, member=member, machine=machine, expires_at=end)
    freeze(patch, end - HOUR)
    services.start_session(member, space, 120, **INSIDE)  # checked in through the real service; the session outlives every probe
    for at, allowed in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        freeze(patch, at)
        try:
            invoke(machine, member)
            code = None
        except SessionRefused as refusal:
            code = refusal.code
        assert (code is None) is allowed, (case.name, at, code)
        assert allowed or code == "machine_access_expired", (case.name, at, code)


_K = (("machines.sessions_rules", "require_can_start", can_start),)
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset(CASES)  # presence + grants in autocommit, as the module-223 suite runs them
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
