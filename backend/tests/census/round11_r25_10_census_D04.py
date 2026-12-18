"""Round 25 shard 10 (decisions 627, 760): the five-minute registration UNDO on the CX world (``round11_r23_world_cx.cx_world``), New York space, real service and serializer.

A cancelled registration can be restored while ``cancelled_at <= now < cancelled_at + 5 min`` (the deadline instant itself is closed).

* ``serializers_registration_admin.EventRegistrationAdminSerializer.get_restore_until``  offered (as the deadline instant) strictly before the deadline, withdrawn (``None``) AT it
* ``services_registration_tools.restore_registration``  restored one tick before the deadline, refused ``window_expired`` at and after it
"""
from datetime import timedelta

from tests.census.round11_r23_world_cx_census_D04 import DAY, cx_world, freeze, probes
from tests.census.scenarios_census_D04 import key

_E = "events."


def _cancelled(w, *, deadline):
    from uuid import uuid4
    from apps.events.models import EventRegistration
    from tests.events.checkin_helpers import make_event, register
    # a plain (non-hackathon) event of the same space: hackathon registrations restore only through the admission workflow
    event = make_event(w.space, title="Undo " + uuid4().hex[:6], starts_at=w.end + 10 * DAY, ends_at=w.end + 11 * DAY)
    row = register(event, w.rows["membership"].user)
    EventRegistration.objects.filter(pk=row.pk).update(status="cancelled", status_before_cancel="registered", cancelled_at=deadline - timedelta(minutes=5))
    return EventRegistration.objects.select_related("event", "member").get(pk=row.pk)


def restore_until(scenario, patch):
    from apps.events.serializers_registration_admin import EventRegistrationAdminSerializer
    with cx_world(scenario, patch, plain=True) as w:
        registration = _cancelled(w, deadline=w.end)
        for at, offered in zip(probes(scenario)[1], (True, False, False), strict=True):
            freeze(patch, at)
            got = EventRegistrationAdminSerializer().get_restore_until(registration)
            assert got == (w.end if offered else None), (scenario.name, at, got)


def restore(scenario, patch):
    from apps.events.models import EventRegistration
    from apps.events.services_registration_tools import restore_registration
    from apps.operations.cancellation_restore import RestoreRefused
    with cx_world(scenario, patch, plain=True) as w:
        for at, ok in zip(probes(scenario)[1], (True, False, False), strict=True):
            registration = _cancelled(w, deadline=w.end)
            freeze(patch, at)
            try:
                restore_registration(registration, actor=w.actor)
                refused = None
            except RestoreRefused as error:
                refused = error
            if ok:
                assert refused is None and EventRegistration.objects.get(pk=registration.pk).status == "registered", (scenario.name, at, refused)
            else:
                assert refused is not None and refused.detail["code"] == "window_expired", (scenario.name, at, refused)


CASES = {
    key(_E + "serializers_registration_admin", "EventRegistrationAdminSerializer.get_restore_until"): restore_until,
    key(_E + "services_registration_tools", "restore_registration"): restore,
}
DATABASE_CASES = set(CASES)
