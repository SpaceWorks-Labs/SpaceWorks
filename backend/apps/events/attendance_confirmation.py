"""Attendance confirmation, "Are you still coming?" (X43, #128 C-35).

Staff send it from the Emails tab; nothing sends it automatically. Nobody is asked twice
within 12 hours: a send reaches the people of the sender's unit (everyone, for staff without
a unit limit) who were not asked in that time, and is refused when that leaves nobody
(decision 2303). The emails go out from a bounded Celery task. Each registered person answers on their own private page, with an optional note.

With the event's "free the place on No" switch on (off by default), a No:
- on a free place cancels the registration, which releases the seat and promotes the waitlist;
- on a paid place cancels under the refund policy, which opens a refund DUE case for staff
  to decide -- money never moves automatically (#59, #60);
- on a seat from a multi-ticket order changes nothing: those are left to staff.
"""
from django.utils.translation import gettext
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core.lock_order import makerspace_write_boundary
from apps.makerspaces.platform import feature_enabled

from . import unit_scope
from .hackathons.admission_errors import fail
from .models import EventRegistration
from .models_participation import EventAttendanceReply, EventAttendanceRound, EventParticipationSettings
from .services_write_boundary import event_write
from .transfer_closing import close_waiting_offer
from apps.payments.constants import PAID_PAYMENT_STATUSES

FEATURE = "events.attendance_confirmation"
INTERVAL = timedelta(hours=12)


def holds_place(registration):
    return registration.status in (EventRegistration.Status.REGISTERED, EventRegistration.Status.ATTENDED)


def clear_for_new_place(registration, *, actor):
    """A place given up and taken again starts clean: no old ticket offer, and the old reply only in the audit history."""
    close_waiting_offer(registration, actor=actor)  # also one left waiting by a cancellation before screens-05-r3 F1
    rows = EventAttendanceReply.objects.filter(registration=registration)
    old = rows.values("answer", "effect").first()
    if old is None:
        return
    rows.delete()
    audit.record(actor, "event.attendance.reply_cleared", makerspace=registration.event.makerspace, target=registration,
                 meta={"event_id": registration.event_id, "registration_id": registration.pk,
                       "answer": old["answer"], "effect": old["effect"]})


def require_feature(event):
    if not feature_enabled(event.makerspace, FEATURE):
        fail("not_found", gettext("Not found."), status=404)


def _targets(event, actor=None):
    """Registered people; for a sender limited to one unit, that unit's people only."""
    rows = EventRegistration.objects.filter(event=event, status=EventRegistration.Status.REGISTERED,
                                            member__isnull=False, is_crew=False)
    return unit_scope.narrow(rows, actor, event.makerspace_id, "member_id")


def last_counting_round(event):
    """The send that starts the 12 hour wait. One that had nobody to e-mail does not (decision 2226)."""
    return (EventAttendanceRound.objects.filter(event=event).exclude(recipients=0)
            .exclude(state=EventAttendanceRound.State.SENT, sent=0).order_by("-created_at").first())


def _asked_lately(event, replies, now):
    """The replies of people asked within 12 hours, by anyone. A send that reached nobody asked nobody."""
    last = last_counting_round(event)
    if last is None or now - last.created_at >= INTERVAL:
        return replies.none()
    failed = EventAttendanceRound.objects.filter(event=event, state=EventAttendanceRound.State.SENT, sent=0)
    return replies.filter(reminded_at__gt=now - INTERVAL).exclude(reminded_at__in=failed.values("created_at"))


def _open_and_wait(event, replies, now):
    """(unanswered replies that may be asked now, when the first of the others may be asked again)."""
    pending = replies.filter(answer="")
    lately = _asked_lately(event, pending, now)
    first = lately.order_by("reminded_at").values_list("reminded_at", flat=True).first()
    return pending.exclude(pk__in=lately.values("pk")), first and first + INTERVAL


def next_send_at(event, actor):
    """When this person's next send can reach someone, or None when it already can."""
    targets = _targets(event, actor)
    replies = EventAttendanceReply.objects.filter(event=event, registration__in=targets)
    if targets.exclude(pk__in=replies.values("registration_id")).exists():
        return None
    askable, free_at = _open_and_wait(event, replies, timezone.now())
    return None if askable.exists() else free_at


@event_write(permission="manage_registrations")
def send(event, *, actor, kind):
    require_feature(event)
    now = timezone.now()
    if event.status != event.Status.PUBLISHED or now >= event.ends_at:
        fail("event_closed", gettext("Attendance can only be confirmed for an upcoming published event."))
    targets = _targets(event, actor)
    replies = EventAttendanceReply.objects.filter(event=event, registration__in=targets)
    if kind == EventAttendanceRound.Kind.REMINDER and not replies.exists():
        fail("attendance_not_asked", gettext("Send the confirmation before a reminder."), status=400)
    if kind == EventAttendanceRound.Kind.CONFIRMATION:
        asked = EventAttendanceReply.objects.filter(event=event).values("registration_id")
        for registration in targets.exclude(pk__in=asked):
            EventAttendanceReply.objects.create(makerspace=event.makerspace, event=event, registration=registration,
                                                asked_at=now)
    askable, free_at = _open_and_wait(event, replies, now)
    chosen = list(askable.values_list("pk", flat=True))
    if free_at and not chosen:
        fail("attendance_too_soon", gettext("Wait 12 hours between attendance emails."), status=429,
             fields={"retry_after_seconds": [str(int((free_at - now).total_seconds()))]})
    round_ = EventAttendanceRound.objects.create(makerspace=event.makerspace, event=event, kind=kind,
                                                 recipients=len(chosen), sent_by=actor)
    # The stamp says which round asked this person: delivery reaches exactly them, and their 12 hours start here.
    EventAttendanceReply.objects.filter(event=event, pk__in=chosen).update(reminded_at=round_.created_at)
    audit.record(actor, "event.attendance.sent", makerspace=event.makerspace, target=event,
                 meta={"event_id": event.pk, "round_id": round_.pk, "kind": kind, "recipients": round_.recipients})
    from .tasks_attendance import send_attendance_round_task
    transaction.on_commit(lambda: send_attendance_round_task.delay(round_.pk), robust=True)
    return round_


