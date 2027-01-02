"""Decision 628: opening the feedback survey tells the event's attendees (optional, default on).

One personal source through the shared outbox, so each person's channel choices, per-event toggle and quiet hours apply
and the notice is translated in their language. The recipients are the members whose registration is ``attended``
(the same people the feedback form accepts). The notice is keyed on the survey and its ``opened_at`` stamp: closing and
re-opening is a new transition and tells again; a replay of the same opening never does. At delivery the source is
re-read: the survey must still be open with that stamp and the person must still be an attendee.
"""

from django.utils.translation import gettext, gettext_noop

from apps.integrations.fanout_jobs import deferred_fanout
from apps.integrations.notification_links import local_link
from apps.integrations.notification_outbox import emit

SOURCE = "events.feedback_survey"
EVENT = "feedback_survey_opened"
SUBJECT = gettext_noop("Tell us how %(title)s went")
TEXT = gettext_noop("The feedback survey for %(title)s is open. Open your event history to share your feedback.")


def _stamp(survey):
    return survey.opened_at.isoformat()


def _copy(event, space):
    """Bind this person's space now: the loop below moves on before the outbox renders."""
    return lambda: {"subject": gettext(SUBJECT) % {"title": event.title},
                    "text": gettext(TEXT) % {"title": event.title},
                    "html": "", "link": local_link(space, "member", "events/history")}


@deferred_fanout()
def send_survey_open(event, survey_id, stamp):
    from django.db import transaction
    from .notice_admission import home_space_binding, run_admitted
    from apps.accounts.models import User
    from apps.integrations.recipients_owners import eligible_owner
    from .models import EventRegistration

    def send():
        seen = set()
        rows = (EventRegistration.objects.filter(event=event, status="attended", member__isnull=False)
                .select_related("registered_via_makerspace").order_by("pk"))
        for registration in rows.iterator(chunk_size=200):
            if registration.member_id in seen:
                continue
            seen.add(registration.member_id)
            space = registration.registered_via_makerspace or event.makerspace
            user = User.objects.filter(pk=registration.member_id).first()
            with home_space_binding(event, space):
                if user is None or not eligible_owner(space, user.pk):
                    continue
                emit(makerspace=space, recipient=user, feature="events", stream="events", event=EVENT,
                     audience="requester", dedup_key=f"ev:{SOURCE}:{survey_id}:{stamp}:{user.pk}",
                     source_kind=SOURCE, source_id=str(survey_id), revision=stamp, subject=event,
                     context={"event_id": event.pk, "survey_id": survey_id},
                     rendered=_copy(event, space))
    transaction.on_commit(lambda: run_admitted(event, send))


# No job transaction: the send runs at once inside the job, so a failure there retries the job (dedup keys).
send_survey_open.__wrapped__.fanout_autonomous = True


def survey_open_notice(event, survey):
    """Plain function so the call site passes ids; the fan-out job carries only ids and the opening stamp."""
    send_survey_open(event, survey.pk, _stamp(survey))


def eligible(envelope):
    from django.db.models import Q
    from apps.makerspaces.platform import module_enabled
    from apps.makerspaces.servability import is_servable
    from .models import Event, EventFeedbackSurvey, EventRegistration
    event = Event.objects.select_related("makerspace").filter(pk=envelope.context.get("event_id")).first()
    if (event is None or envelope.event != EVENT or envelope.audience != "requester"
            or not is_servable(event.makerspace) or not module_enabled(event.makerspace, "events")):
        return False
    survey = EventFeedbackSurvey.objects.filter(pk=envelope.context.get("survey_id"), event=event, is_open=True).first()
    return bool(survey is not None and str(survey.pk) == str(envelope.source_id)
                and survey.opened_at is not None and _stamp(survey) == envelope.revision
                and EventRegistration.objects.filter(
                    Q(registered_via_makerspace_id=envelope.makerspace_id)
                    | Q(registered_via_makerspace__isnull=True, event__makerspace_id=envelope.makerspace_id),
                    event=event, member_id=envelope.recipient_id, status="attended",
                ).exists())


def register():
    from apps.integrations.notification_sources import NotificationSource, register_source
    register_source(SOURCE, NotificationSource(eligible))
