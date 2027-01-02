"""A machine went out of service over existing bookings, or came back (persona-fx-machines F1).

Called by `machines.out_of_service` for every caller of `status_tracking.change_status`, so
the drawer, a work order and the Issue service-state page tell people the same way, once:

* each booker of the machine's time until it is expected back gets the existing
  `notify.bookers_machine_repair` email; when the machine is back, the same bookers get
  `notify.bookers_machine_back`;
* the space's booking staff get ONE summary per out-of-service period through the pipeline,
  as for a room outage (`room_outage_notices.staff_notice`): the machine and how many bookings
  fall inside the window, never who made them. It travels as the bookings family's
  `room_outage` event (a machine's time is booked as a bookable space, and staff already choose
  how they hear about a bookable space going out of service), from its own source, re-checked
  at send: the machine must still be down in the same period.
"""

from django.utils.translation import gettext, ngettext
from apps.hardware_requests.notifications_p2 import fanout, revision, safe_adapter
from apps.makerspaces.local_time import to_local
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.servability import is_servable
from apps.operations.notifications_p2 import staff_link

from . import notify

SOURCE = "maintenance.machine_outage"
EVENT = "room_outage"


def _on(space):
    return is_servable(space) and module_enabled(space, "bookings") and module_enabled(space, "machines")


def _version(event):
    return revision("MachineStatusEvent", event.pk, "staff")


@safe_adapter
def staff_notice(machine, bookings, expected_back_at, event):
    space = machine.makerspace
    if event is None or not bookings or not _on(space):
        return None
    back = ""
    if expected_back_at is not None:
        back = " " + gettext("It is expected back {time}.").format(
            time=f"{to_local(space, expected_back_at):%Y-%m-%d %H:%M %Z}")
    count = len(bookings)
    text = ngettext(
        "%(machine)s is out of service.%(back)s %(count)s booking falls in this time. "
        "Review it in Bookings: cancel it or keep it.",
        "%(machine)s is out of service.%(back)s %(count)s bookings fall in this time. "
        "Review each one in Bookings: cancel it or keep it.",
        count,
    ) % {"machine": machine.name, "back": back, "count": count}
    room_id = bookings[0].space_id
    return fanout(space=space, feature="bookings", stream="bookings", event=EVENT, kind=SOURCE,
                  source=str(event.pk), version=_version(event), subject=machine,
                  staff={"subject": (gettext("%(machine)s is out of service") % {"machine": machine.name})[:200],
                         "text": text, "html": "", "link": staff_link(space, f"bookings?space={room_id}")},
                  context={"machine_id": machine.pk, "space_id": room_id}, staff_context={"space_id": room_id})


def machine_down(machine, bookings, expected_back_at=None, event=None):
    """Bookers by email (as before), booking staff by one summary. Returns emails queued."""
    staff_notice(machine, bookings, expected_back_at, event)
    return notify.bookers_machine_repair(machine, bookings, expected_back_at)


def machine_back(machine, bookings):
    return notify.bookers_machine_back(machine, bookings)


def eligible(envelope):
    from apps.machines.constants import MACHINE_DOWNTIME_STATES
    from apps.machines.models import Machine
    from apps.machines.models_tracking import MachineStatusEvent
    if envelope.event != EVENT or envelope.audience != "staff":
        return False
    event = MachineStatusEvent.objects.filter(pk=envelope.source_id, makerspace_id=envelope.makerspace_id).first()
    if event is None or event.to_status not in MACHINE_DOWNTIME_STATES:
        return False
    machine = Machine.objects.select_related("makerspace").filter(
        pk=event.machine_id, makerspace_id=envelope.makerspace_id).first()
    if machine is None or machine.status not in MACHINE_DOWNTIME_STATES or not _on(machine.makerspace):
        return False
    came_back = MachineStatusEvent.objects.filter(machine_id=machine.pk, pk__gt=event.pk).exclude(
        to_status__in=MACHINE_DOWNTIME_STATES).exists()
    return not came_back and envelope.revision == _version(event)


def register():
    from apps.integrations.notification_sources import NotificationSource, register_source
    register_source(SOURCE, NotificationSource(eligible))
