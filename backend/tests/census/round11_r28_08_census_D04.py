"""Round 28 shard 08 (decisions 627, 760): staged-form triggers and reconcile on ``round11_r23_world_stage.stage_world`` (New York space, real definitions / participant).

* ``staged_forms.trigger_service.trigger_at``            pre-event stages trigger at the event START, post-event stages at its END, the application stage at the registration's creation, a cancelled
                                                         participant never; a virtual (creation-operation) participant triggers at the CLOCK instant
* ``staged_forms.trigger_service.require_virtual_context`` inline signup is refused ``registration_closed`` from ``registration_cutoff_at`` on (open one microsecond before)
* ``staged_forms.tasks.reconcile_event``                  the sweep creates the assignment of a published absolute-opening stage as ``scheduled`` before ``opens_at`` and ``open`` from that instant
"""
from uuid import UUID, uuid4

from rest_framework.exceptions import APIException

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r23_world_stage_census_D04 import DAY, freeze, probes, stage_world
from tests.census.scenarios_census_D04 import EDGE, key

_S = "events.staged_forms."


def trigger_at(invoke, case, patch):
    from apps.events.models import EventRegistration
    from apps.events.staged_forms.trigger_service import Participant
    from tests.events.staged_forms.conftest import definition
    w = stage_world(case, patch)
    sub = w.subject
    assert invoke(definition(w.env, key="pre" + uuid4().hex[:6], stage="pre_event"), sub) == w.event.starts_at == w.end, case.name
    assert invoke(definition(w.env, key="post" + uuid4().hex[:6], stage="post_event"), sub) == w.event.ends_at == w.end + DAY, case.name
    created = w.end - 3 * DAY - EDGE
    EventRegistration.objects.filter(pk=w.registration.pk).update(created_at=created)
    w.registration.refresh_from_db()
    assert invoke(definition(w.env, key="app" + uuid4().hex[:6], stage="application"), Participant(w.event, w.owner.pk, w.registration)) == created, case.name
    virtual = Participant(w.event, w.owner.pk, None, None, UUID(int=1))
    for at in probes(case)[1]:
        freeze(patch, at)
        assert invoke(definition(w.env, key="vir" + uuid4().hex[:6], stage="application"), virtual) == at, (case.name, at)
    EventRegistration.objects.filter(pk=w.registration.pk).update(status="cancelled")
    w.registration.refresh_from_db()
    assert invoke(definition(w.env, key="can" + uuid4().hex[:6], stage="pre_event"), Participant(w.event, w.owner.pk, w.registration)) is None, case.name


def virtual_context(invoke, case, patch):
    from apps.events.models import Event
    w = stage_world(case, patch)
    Event.objects.filter(pk=w.event.pk).update(registration_cutoff_at=w.end)
    event = Event.objects.select_related("makerspace").get(pk=w.event.pk)
    for at, open_ in zip(probes(case)[1], (True, False, False), strict=True):
        freeze(patch, at)
        try:
            invoke(event, w.owner)
            got = True
        except APIException as error:
            assert "registration_closed" in str(error.detail), (case.name, at, error.detail)
            got = False
        assert got is open_, (case.name, at)


def reconcile(invoke, case, patch):
    from apps.events.staged_forms.response_models import StageFormAssignment
    from apps.events.staged_forms.work_models import StageReconcileCursor
    from tests.events.staged_forms.conftest import definition
    w = stage_world(case, patch)
    row = definition(w.env, key="rec" + uuid4().hex[:8], opening_mode="absolute", opens_at=w.end, due_mode="absolute", due_after_seconds=None, due_at=w.end + 10 * DAY)
    for at, state in zip(probes(case)[1], ("scheduled", "open", "open"), strict=True):
        StageFormAssignment.objects.filter(stage_form=row).delete()
        StageReconcileCursor.objects.filter(event=w.event).delete()  # the sweep pages by owner id; a fresh page revisits the owner
        freeze(patch, at)
        invoke(w.event.pk)
        made = StageFormAssignment.objects.get(stage_form=row, owner_member_id=w.owner.pk)
        assert (made.state, made.opens_at) == (state, w.end), (case.name, at, made.state)


def _k(name):
    return key(_S + name[0], name[1])


_ROWS = ((("trigger_service", "trigger_at"), trigger_at), (("trigger_service", "require_virtual_context"), virtual_context), (("tasks", "reconcile_event"), reconcile))
CASES = {_k(n): callable_case(_k(n), fn) for n, fn in _ROWS}
DATABASE_CASES = set(CASES)
