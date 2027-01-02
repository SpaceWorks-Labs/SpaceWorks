"""Exact receipt timestamps on live event workflows."""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def result_world(case):
    from tests.census.adapters.d07_sweep_batch16_judging import scoring_control
    from tests.census.adapters.d07_sweep_batch17 import credential_io
    from tests.census.adapters.d07_sweep_batch17_judging import project_world

    world = seed_world(case.now)
    with credential_io():
        project = project_world(world)
    event, snapshot = project.objects["event"], project.objects["snapshot"]
    round_ = scoring_control(("results-finalize", "POST"), world, world.actor, event, snapshot)
    return world.actor, event, round_


def result_stamp(case, patch, *, publish):
    from apps.events.judging import results_workflow
    from apps.events.judging.models_results import EventResultRevision, ResultAnnouncement, ResultPublicationState
    from tests.census.adapters.d02_workflow_worlds import envelope

    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        with patch.context() as clock:
            freeze(clock, at - timedelta(minutes=10))
            actor, event, round_ = result_world(case)
            data = envelope(round_ids=[round_.pk], integrity_reviewed=True)
            if not publish:
                freeze(clock, at)
            result = results_workflow.finalize(event.pk, actor=actor, data=data)
            revision = EventResultRevision.objects.get(event=event, pk=result["id"])
            if not publish:
                assert (result["state"], revision.version, revision.finalized_at) == ("finalized", 1, at)
                freeze(clock, at + EDGE)
                assert results_workflow.finalize(event.pk, actor=actor, data=data) == result
                revision.refresh_from_db()
                assert revision.finalized_at == at
            else:
                freeze(clock, at)
                data = envelope(revision.version, result_revision_id=revision.pk)
                outcome = results_workflow.publish(event.pk, actor=actor, data=data)
                announced = ResultAnnouncement.objects.get(event=event, result=revision)
                state = ResultPublicationState.objects.get(event=event)
                assert (outcome["state"], announced.published_at, state.current_announcement_id) == (
                    "published", at, announced.pk)
                freeze(clock, at + EDGE)
                assert results_workflow.publish(event.pk, actor=actor, data=data) == outcome
                announced.refresh_from_db()
                assert announced.published_at == at


def sync_stamp(invoke, case, patch):
    from apps.events.checkin_tokens import build_lease
    from apps.events.models import EventCheckInEvent
    from apps.events.services_checkin_sync import validated_lease
    from tests.events.checkin_helpers import make_event, make_member, make_space, make_staff, register
    from tests.events.test_event_checkin_offline import enable_offline

    end = case.bounds[1]
    occurred = end - timedelta(minutes=1)
    freeze(patch, occurred)
    space = make_space(f"d04-sync-stamp-{case.name}")
    enable_offline(space)
    event = make_event(space, starts_at=end - timedelta(hours=1), ends_at=end + timedelta(hours=1))
    actor = make_staff(space)
    _, token = build_lease(event, kind="staff", actor_id=actor.pk)
    lease = validated_lease(token, event, kind="staff", actor=actor)
    for index, at in enumerate((end - EDGE, end, end + EDGE)):
        registration = register(event, make_member(space, f"sync-member-{index}"))
        operation_id = uuid4()
        freeze(patch, at)
        result = invoke(event, [{"operation_id": operation_id, "checkin_token": str(registration.checkin_token),
                                 "reported_occurred_at": occurred}], lease=lease, actor=actor,
                        source=EventCheckInEvent.Source.OFFLINE_SYNC, session_id=lease["lease_id"])
        assert (result["recorded_at"], [item["outcome"] for item in result["results"]]) == (at, ["applied"])
        entry = EventCheckInEvent.objects.get(event=event, operation_id=operation_id)
        assert (entry.registration_id, entry.attended_at, entry.recorded_at) == (registration.pk, occurred, at)


_RESULTS = "events.judging.results_workflow"
_SYNC = key("events.services_checkin_sync", "synchronize")
CASES = {
    key(_RESULTS, "finalize.run"): lambda case, patch: result_stamp(case, patch, publish=False),
    key(_RESULTS, "publish.run"): lambda case, patch: result_stamp(case, patch, publish=True),
    _SYNC: callable_case(_SYNC, sync_stamp),
}
TRANSACTIONAL_CASES = set(CASES)
