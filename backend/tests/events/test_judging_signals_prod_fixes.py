"""Private nomination projections and standing-first module refusals (541)."""
from uuid import uuid4

import pytest

from apps.events.contributions.models_roles import EventRoleAssignment
from apps.events.judging.provider_runtime import JudgingProviders
from apps.events.mentoring.models_rounds import MentorNomination, MentorRound
from tests.events.checkin_helpers import make_member
from tests.events.route_helpers_cx11a_a2 import missing_event, send, staff_world
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes, no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
def test_private_signals_count_repeat_nominations_without_practice_or_score_writes(native):
    space, client, _, rows = staff_world(native)
    event, mentor, team = rows["event"], rows["role"], rows["team"]
    for index in range(1, 4):
        if index == 2:
            # Historical nominations survive a role ending and the same person returning.
            mentor.state = "withdrawn"
            mentor.save(update_fields=["state"])
            mentor = EventRoleAssignment.objects.create(event=event, makerspace=space,
                member=mentor.member, role="mentor", state="approved", approved_by=mentor.member)
        round_ = rows["mentor_round"] if index == 1 else MentorRound.objects.create(
            event=event, makerspace=space, index=index, key=f"signals-{index}", label="Signals round",
            opens_at=event.starts_at, closes_at=event.ends_at,
            practice_run_id=uuid4() if index == 3 else None)
        MentorNomination.objects.create(event=event, makerspace=space, mentor=mentor, team=team, round=round_)
    other_mentor = EventRoleAssignment.objects.create(event=event, makerspace=space,
        member=make_member(space, username="signals-second-mentor"), role="mentor", state="approved",
        approved_by=mentor.member)
    MentorNomination.objects.create(event=event, makerspace=space, mentor=other_mentor, team=team,
                                   round=rows["mentor_round"])
    expected = {"team_id": team.pk, "fresh_nominations": 2, "repeat_nominations": 1,
        "final_rating_count": 0, "final_rating_mean": None, "top_two_picks": 0}
    before = domain_snapshot()
    with no_writes():
        signals = JudgingProviders().shortlist_signals(event_id=event.pk)
    assert signals == (expected,)
    with no_domain_writes():
        response = send(client, "admin-judging-signals", {"pk": event.pk}, method="get")
    assert response_pair(response) == (200, None)
    assert response.data == {"count": 1, "next": None, "previous": None,
                             "results": [{**expected, "team_name": team.name}]}
    assert domain_snapshot() == before


@pytest.mark.parametrize("route", ["admin-judging-signals", "admin-programme-options"])
def test_staff_module_off_is_typed_while_foreign_and_missing_events_stay_concealed(route):
    space, client, foreign, rows = world(False)
    kwargs = {"pk": rows["event"].pk}
    before = domain_snapshot()

    def assert_state(staff_pair):
        with no_domain_writes():
            own = send(client, route, kwargs, method="get")
            unrelated = send(foreign, route, kwargs, method="get")
            missing = send(foreign, route, missing_event(kwargs), method="get")
            own_missing = send(client, route, missing_event(kwargs), method="get")
        assert response_pair(own) == staff_pair
        assert response_pair(unrelated) == (404, "not_found")
        assert response_pair(missing) == (404, "not_found")
        assert response_pair(own_missing) == (404, "not_found")
        assert unrelated.content == missing.content
        if staff_pair == (404, "module_disabled"):
            assert own.data["module"] == "events"
        assert domain_snapshot() == before

    assert_state((200, None))
    field, original_switch = disable(space, "events")
    assert_state((404, "module_disabled"))
    restore(space, field, original_switch)
    assert_state((200, None))


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("route", ["admin-judging-signals", "admin-programme-options"])
def test_real_credentials_conceal_foreign_and_missing_events_at_surface_policy(route, native):
    # 506/524: JWT admission precedes the view's scoped 404 boundary.
    space, _, foreign, rows = staff_world(native)
    kwargs = {"pk": rows["event"].pk}
    before = domain_snapshot()
    for enabled in (True, False, True):
        if not enabled:
            field, original = disable(space, "events")
        elif "original" in locals():
            restore(space, field, original)
        with no_domain_writes():
            unrelated = send(foreign, route, kwargs, method="get")
            absent = send(foreign, route, missing_event(kwargs), method="get")
        assert response_pair(unrelated) == (403, "permission_denied")
        assert response_pair(absent) == (403, "permission_denied")
        if native:
            # 625: an event id in the path is an object lookup, so foreign == missing, byte for byte.
            assert str(unrelated.data["detail"]) == "A staff role in this makerspace is required."
            assert unrelated.content == absent.content
        else:
            assert unrelated.content == absent.content
        assert domain_snapshot() == before
