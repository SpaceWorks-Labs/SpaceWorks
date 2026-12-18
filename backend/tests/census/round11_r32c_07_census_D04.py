"""Round 32 lane C, shard 07 (decisions 627, 760, 1016): incident follow-up action completion stamp.

``incidents.services.set_action_done``  ticking an action done stamps ``done_at`` with the call instant (and the actor), un-ticking clears both: with the clock at ``end - 1us``,
``end`` and ``end + 1us`` of the New York scenario day the stored instant is exactly the clock (an elapsed instant, never rounded to a day). The incident world is the
safety-register one (``tests/maintenance/test_incident_register_l3a``) built through ``services.report`` and ``services.add_action``.
"""
from types import SimpleNamespace
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def incident_world():
    from apps.accounts.rbac import Action
    from apps.machines.models import Machine
    from apps.makerspaces.models import Makerspace
    from tests.machines.certification_helpers import _machine_type, _manager, _member, _space
    slug = "r32c-" + uuid4().hex[:8]
    space = _space(slug, modules=("machines",), certifications=False)
    space.enabled_features = sorted(set(space.enabled_features or []) | {"safety.incidents"})
    space.save(update_fields=["enabled_features"])
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    machine_type = _machine_type(space)
    machine = Machine.objects.create(makerspace=space, machine_type=machine_type, name="Saw")
    mm, _ = _manager(space, f"{slug}-mm", machine_type)
    head, _ = _manager(space, f"{slug}-head", actions=(Action.MANAGE_MAKERSPACE,))
    member, _ = _member(space, f"{slug}-member")
    return SimpleNamespace(space=space, machine=machine, mm=mm, head=head, member=member)


def done_stamp(invoke, case, patch):
    from apps.maintenance.incidents import services
    from apps.maintenance.incidents.models import IncidentAction
    w = incident_world()
    incident = services.report(w.member, w.space, title="Blade guard slipped", kind="near_miss", severity="high",
                               machine=w.machine, location="Wood shop")
    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        action = services.add_action(w.mm, incident, description="Replace guard " + uuid4().hex[:4], assignee=w.mm)
        freeze(patch, at)
        invoke(w.mm, action, done=True)
        stored = IncidentAction.objects.get(pk=action.pk)
        assert (stored.done_at, stored.done_by_id) == (at, w.mm.pk), (case.name, at, stored.done_at)
        invoke(w.mm, stored, done=False)
        cleared = IncidentAction.objects.get(pk=action.pk)
        assert (cleared.done_at, cleared.done_by_id) == (None, None), (case.name, at)


_D = key("maintenance.incidents.services", "set_action_done")
CASES = {_D: callable_case(_D, done_stamp)}
DATABASE_CASES = set(CASES)
