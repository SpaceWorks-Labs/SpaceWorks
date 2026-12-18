"""Round 21 shard 09 (decisions 627, 760): mentoring office-hour booking on the r17 programme world (``round11_r17_world.help_world``), New York space.

* ``office_hours_workflow.book.mutate``   a booking is refused with ``slot_closed`` when ``signup_deadline <= now`` (and ``starts_at <= now``): the instant itself is already closed
* ``office_hours_workflow.cancel.mutate`` a team cancels only while ``now < slot.starts_at`` (EXCLUSIVE); at the start instant it is ``slot_started``
* ``office_hours_workflow.book.authorize`` / ``cancel.authorize``  the team-eligibility check is asked about the exact clock (``at = now``)
"""
from uuid import uuid4

from tests.census.round11_r17_world_census_D04 import DAY, help_world, probes
from tests.census.round11_r21_world_census_D04 import HOUR
from tests.census.round11_r5_world_census_D04 import freeze


def _world(case, patch):
    from apps.events.contributions.models import EventRolePosting
    w = help_world(case, patch)
    from tests.census.round11_r21_08_census_D04 import _windows, _far
    _windows(w, _far(w), _far(w))
    w.posting = EventRolePosting.objects.create(event=w.event, makerspace=w.space, role="volunteer", title="Census office hours", state="open",
                                                opens_at=w.end - 30 * DAY, closes_at=w.end + 30 * DAY)
    return w


def _slot(w, starts, deadline):
    from apps.events.contributions.models import EventShift
    return EventShift.objects.create(event=w.event, makerspace=w.space, posting=w.posting, kind="office_hours", mentor_assignment=w.roles[0],
                                     starts_at=starts, ends_at=starts + HOUR, signup_deadline=deadline, task="Census office hours",
                                     capacity=0, state="open", approval_required=False)


def _booking(w, slot):
    from apps.events.mentoring.models import OfficeHoursBooking
    return OfficeHoursBooking.objects.create(event=w.event, makerspace=w.space, slot=slot, team=w.team, booked_by=w.users[0],
                                             mentor_assignment=w.roles[0], operation_uuid=uuid4())


def _cancel_booked(w):
    from apps.events.mentoring.models import OfficeHoursBooking
    OfficeHoursBooking.objects.filter(event=w.event, state="booked").update(state="cancelled")


def book_mutate(case, patch):
    from apps.events.contributions.errors import ProgrammeError
    from apps.events.mentoring import office_hours_workflow
    w = _world(case, patch)
    for starts, deadline in ((w.end, w.end), (w.end + HOUR, w.end)):  # the deadline alone, then deadline == start
        for at, closed in zip(probes(case)[1], (False, True, True), strict=True):
            slot = _slot(w, starts, deadline)
            freeze(patch, at)
            payload = {"operation_id": uuid4(), "expected_version": slot.version, "team_id": w.team.pk}
            try:
                office_hours_workflow.book(actor=w.users[0], event_id=w.event.pk, slot_id=slot.pk, payload=payload)
                refused = False
            except ProgrammeError as error:
                assert error.detail["code"] == "slot_closed", (case.name, at, error.detail)
                refused = True
            assert refused is closed, (case.name, starts, deadline, at)
            _cancel_booked(w)


def cancel_mutate(case, patch):
    from apps.events.contributions.errors import ProgrammeError
    from apps.events.mentoring import office_hours_workflow
    w = _world(case, patch)
    for at, started in zip(probes(case)[1], (False, True, True), strict=True):
        slot = _slot(w, w.end, w.end - HOUR)
        booking = _booking(w, slot)
        freeze(patch, at)
        payload = {"operation_id": uuid4(), "expected_version": booking.version}
        try:
            office_hours_workflow.cancel(actor=w.users[0], event_id=w.event.pk, booking_id=booking.pk, payload=payload)
            refused = False
        except ProgrammeError as error:
            assert error.detail["code"] == "slot_started", (case.name, at, error.detail)
            refused = True
        assert refused is started, (case.name, at)
        booking.refresh_from_db()
        assert booking.state == ("booked" if started else "cancelled"), (case.name, at, booking.state)


def _asks(w, patch):
    asked = []
    teams = w.adapter.teams
    original = teams.require_eligible
    patch.setattr(teams, "require_eligible", lambda **values: (asked.append(values["at"]), original(**values))[1], raising=False)
    return asked


def book_authorize(case, patch):
    from apps.events.mentoring import office_hours_workflow
    w = _world(case, patch)
    asked = _asks(w, patch)
    slot = _slot(w, w.end + 5 * DAY, w.end + 5 * DAY)
    for at in probes(case)[1]:
        freeze(patch, at)
        payload = {"operation_id": uuid4(), "expected_version": slot.version, "team_id": w.team.pk}
        office_hours_workflow.book(actor=w.users[0], event_id=w.event.pk, slot_id=slot.pk, payload=payload)
        assert asked[0] == at, (case.name, at, asked)
        asked.clear()
        _cancel_booked(w)


def cancel_authorize(case, patch):
    from apps.events.mentoring import office_hours_workflow
    w = _world(case, patch)
    asked = _asks(w, patch)
    for at in probes(case)[1]:
        booking = _booking(w, _slot(w, w.end + 5 * DAY, w.end + 4 * DAY))
        freeze(patch, at)
        payload = {"operation_id": uuid4(), "expected_version": booking.version}
        office_hours_workflow.cancel(actor=w.users[0], event_id=w.event.pk, booking_id=booking.pk, payload=payload)
        assert asked[0] == at, (case.name, at, asked)
        asked.clear()


CASES = {
    "apps/events/mentoring/office_hours_workflow.py::book.mutate": book_mutate,
    "apps/events/mentoring/office_hours_workflow.py::cancel.mutate": cancel_mutate,
    "apps/events/mentoring/office_hours_workflow.py::book.authorize": book_authorize,
    "apps/events/mentoring/office_hours_workflow.py::cancel.authorize": cancel_authorize,
}
DATABASE_CASES = set(CASES)
