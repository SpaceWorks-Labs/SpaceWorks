"""Round 33 lane C, shard 12 (decisions 627, 760, 1016): included-hours term window and the member machine-access status.

* ``bookings.included_hours_ledger.member_balances``  a pool is listed only for a term covering the instant: ``starts_at <= at < ends_at`` (start inclusive, end exclusive). The world is
  ``mk_world`` (a member with one active term stamped to the scenario's ``[start, end)`` local day) on a plan that includes 2 booking hours
* ``machines.views_member_machine_access.MemberMachineAccessView.get``  a machine access grant reads ``live`` while ``expires_at > now`` and ``expired`` from ``expires_at`` on, the world is
  ``tests/machines/member_support_cx11b_g2.member_world``
"""
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def balances(invoke, case, patch):
    from apps.makerspaces.models import MembershipPlan
    world = mk_world(case)
    MembershipPlan.objects.filter(pk=world.plan.pk).update(included_booking_hours=2)
    start, end = case.bounds
    for at, listed in ((start - EDGE, False), (start, True), (end - EDGE, True), (end, False)):
        rows = invoke(world.space, world.member, at=at)
        assert [(row["term_id"], row["kind"], row["allowance_minutes"]) for row in rows] == ([(world.term.pk, "booking", 120)] if listed else []), (case.name, at, rows)


def machine_access(invoke, case, patch):
    from django.urls import reverse
    from apps.machines.models import MachineAccessGrant
    from tests.machines.member_support_cx11b_g2 import member_world
    w = member_world(False)
    end = case.bounds[1]
    grant = MachineAccessGrant.objects.create(makerspace=w.space, member=w.member, machine=w.machine, granted_by=w.actor, expires_at=end)
    url = reverse("member-machine-access", kwargs={"makerspace_id": w.space.pk})
    for at, status in ((end - EDGE, "live"), (end, "expired"), (end + EDGE, "expired")):
        freeze(patch, at)
        response = w.client.get(url)
        assert response.status_code == 200, (case.name, at, response.status_code, getattr(response, "data", None))
        assert [(row["id"], row["status"]) for row in response.data["grants"]] == [(grant.pk, status)], (case.name, at, response.data["grants"])


_K = (("bookings.included_hours_ledger", "member_balances", balances), ("machines.views_member_machine_access", "MemberMachineAccessView.get", machine_access))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset({key("machines.views_member_machine_access", "MemberMachineAccessView.get")})  # an HTTP read: autocommit, no held gate lock
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
