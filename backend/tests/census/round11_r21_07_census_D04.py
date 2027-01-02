"""Round 21 shard 07 (decisions 627, 760): live source checks of the contributor / mentor personal notices.

* ``runtime_notices.contribution_recipients``  a duty notice reaches the volunteer only while ``shift.starts_at > now``, a cancelled duty or office hour its people
  only while its ``ends_at > now`` (EXCLUSIVE, decision 2464)
* ``runtime_notices.help_eligible``            a created-help alert stays deliverable only while ``min(event end, expires_at) > now`` (EXCLUSIVE) on an open request
"""
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r17_world_census_D04 import DAY, help_world, probes, set_event_window
from tests.census.round11_r21_world_census_D04 import HOUR, add_shift, freeze, new_volunteer, shift_world, signup
from tests.census.scenarios_census_D04 import key


def recipients(invoke, case, patch):
    from apps.events.contributions.models import EventRoleAssignment
    from apps.events.contributions.models_notices import EventContributorNotice
    from apps.events.mentoring.models import OfficeHoursBooking
    w = shift_world(case, patch)

    def notice(kind, generation, **subject):
        return EventContributorNotice.objects.create(event=w.event, makerspace=w.space, kind=kind, generation=generation,
                                                     available_at=w.end - DAY, **subject)

    def duty(kind, starts, state):
        user, role = new_volunteer(w)
        shift = add_shift(w, starts, length=2 * HOUR)
        return notice(kind, shift.version, signup=signup(w, shift, user, role, state)), {user.pk}

    def office_hour():
        booker, _role = new_volunteer(w)
        mentor, _role = new_volunteer(w)
        mentoring = EventRoleAssignment.objects.create(event=w.event, makerspace=w.space, member=mentor, role="mentor",
                                                       state="approved", approved_by=w.issuer)
        slot = add_shift(w, w.end - 2 * HOUR, length=2 * HOUR, kind="office_hours", mentor_assignment=mentoring)
        booking = OfficeHoursBooking.objects.create(event=w.event, makerspace=w.space, slot=slot, booked_by=booker,
                                                    mentor_assignment=mentoring, operation_uuid=uuid4(), state="cancelled")
        return notice("cancelled", slot.version, booking=booking), {booker.pk, mentor.pk}

    rows = {"duty that starts at end": duty("week", w.end, "approved"),
            "cancelled duty that ends at end": duty("cancelled", w.end - 2 * HOUR, "withdrawn"),
            "cancelled office hour that ends at end": office_hour()}
    for at, live in zip(probes(case)[1], (True, False, False), strict=True):
        freeze(patch, at)
        for name, (row, people) in rows.items():
            assert set(invoke(row)) == (people if live else set()), (case.name, name, at)


def help_alert(invoke, case, patch):
    from apps.events.mentoring import help_workflow
    from apps.events.mentoring.models import MentorNotificationIntent
    from apps.events.contributions.models_roles import EventRoleAssignment
    from apps.events.mentoring.models import MentorProfile
    from apps.integrations.notification_catalog_events_programme import MENTOR_HELP_PERSONAL_EVENT
    from tests.events.programme.mentoring.helpers import help_payload
    w = help_world(case, patch)
    window = [{"starts_at": (w.end - 30 * DAY).isoformat(), "ends_at": (w.end + 30 * DAY).isoformat()}]
    EventRoleAssignment.objects.filter(pk__in=[r.pk for r in w.roles]).update(availability=window)
    MentorProfile.objects.filter(event=w.event).update(availability=window)
    set_event_window(w, starts_at=w.end - 2 * DAY, ends_at=w.end)  # the request dies with the event, AT ``end``
    freeze(patch, w.end - HOUR / 2)  # raised half an hour before the event (and the request) ends
    row = help_workflow.create(actor=w.users[0], event_id=w.event.pk, payload=help_payload(w.team.pk)).row
    intent = MentorNotificationIntent.objects.get(request=row, kind="created")
    for at, live in zip(probes(case)[1], (True, False, False), strict=True):
        freeze(patch, at)
        for mentor in w.mentors:
            envelope = NS(event=MENTOR_HELP_PERSONAL_EVENT, source_id=intent.pk, context={"event_id": w.event.pk},
                          revision=intent.generation, makerspace_id=w.space.pk, recipient_id=mentor.pk)
            if not live:
                assert invoke(envelope) is False, (case.name, at, mentor.pk)
        if live:
            assert any(invoke(NS(event=MENTOR_HELP_PERSONAL_EVENT, source_id=intent.pk, context={"event_id": w.event.pk},
                                 revision=intent.generation, makerspace_id=w.space.pk, recipient_id=mentor.pk))
                       for mentor in w.mentors), (case.name, at, "a mentor on shift is still eligible")


_K = "events.contributions.runtime_notices"
CASES = {
    key(_K, "contribution_recipients"): callable_case(key(_K, "contribution_recipients"), recipients),
    key(_K, "help_eligible"): callable_case(key(_K, "help_eligible"), help_alert),
}
DATABASE_CASES = set(CASES)
