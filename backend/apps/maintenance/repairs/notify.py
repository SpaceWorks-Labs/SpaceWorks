"""Who hears about an issue, and how (#103, #93; fail safe, never blocking a workflow).

* A new report, and a quote waiting for approval, reach that area's manager and the
  Space Manager through their own notification channels: machines through the
  `maintenance` family (scoped to the machine type), items through `hardware_requests`
  (the Inventory Manager's family), rooms through `bookings`.
* The reporter gets a plain "fixed" email (members and account-less borrowers alike).
* Bookers inside a room outage, or holding time on a machine taken out for repair, get an
  email naming the room or machine and the window.

Bodies carry ids, the subject's name and the issue title -- never a reporter's or a
contractor's contact details.
"""

import logging

from django.utils.translation import gettext

from apps.accounts import rbac
from apps.hardware_requests.notifications_p2 import fanout, revision, safe_adapter
from apps.integrations.destinations import NotificationScope
from apps.integrations.notification_sources import NotificationSource, register_source
from apps.makerspaces.local_time import to_local
from config.locale_resolution import override_for

from . import areas

logger = logging.getLogger(__name__)
KIND = "maintenance.issue_report"
FAMILY = {areas.MACHINES: ("maintenance", "maintenance"), areas.INVENTORY: ("hardware_requests", "hardware"),
          areas.ROOMS: ("bookings", "bookings")}
STAFF_EVENTS = ("issue_reported", "repair_quote_pending")


def subject_label(issue):
    subject = issue.subject
    return getattr(subject, "name", "") or getattr(subject, "asset_tag", "") or str(subject)


def version(issue, event):
    return revision(issue.pk, event, issue.state, issue.quote_state, issue.updated_at)


def eligible(envelope):
    from apps.maintenance.models import IssueReport
    row = rbac.scope_notification_policy(IssueReport.objects.all(), makerspace_id=envelope.makerspace_id).filter(
        pk=envelope.source_id).first()
    if row is None or envelope.audience != "staff" or envelope.event not in STAFF_EVENTS:
        return False
    if version(row, envelope.event) != envelope.revision or not areas.area_on(envelope.makerspace, row.area):
        return False
    if envelope.event == "repair_quote_pending" and row.quote_state != row.QuoteState.PENDING:
        return False
    return row.state in IssueReport.OPEN_STATES


@safe_adapter
def staff(issue, event):
    feature, stream = FAMILY[issue.area]
    with override_for(makerspace=issue.makerspace):
        label = subject_label(issue)
        if event == "issue_reported":
            text = gettext("Issue #{id} reported on {name}: {title}. Review it in the staff console.").format(
                id=issue.pk, name=label, title=issue.title)
            title = gettext("Issue reported")
        else:
            text = gettext("A repair quote on issue #{id} ({name}) is waiting for your approval.").format(
                id=issue.pk, name=label)
            title = gettext("Repair quote awaiting approval")
    scope = NotificationScope(machine=issue.machine) if issue.machine_id else None
    return fanout(space=issue.makerspace, feature=feature, stream=stream, event=event, kind=KIND,
                  source=issue.pk, version=version(issue, event), subject=issue, scope=scope,
                  staff={"subject": title, "text": text},
                  context={"issue_id": issue.pk, "area": issue.area},
                  staff_context={"issue_id": issue.pk})


def _email(space, to, subject, body, *, event, feature, recipient_id=None):
    from apps.integrations.email import send_makerspace_email
    try:
        return send_makerspace_email(space, subject, body, [to], stream="maintenance", event=event,
                                     audience="requester", recipient_id=recipient_id, feature=feature)
    except Exception as exc:  # outbound mail never breaks the workflow
        logger.warning("repairs_email_failed", extra={"makerspace_id": space.pk, "event": event,
                                                      "error_class": type(exc).__name__})
        return 0


