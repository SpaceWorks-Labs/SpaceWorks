"""Round 29 shard 05 (decisions 627, 760, 996): the service-job milestone marker is stamped with the call instant, once.

* ``machines.service_queue_notices.reserve_milestone``  for each event (started / completed / cancelled) the marker column is set to the call clock at ``end - 1us`` / ``end`` /
  ``end + 1us`` of the New York scenario day (an instant, never a date), and a second call finds the marker set and changes nothing. The envelope builder ``_emit`` (notification
  fan-out) is the only stand-in; the real marker update runs.
"""
from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r27_04_census_D04 import finished_job
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.scenarios_census_D04 import EDGE, key


def milestones(invoke, case, patch):
    from apps.machines.models import MachineServiceRequest
    from apps.machines.notifications_p2_service_notices import MARKERS
    import apps.machines.service_queue_notices as module
    end = case.bounds[1]
    own, _ = tenants(mk_world(case))
    patch.setattr(module, "_emit", lambda *args, **kwargs: None)
    for event, field in MARKERS.items():
        for at in (end - EDGE, end, end + EDGE):
            row = finished_job(own, end - timedelta(days=1))
            freeze(patch, at)
            invoke(row, event, initiator=None)
            assert getattr(MachineServiceRequest.objects.get(pk=row.pk), field) == at, (case.name, event, at)
            freeze(patch, at + timedelta(days=1))
            assert invoke(row, event, initiator=None) is None
            assert getattr(MachineServiceRequest.objects.get(pk=row.pk), field) == at, (case.name, event, "marker moved on a repeat call")


_Q = "machines.service_queue_notices"
CASES = {key(_Q, "reserve_milestone"): callable_case(key(_Q, "reserve_milestone"), milestones)}
DATABASE_CASES = set(CASES)
