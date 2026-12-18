"""Round 21 shard 06 (decisions 627, 760, 898): ticket ordering window and the mentor attention mute.

* ``orders_checkout.require_orderable``  ordering needs ``now < event end`` (EXCLUSIVE) and ``now < registration cutoff`` (EXCLUSIVE, the cutoff instant is already closed)
* ``configuration_workflow.mute.mutate``  a mentor mute lasts ``minutes`` ELAPSED minutes from the clock (``muted_until = now + minutes``); zero clears it
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r17_world_census_D04 import help_world, probes
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)


def require_orderable(invoke, case, patch):
    from apps.events.models import Event
    from apps.makerspaces.models import Makerspace
    from tests.events.ticketing_helpers import account, event_space, open_event
    from apps.events.orders_errors import OrderRefused
    space = event_space("r21-" + uuid4().hex[:8])
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    member = account("r21-" + uuid4().hex[:10])
    end = case.bounds[1]
    event = open_event(space)

    def attempt(at, registration_cutoff_at=None, **window):
        Event.objects.filter(pk=event.pk).update(status="published", registration_cutoff_at=registration_cutoff_at, **window)
        fresh = Event.objects.select_related("makerspace").get(pk=event.pk)
        freeze(patch, at)
        try:
            invoke(fresh, member)
            return True
        except OrderRefused as error:
            assert error.code == "sold_out", (case.name, at, error.code)
            return False
    for at, ok in zip(probes(case)[1], (True, False, False), strict=True):  # the event ends AT ``end``
        assert attempt(at, starts_at=end - DAY, ends_at=end) is ok, (case.name, "event end", at)
    for at, ok in zip(probes(case)[1], (True, False, False), strict=True):  # the cutoff instant is AT ``end``
        assert attempt(at, starts_at=end + DAY, ends_at=end + 2 * DAY, registration_cutoff_at=end) is ok, (case.name, "cutoff", at)


def mute_mutate(case, patch):
    from apps.events.mentoring import configuration_workflow
    from apps.events.mentoring.models import MentorAttentionPreference
    w = help_world(case, patch)
    actor = w.mentors[0]
    for at in probes(case)[1]:
        freeze(patch, at)
        row = MentorAttentionPreference.objects.filter(event=w.event, member=actor).first()
        payload = {"operation_id": uuid4(), "expected_version": row.version if row else 0, "minutes": 30}
        configuration_workflow.mute(actor=actor, event_id=w.event.pk, payload=payload)
        assert MentorAttentionPreference.objects.get(event=w.event, member=actor).muted_until == at + timedelta(minutes=30), (case.name, at)
    row = MentorAttentionPreference.objects.get(event=w.event, member=actor)
    configuration_workflow.mute(actor=actor, event_id=w.event.pk, payload={"operation_id": uuid4(), "expected_version": row.version, "minutes": 0})
    assert MentorAttentionPreference.objects.get(event=w.event, member=actor).muted_until is None, case.name


_O = key("events.orders_checkout", "require_orderable")
CASES = {
    _O: callable_case(_O, require_orderable),
    key("events.mentoring.configuration_workflow", "mute.mutate"): mute_mutate,
}
DATABASE_CASES = set(CASES)
