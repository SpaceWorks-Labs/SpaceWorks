"""Round 28 shard 03 (decisions 627, 760): judge window, survey gate and two event HTTP reads on the CX world (``round11_r23_world_cx.cx_world``, New York space).

* ``contracts.read_registration.judge_assignment``                a judge reaches an assignment only inside the round window ``[opens_at, closes_at)``
* ``views_feedback_member._survey_for_registration``             the survey exists for the member only once the event ENDED (``now >= ends_at``)
* ``views_registration_queue.EventRegistrationQueueView.get``    the staff queue lists waiting sign-ups of events that have not ended (``ends_at >= now``, inclusive)
* ``views_organization_audience.EventOrganizationEligibilityView.get``  eligibility closes at ``registration_cutoff_at`` (reason ``registration_closed``)
"""
from django.http import Http404
from rest_framework.exceptions import NotFound
from rest_framework.test import APIRequestFactory, force_authenticate

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r23_world_cx_census_D04 import DAY, cx_world, freeze, probes
from tests.census.scenarios_census_D04 import key

_E = "events."


def judge_assignment(invoke, case, patch):
    from tests.events.judging_world_cx11a_a2 import assignment, open_round as open_weighted
    for field in ("opens_at", "closes_at"):
        with cx_world(case, patch) as w:
            setattr(w.rows["round"], field, w.end)
            if field == "opens_at":
                w.rows["round"].closes_at = w.end + 20 * DAY
            round_ = open_weighted(w.rows)
            row = assignment(w.rows, round_, w.judge)
            wanted = (False, True, True) if field == "opens_at" else (True, False, False)
            for at, reachable in zip(probes(case)[1], wanted, strict=True):
                freeze(patch, at)
                try:
                    got = invoke(actor_id=w.actor.pk, event_id=w.event.pk, snapshot_id=row.submission_snapshot_id)
                except Http404:
                    got = None
                assert (got is not None) is reachable, (case.name, field, at)
                assert got is None or got.pk == row.pk


def survey(invoke, case, patch):
    from apps.events.models import Event, EventFeedbackSurvey
    with cx_world(case, patch) as w:
        Event.objects.filter(pk=w.event.pk).update(ends_at=w.end)
        EventFeedbackSurvey.objects.create(event=w.event, title="Census", is_open=True, questions=[
            {"id": "comment", "label": "Your feedback", "type": "paragraph", "options": [], "required": False}])
        registration = w.rows["registration"]
        registration.event.refresh_from_db()
        for at, open_ in zip(probes(case)[1], (False, True, True), strict=True):
            freeze(patch, at)
            try:
                invoke(registration)
                got = True
            except NotFound:
                got = False
            assert got is open_, (case.name, at)


def queue(invoke, case, patch):
    from uuid import uuid4
    from django.urls import reverse
    from apps.events.models import Event, EventRegistration
    from apps.makerspaces.models import Makerspace
    from tests.events.collab_helpers import client_for
    from tests.events.orders_helpers import l6_space, make_staff, verified
    # The routed request: the view runs ``event_authority.require`` per event on the page, which publishes the private-read admission (decision 1044). A plain committed-style world, no source-gate lock.
    end = case.bounds[1]
    space = l6_space("queue-" + uuid4().hex[:8])
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    staff, member = make_staff(space), verified("queue-m-" + uuid4().hex[:8])
    event = Event.objects.create(makerspace=space, title="Soldering", starts_at=end - DAY, ends_at=end, registration_audience="accounts",
                                 is_public=True, status="published", capacity=1)
    EventRegistration.objects.create(event=event, member=member, name="ana", email="ana@example.test", phone="", status="pending_approval")
    for at, listed in zip(probes(case)[1], (True, True, False), strict=True):
        freeze(patch, at)
        response = client_for(staff).get(reverse("admin-event-registration-queue", kwargs={"makerspace_id": space.pk}))
        assert response.status_code == 200, (case.name, at, response.status_code)
        assert (response.data["count"] == 1) is listed, (case.name, at, response.data)


def eligibility(invoke, case, patch):
    from apps.events.models import Event
    from apps.events.views_organization_audience import EventOrganizationEligibilityView
    with cx_world(case, patch, plain=True) as w:
        Event.objects.filter(pk=w.event.pk).update(starts_at=w.end, registration_cutoff_at=w.end)
        for at, open_ in zip(probes(case)[1], (True, False, False), strict=True):
            freeze(patch, at)
            request = APIRequestFactory().get("/")
            force_authenticate(request, user=w.actor)
            response = EventOrganizationEligibilityView.as_view()(request, makerspace_slug=w.space.slug, public_token=w.event.public_token)
            assert response.status_code == 200, (case.name, at, response.status_code)
            assert response.data["eligible"] is open_, (case.name, at, response.data)
            assert response.data["reason"] == (None if open_ else "registration_closed"), (case.name, at)


def _k(module, name):
    return key(_E + module, name)


CASES = {_k(module, name): callable_case(_k(module, name), fn) for module, name, fn in (
    ("contracts.read_registration", "judge_assignment", judge_assignment),
    ("views_feedback_member", "_survey_for_registration", survey),
    ("views_registration_queue", "EventRegistrationQueueView.get", queue),
    ("views_organization_audience", "EventOrganizationEligibilityView.get", eligibility),
)}
DATABASE_CASES = set(CASES)
