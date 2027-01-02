"""Round 11 lane ``el``, round 3, shape F: persisted event rows gated on the clock (decision 760).

A real ``Event`` (and registration / invite / survey where the function reads one) is stored in a live New York
space with the decisive instant at the scenario day's end (the next local midnight, never the UTC midnight); the
real function runs with the clock at end-1us, end and end+1us. A second space's event must never change the answer.
"""
from datetime import timedelta

from django.http import Http404

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_el_02_census_D04 import edges, freeze
from tests.census.scenarios_census_D04 import key


def make_event(space, starts_at, ends_at, **values):
    from apps.events.models import Event
    defaults = dict(title="Census event", status=Event.Status.PUBLISHED, is_public=True,
                    page_state=Event.PageState.LIVE, listing=Event.Listing.LISTED)
    return Event.objects.create(makerspace=space, starts_at=starts_at, ends_at=ends_at, **{**defaults, **values})


def world_with_event(case, *, starts_after=False, **values):
    world, stranger = seed_world(case.now), seed_world(case.now)
    end = case.bounds[1]
    span = (end, end + timedelta(hours=3)) if starts_after else (end - timedelta(hours=3), end)
    event = make_event(world.space, *span, **values)
    make_event(stranger.space, *span, title="Foreign event", **values)
    return world, event


def pks(rows):
    return [row.pk for row in rows]


def public_listing(case, invoke, patch):
    world, event = world_with_event(case)
    for at, listed in zip(edges(case), (True, True, False), strict=True):
        freeze(patch, at)
        assert pks(invoke(world.space)) == ([event.pk] if listed else []), at  # listed until its end instant


def member_events(case, invoke, patch):
    world, event = world_with_event(case)
    for at, listed in zip(edges(case), (True, True, False), strict=True):
        freeze(patch, at)
        assert pks(invoke(world.space)) == ([event.pk] if listed else []), at


def feedback_page(case, invoke, patch):
    from apps.events.models_feedback import EventFeedbackSurvey
    world, event = world_with_event(case)
    EventFeedbackSurvey.objects.create(event=event, title="Census", questions=[{"id": "q1", "label": "Score", "type": "number", "options": [], "required": False}],
                                         is_open=True)
    for at, found in zip(edges(case), (False, True, True), strict=True):
        freeze(patch, at)
        try:
            got, survey = invoke(world.space, event.public_token)
        except Http404:
            assert not found, at
        else:
            assert found and got.pk == event.pk and survey.event_id == event.pk, at  # feedback opens AT the end


def live_invites(case, invoke, patch):
    from apps.events.models import EventInvite
    world, event = world_with_event(case)
    end = case.bounds[1]
    timed = EventInvite.objects.create(makerspace=world.space, event=event, expires_at=end)
    forever = EventInvite.objects.create(makerspace=world.space, event=event)
    EventInvite.objects.create(makerspace=world.space, event=event, expires_at=end + timedelta(days=1), revoked_at=case.now)
    rows = EventInvite.objects.filter(event=event)
    for at, want in zip(edges(case), ({timed.pk, forever.pk}, {forever.pk}, {forever.pk}), strict=True):
        assert set(pks(invoke(rows, at))) == want, at  # revoked never lives, "no expiry" always does


def approval_queue(case, invoke, patch):
    from apps.events.models import EventRegistration
    world, event = world_with_event(case)
    EventRegistration.objects.create(event=event, member=world.actor, name="Ada", email="ada@example.test", phone="1",
                                     status=EventRegistration.Status.PENDING_APPROVAL)
    for at, listed in zip(edges(case), (True, False, False), strict=True):
        rows = invoke(world.space, at)
        assert rows == ([{"event_id": event.pk, "event__title": "Census event", "count": 1}] if listed else []), at


def upcoming_registrations(case, invoke, patch):
    from apps.events.models import EventRegistration
    world, event = world_with_event(case, starts_after=True)
    row = EventRegistration.objects.create(event=event, member=world.actor, name="Ada", email="ada@example.test",
                                           phone="1", status=EventRegistration.Status.REGISTERED)
    for at, listed in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        assert pks(invoke(world.actor)) == ([row.pk] if listed else []), at  # an event that has started is not upcoming


def upcoming_occurrences(case, invoke, patch):
    from datetime import time

    from apps.events.models import EventSeries
    world, stranger = seed_world(case.now), seed_world(case.now)
    end = case.bounds[1]
    series = EventSeries.objects.create(makerspace=world.space, title="Census series", recurrence_timezone="America/New_York",
                                        dtstart_local_date=case.date, dtstart_local_time=time(10),
                                        recurrence_rule="FREQ=WEEKLY", duration_minutes=60)
    event = make_event(world.space, end, end + timedelta(hours=1), series=series, series_revision=1,
                       series_occurrence_key="occ:first")
    for at, listed in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        assert pks(invoke(series)) == ([event.pk] if listed else []), at  # an occurrence stops counting when it starts


_WITNESSES = (
    ("events.website_visibility", "public_events", public_listing),
    ("events.views_member_events", "_collaborative_events", member_events),
    ("events.views_feedback_public", "_public_feedback_event", feedback_page),
    ("events.series_invites", "_live", live_invites),
    ("events.approval_digest", "waiting", approval_queue),
    ("events.notices_r2_l2", "_upcoming", upcoming_registrations),
    ("events.passes", "covered_occurrences", upcoming_occurrences),
)


def adapter(operation, witness):
    def exercise(invoke, scenario, patch):
        witness(scenario, invoke, patch)
    return callable_case(operation, exercise)


CASES = {key(module, name): adapter(key(module, name), witness) for module, name, witness in _WITNESSES}
DATABASE_CASES = set(CASES)