def deliver_round(round_id, *, limit=2000):
    """The task body: one notice per unanswered, still-registered person, at most `limit`.

    The Celery worker has no caller, so the envelopes (mapped, tenant-encrypted rows) are written under
    ``run_admitted``: one live system admission for this event (decision 1232, the 583 seam). If the event or
    the events module is gone the round is left queued: nothing is sent and nothing is claimed as sent.
    """
    from .notice_admission import run_admitted
    round_ = EventAttendanceRound.objects.select_related("event__makerspace").filter(pk=round_id).first()
    if round_ is None or round_.state == EventAttendanceRound.State.SENT:
        return 0
    event = round_.event
    if (not feature_enabled(event.makerspace, FEATURE) or event.status != event.Status.PUBLISHED
            or timezone.now() >= event.ends_at):
        return 0
    return run_admitted(round_.event, lambda: _deliver_admitted(round_, limit)) or 0


def _deliver_admitted(round_, limit):
    from .notices_r2_l21a import attendance_notice
    name = "attendance_reminder" if round_.kind == EventAttendanceRound.Kind.REMINDER else "attendance_confirmation"
    replies = list(EventAttendanceReply.objects.filter(event=round_.event, answer="", reminded_at=round_.created_at,
                                                       registration__in=_targets(round_.event))
                   .select_related("event__makerspace", "registration").order_by("pk")[:limit])
    sent = 0
    for reply in replies:
        if attendance_notice(reply, name, revision=f"r{round_.pk}") is not None:
            sent += 1
    with makerspace_write_boundary((round_.makerspace_id,), role="write", pii_tenants=()):
        EventAttendanceRound.objects.filter(pk=round_.pk, event=round_.event).update(
            sent=sent, state=EventAttendanceRound.State.SENT, finished_at=timezone.now(),
        )
    return sent


def _paid(registration):
    from apps.payments.models import Payment
    settled = PAID_PAYMENT_STATUSES
    if Payment.objects.filter(subject_type=Payment.SubjectType.EVENT_REGISTRATION, subject_id=registration.pk,
                              status__in=settled).exists():
        return True
    seat = getattr(registration, "order_seat", None)
    return bool(seat and seat.order.status == "paid" and seat.order.total > 0)


def _multi_ticket_order(registration):
    seat = getattr(registration, "order_seat", None)
    return bool(seat and seat.order.seats.exclude(status="void").count() > 1)


@event_write
def reply(registration, *, actor, answer, note=""):
    from .services_registration_state import cancel_registration
    event = registration.event
    require_feature(event)
    row = EventAttendanceReply.objects.select_for_update().filter(registration=registration).first()
    if row is None or registration.member_id != actor.pk:
        fail("not_found", gettext("Not found."), status=404)
    if timezone.now() >= event.ends_at:
        fail("event_closed", gettext("This event has ended."))
    # Only a released place is final. A group booking left to staff keeps it, so its answer can change.
    if row.effect in (EventAttendanceReply.Effect.RELEASED, EventAttendanceReply.Effect.DUE_CASE):
        fail("attendance_final", gettext("Your place was already released."))
    repeated_no = row.answer == answer == EventAttendanceReply.Answer.NO
    # A cancelled or declined registration keeps no place, so "Yes" must not say it does.
    if answer == EventAttendanceReply.Answer.YES and not holds_place(
            EventRegistration.objects.get(pk=registration.pk)):
        fail("attendance_final", gettext("Your place was already released. You can register again from the "
                                         "event page, or join the waitlist if it is full."))
    # Organisers were asked to act on a place left to them, so they hear when that "No" is taken back.
    taken_back = (row.effect == EventAttendanceReply.Effect.LEFT_TO_STAFF
                  and answer == EventAttendanceReply.Answer.YES)
    row.answer, row.note, row.replied_at = answer, note[:1000], timezone.now()
    if answer == EventAttendanceReply.Answer.YES:
        row.effect = EventAttendanceReply.Effect.NONE
    elif (row.effect == EventAttendanceReply.Effect.NONE
            and EventParticipationSettings.for_event(event).attendance_free_on_no):
        locked = EventRegistration.objects.get(pk=registration.pk)
        if locked.status == EventRegistration.Status.REGISTERED:
            if _multi_ticket_order(locked):
                row.effect = EventAttendanceReply.Effect.LEFT_TO_STAFF
            else:
                paid = _paid(locked)
                cancel_registration(locked, actor=None)
                row.effect = EventAttendanceReply.Effect.DUE_CASE if paid else EventAttendanceReply.Effect.RELEASED
    row.save()
    audit.record(actor, "event.attendance.replied", makerspace=event.makerspace, target=registration,
                 meta={"event_id": event.pk, "registration_id": registration.pk, "answer": answer, "effect": row.effect})
    if taken_back or (answer == EventAttendanceReply.Answer.NO and not repeated_no):
        from .notices_r2_l21a import reply_notice
        reply_notice(row)
    return row
