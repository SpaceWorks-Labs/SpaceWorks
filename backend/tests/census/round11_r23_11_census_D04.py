"""Round 23 shard 11 (decisions 627, 760): event lifecycle and registration services on the CX world (``round11_r23_world_cx.cx_world``), New York space, real commands.

* ``services_lifecycle.publish``                    a draft publishes while ``ends_at >= now`` (an event ending AT the clock still publishes); ``ends_at < now`` is refused
* ``services_registration.register``                a signup is accepted while ``now < registration_cutoff_at`` and refused ``RegistrationClosed`` from the cutoff instant (event still running)
* ``services_registration_state.cancel_registration`` a member may cancel while ``now < starts_at - cancellation_cutoff_hours`` (elapsed hours); refused at the cutoff instant
"""
from uuid import uuid4

from tests.census.round11_r23_world_cx_census_D04 import DAY, cx_world, freeze, probes
from tests.census.scenarios_census_D04 import key

_E = "events."


def publish(scenario, patch):
    from apps.events.models import Event
    from apps.events.services_lifecycle import publish as command
    from apps.events.exceptions import EventInvalidTransition
    with cx_world(scenario, patch) as w:
        for at, refused_expected in zip(probes(scenario)[1], (False, False, True), strict=True):
            Event.objects.filter(pk=w.event.pk).update(status="draft", starts_at=w.end - DAY, ends_at=w.end)
            event = Event.objects.get(pk=w.event.pk)
            freeze(patch, at)
            try:
                command(event, actor=w.actor)
                refused = False
            except EventInvalidTransition as error:
                assert "Ended events" in str(error), (scenario.name, at, error)
                refused = True
            assert refused is refused_expected, (scenario.name, at)
            assert Event.objects.get(pk=w.event.pk).status == ("draft" if refused else "published"), (scenario.name, at)


def register(scenario, patch):
    from apps.events.exceptions import RegistrationClosed
    from apps.events.services_registration import register as command
    from tests.events.checkin_helpers import make_member
    from tests.events.checkin_helpers import make_event
    with cx_world(scenario, patch) as w:
        # A plain event of the same space: the CX event is a hackathon (signup goes through its application form).
        event = make_event(w.space, "Plain signup event", starts_at=w.end + DAY, ends_at=w.end + 10 * DAY, registration_cutoff_at=w.end)
        for at, closed in zip(probes(scenario)[1], (False, True, True), strict=True):
            member = make_member(w.space, "r23" + uuid4().hex[:8])
            freeze(patch, at)
            try:
                row = command(event, member=member, name=member.display_name, email=member.email, phone="1234567890", actor=member)
                refused = False
            except RegistrationClosed:
                refused = True
            assert refused is closed, (scenario.name, at)
            if not refused:
                assert row.member_id == member.pk and row.created_at == at, (scenario.name, at, row.created_at)


def cancel(scenario, patch):
    from apps.events.models import EventRegistration
    from apps.events.exceptions import EventInvalidTransition
    from apps.events.services_registration_state import cancel_registration
    from tests.events.checkin_helpers import make_event, make_member, register as register_member
    with cx_world(scenario, patch) as w:
        # A plain event of the same space: the CX event is a hackathon, whose registrations are mapped to applications.
        plain = make_event(w.space, "Plain census event", starts_at=w.end + DAY, ends_at=w.end + 2 * DAY, cancellation_cutoff_hours=24)
        for at, closed in zip(probes(scenario)[1], (False, True, True), strict=True):
            registration = register_member(plain, make_member(w.space, "r23" + uuid4().hex[:8]))
            freeze(patch, at)
            try:
                cancel_registration(registration, actor=registration.member, member_cancel=True)
                refused = False
            except EventInvalidTransition as error:
                assert "cancellation deadline" in str(error), (scenario.name, at, error)
                refused = True
            assert refused is closed, (scenario.name, at)
            assert EventRegistration.objects.get(pk=registration.pk).status == ("registered" if refused else "cancelled"), (scenario.name, at)


CASES = {
    key(_E + "services_lifecycle", "publish"): publish,
    key(_E + "services_registration", "register"): register,
    key(_E + "services_registration_state", "cancel_registration"): cancel,
}
DATABASE_CASES = set(CASES)
