"""Round 23 shard 15 (decisions 627, 760): mentoring round triggers and mentor availability on the CX world / r17 help world, New York space.

* ``round_triggers.fire_locked``                  a follow-up help request expires at ``min(event end, now + expiry_minutes)`` (elapsed minutes) and holds its exclusivity ``now + 5 min``;
                                                  the same trigger fired again within 60 s (``created_at >= now - 60 s``, inclusive) is suppressed, one microsecond older is not
* ``configuration_workflow.save_profile.mutate``  a mentor availability window must lie inside the event (``event.starts_at <= start < end <= event.ends_at``): the edges are accepted, one
                                                  microsecond outside either edge is refused
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.round11_r17_world_census_D04 import help_world, set_event_window
from tests.census.round11_r23_world_cx_census_D04 import DAY, EDGE, cx_world, freeze, probes
from tests.census.scenarios_census_D04 import key

MIN = timedelta(minutes=1)
SIXTY = timedelta(seconds=60)


def fire(scenario, patch):
    from apps.events.mentoring.models_queue import EventHelpRequest
    from apps.events.mentoring.round_triggers import fire_locked
    from apps.events.models import Event
    from tests.events.admitted_setup_r41_cx11a import admitted
    with cx_world(scenario, patch, plain=True) as w:
        round_, help_type, team = w.rows["mentor_round"], w.rows["help_type"], w.rows["team"]
        rule = {"key": "census", "question_id": "q1", "op": "eq", "value": True, "type_key": help_type.key}
        type(round_).objects.filter(pk=round_.pk).update(help_trigger_rules=[rule])
        round_.refresh_from_db()
        EventHelpRequest.objects.filter(event=w.event).update(state="cancelled", claimed_by=None, claim_uuid=None, claim_expires_at=None)  # the world's own open request would hit the type's open limit
        locks = NS(event_id=w.event.pk)
        for at in probes(scenario)[1]:
            for ends, expected in ((at + 30 * DAY, at + help_type.expiry_minutes * MIN), (at + MIN, at + MIN)):
                Event.objects.filter(pk=w.event.pk).update(ends_at=ends)
                event = Event.objects.get(pk=w.event.pk)
                EventHelpRequest.objects.filter(event=event, origin="round").delete()
                freeze(patch, at)
                with admitted(event, w.actor, command="mentoring.round_workflow.visit", permission="manage_team"):  # the live admission the visit command runs under
                    fire_locked(actor=w.actor, event=event, round=round_, team_id=team.pk, answers={"q1": True}, locks=locks)
                row = EventHelpRequest.objects.get(event=event, origin="round")
                assert (row.expires_at, row.exclusive_until) == (expected, at + 5 * MIN), (scenario.name, at, ends, row.expires_at)
                # dedup: a row created exactly 60 s ago suppresses the trigger; one microsecond older does not
                for age, suppressed in ((SIXTY, True), (SIXTY + EDGE, False)):
                    # a cancelled row no longer counts toward the type's open limit, so only the 60 s dedup window decides
                    EventHelpRequest.objects.filter(pk=row.pk).update(state="cancelled", claimed_by=None, claim_uuid=None, claim_expires_at=None, created_at=at - age)
                    with admitted(event, w.actor, command="mentoring.round_workflow.visit", permission="manage_team"):
                        fire_locked(actor=w.actor, event=event, round=round_, team_id=team.pk, answers={"q1": True}, locks=locks)
                    count = EventHelpRequest.objects.filter(event=event, origin="round").count()
                    assert count == (1 if suppressed else 2), (scenario.name, at, age, count)
                    EventHelpRequest.objects.filter(event=event, origin="round").exclude(pk=row.pk).delete()


def save_profile(scenario, patch):
    from apps.events.mentoring import configuration_workflow
    from apps.events.mentoring.models import MentorProfile
    from rest_framework.exceptions import ValidationError
    w = help_world(scenario, patch)
    starts, ends = w.end - 3 * DAY, w.end + 3 * DAY
    set_event_window(w, starts_at=starts, ends_at=ends)
    freeze(patch, w.end)  # inside the event: the mentor still holds authority

    def window(start, end):
        return [{"starts_at": start.isoformat().replace("+00:00", "Z"), "ends_at": end.isoformat().replace("+00:00", "Z")}]

    for start, end, ok in ((starts, ends, True), (starts - EDGE, ends, False), (starts, ends + EDGE, False), (starts, starts, False)):
        profile = MentorProfile.objects.get(assignment=w.roles[0])
        try:
            configuration_workflow.save_profile(actor=w.mentors[0], event_id=w.event.pk, assignment_id=w.roles[0].pk,
                payload={"operation_id": uuid4(), "expected_version": profile.version, "availability": window(start, end)})
            accepted = True
        except ValidationError:
            accepted = False
        assert accepted is ok, (scenario.name, start, end)
        if ok:
            assert MentorProfile.objects.get(assignment=w.roles[0]).availability == window(start, end), scenario.name


CASES = {
    key("events.mentoring.round_triggers", "fire_locked"): fire,
    key("events.mentoring.configuration_workflow", "save_profile.mutate"): save_profile,
}
DATABASE_CASES = set(CASES)