def reporter_fixed(issue):
    """The reporter's own notice (#103). Returns whether a mail was queued."""
    from .repair_closed_notices import notify_reporter
    # Decision 221(f): through the pipeline (preferences, quiet hours); the direct email is kept
    # unless the reporter's own channel already emails the same message.
    result = notify_reporter(issue)
    return bool(result is not None and (result.scheduled or issue.reporter_email or
                                        (issue.reporter_id and issue.reporter and issue.reporter.email)))


def loan_borrower_repair(issue, outcome):
    """Tell the borrower the repair of what they returned damaged is done (`fixed`) or was
    closed without one (`rejected`). Only for a loan handoff; never staff notes or costs.

    Decision 221(f): through the pipeline (preferences, quiet hours); an account-less
    borrower keeps one direct email. Returns whether the borrower was told.
    """
    from .loan_borrower_notices import notify_borrower
    result = notify_borrower(issue, outcome)
    return result is not None


def _booker_email(space, booking, name, expected_back_at, *, event):
    with override_for(makerspace=space):
        subject = gettext("{name} is out of service").format(name=name)[:200]
        intro = (gettext("{name} at {space} is out of service for repair.") if event == "machine_repair"
                 else gettext("{name} at {space} is out of service.")).format(name=name, space=space.name)
        if expected_back_at is not None:
            expected_local = to_local(space, expected_back_at)
            intro += " " + gettext("It is expected back {time}.").format(time=f"{expected_local:%Y-%m-%d %H:%M %Z}")
        booking_text = gettext(
            "Your booking #{id} falls in this time. The space will contact you about it."
        ).format(id=booking.pk)
    return _email(space, booking.email, subject, f"{intro}\n\n{booking_text}",
                  event=event, feature="bookings", recipient_id=booking.member_id)


def bookers_outage(outage, bookings):
    """Each affected booker hears the room is out of service; staff decide on each booking.

    Account bookers get a `bookings.room_outage` envelope (their own channels); account-less
    guests keep the direct email to the booking's address. Booking staff get one summary.
    """
    from apps.bookings.event_link_notices import room_out_of_service
    from .room_outage_notices import booker_notice, staff_notice
    room = outage.room
    sent = 0
    if bookings:
        staff_notice(outage, bookings)
    for booking in bookings:
        room_out_of_service(booking, outage)  # an event it holds: its organizers (once per outage)
        if booking.member_id:
            sent += 1 if booker_notice(outage, booking) else 0
            continue
        if not booking.email:
            continue
        sent += _booker_email(outage.makerspace, booking, room.name, outage.expected_back_at, event="room_outage")
    return sent


def bookers_machine_repair(machine, bookings, expected_back_at=None):
    """Each booker of a machine taken out for repair hears it; staff decide on each booking."""
    sent = 0
    for booking in bookings:
        if not booking.email:
            continue
        sent += _booker_email(machine.makerspace, booking, machine.name, expected_back_at, event="machine_repair")
    return sent


def bookers_machine_back(machine, bookings):
    """persona-fx-machines F1: the bookers told the machine was out of service hear it is back."""
    space, sent = machine.makerspace, 0
    for booking in bookings:
        if not booking.email:
            continue
        with override_for(makerspace=space):
            subject = gettext("{name} is back in service").format(name=machine.name)[:200]
            body = gettext("{name} at {space} is back in service. Your booking #{id} is still on.").format(
                name=machine.name, space=space.name, id=booking.pk)
        sent += _email(space, booking.email, subject, body, event="machine_back_in_service", feature="bookings",
                       recipient_id=booking.member_id)
    return sent


def register():
    register_source(KIND, NotificationSource(eligible))
    from .room_outage_notices import register as register_outage_notices
    register_outage_notices()
    from .repair_closed_notices import register as register_repair_closed
    register_repair_closed()
    from .loan_borrower_notices import register as register_loan_borrower
    register_loan_borrower()
