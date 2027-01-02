"""Source-backed judging notices recheck assignments and released results."""

from contextlib import contextmanager

from django.utils.translation import gettext
from apps.accounts.staff_identity import person_q
from apps.accounts.models import User
from apps.integrations.notification_outbox import emit
from apps.integrations.notification_sources import NotificationSource, register_source
from .models_results import JudgingNotice, ResultPublicationState
from .models_scoring import JudgeAssignment
from .ports import runtime

SOURCE = "events.judging"
# #178-#180: stage notices on this source (recipients and copy live in submissions/stage_notices.py).
STAGE_KINDS = ("stage_shortlisted", "stage_not_shortlisted", "stage_deadline_reminder", "stage_promoted", "judge_reminder")


@contextmanager
def admitted_notice(row):
    """The registered read admission for this immutable notice's event and programme."""
    from django.http import Http404
    from apps.events.services_write_boundary import read_boundary
    def standing(fresh):
        if not JudgingNotice.objects.filter(pk=row.pk, event=fresh, kind=row.kind,
                source_id=row.source_id, revision=row.revision).exists():
            raise Http404
        runtime().require_programme(fresh)
    with read_boundary(row.event, actor=None, command="judging.provider_notices.recipients", revalidate=standing) as event:
        row.event = event
        yield row


def recipients(row):
    with admitted_notice(row):
        return admitted_recipients(row)


def admitted_recipients(row):
    runtime().require_programme(row.event)
    if row.kind in ("gallery_published", "gallery_withdrawn"):
        from apps.integrations.notification_gallery_recipients import recipients as gallery_recipients
        return gallery_recipients(row) if row.event.status in ("published", "completed") else ()
    if row.event.status != "published":
        return ()
    if row.kind in ("judge_assigned", "assignment_invalidated"):
        return assignment_recipients(row)
    if row.kind in STAGE_KINDS:
        from apps.events.submissions.stage_notices import recipients as stage_recipients
        return stage_recipients(row)
    if row.kind == "finalists_announced":
        from .finalists import published_finalists
        announcement, snapshots = published_finalists(row.event)
        if announcement is None or announcement.pk != row.source_id:
            return ()
        return tuple(sorted({pk for snapshot in snapshots for pk in snapshot.member_ids}))
    if row.kind == "peoples_choice_open":
        from .peoples_choice import notice_recipients
        return notice_recipients(row)
    if row.kind != "results_published" or not ResultPublicationState.objects.filter(event_id=row.event_id,
            current_announcement__result_id=row.source_id,
            current_announcement__result__version=row.revision).exists():
        return ()
    return tuple(sorted({pk for snapshot in runtime().snapshots(row.event_id)
                         if snapshot.current and snapshot.eligible for pk in snapshot.member_ids}))


def assignment_recipients(row):
    assignment = JudgeAssignment.objects.select_related("round").filter(
        pk=row.source_id, event_id=row.event_id, version=row.revision,
        round__event_id=row.event_id).first()
    expected_state = "assigned" if row.kind == "judge_assigned" else "invalidated"
    if assignment is None or assignment.state != expected_state:
        return ()
    judge = runtime().judge(assignment.judge_role_assignment_id)
    if not judge.active or judge.event_id != row.event_id:
        return ()
    if row.kind == "judge_assigned":
        from .conflicts import eligible as assignment_eligible
        snapshot = runtime().snapshot(assignment.submission_snapshot_id)
        if assignment.round.state != "open" or not assignment_eligible(judge, snapshot, assignment.round):
            return ()
    return (judge.member_id,)


def eligible(envelope):
    row = JudgingNotice.objects.select_related("event__makerspace").filter(
        pk=envelope.source_id, event_id=envelope.context.get("event_id"),
        revision=envelope.revision, kind=envelope.event).first()
    if row is None or row.event.makerspace_id != envelope.makerspace_id:
        return False
    from django.http import Http404
    from rest_framework.exceptions import APIException
    try:
        return envelope.recipient_id in recipients(row)
    except (Http404, APIException):
        return False


def render(envelope):
    from apps.integrations.notification_links import local_link
    if envelope.event in ("judge_assigned", "assignment_invalidated"):
        return {"subject": gettext("Your judging work has changed"), "text": gettext("Open the event to review your current judging assignments."),
                "link": local_link(envelope.makerspace, "member")}
    if envelope.event in STAGE_KINDS:
        from apps.events.submissions.stage_notices import render as stage_render
        return stage_render(envelope)
    if envelope.event == "finalists_announced":
        return {"subject": gettext("Your project is a finalist"), "text": gettext("Open the event to see the published finalists."),
                "link": local_link(envelope.makerspace, "member")}
    if envelope.event == "peoples_choice_open":
        return {"subject": gettext("People's choice voting is on"), "text": gettext("Open the event's project gallery to vote for "
                "your favourite project. You have one vote, and you can change it until voting closes."),
                "link": local_link(envelope.makerspace, "member")}
    return {"subject": gettext("Event results are available"), "text": gettext("Open the event to review the published results."),
            "link": local_link(envelope.makerspace, "member")}


def deliver(notice_id):
    row = JudgingNotice.objects.select_related("event__makerspace").get(pk=notice_id)
    # The envelope's mapped fields are read and written inside the same admission that chose the
    # recipients (decision 583): the grant ends with this block, so nothing is emitted outside it.
    with admitted_notice(row):
        for user in User.objects.filter(person_q(), pk__in=admitted_recipients(row), is_active=True,
                                        access_status="active", is_tenant_dump_stub=False).order_by("pk"):
            emit(makerspace=row.event.makerspace, recipient=user, feature="events", stream="events",
                event=row.kind, audience="member", dedup_key=f"event-judging:{row.pk}:{row.revision}:{user.pk}",
                source_kind="events.gallery" if row.kind in ("gallery_published", "gallery_withdrawn") else SOURCE,
                source_id=str(row.pk), revision=str(row.revision), subject=row.event,
                context={"event_id": row.event_id}, rendered={})


def register():
    register_source(SOURCE, NotificationSource(eligible, render))
    register_source("events.gallery", NotificationSource(eligible, render))
