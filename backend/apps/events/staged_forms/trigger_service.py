"""One read-only coverage evaluator for hooks, readiness and canonical guards."""
from dataclasses import dataclass
from datetime import timedelta
from django.db.models import CharField, Q
from django.db.models.functions import Cast
from django.utils import timezone
from apps.audit.models import AuditLog
from apps.events.models import EventRegistration, EventTicketTransfer, HackathonApplication
from .milestone_models import EventStageMilestone
from .deadlines import Schedule, resolve
from .policy import StagePolicyError, validate_audience

APPLICATION_INTERRUPTION = Q(action__in=(
    "event.hackathon.application_declined", "event.hackathon.application_expired",
    "event.hackathon.application_withdrawn", "event.hackathon.application_event_cancelled",
    "event.hackathon.cohort_invalidated", "event.hackathon.application_cohort_reopened",
)) | (Q(action="event.hackathon.decision_released", meta__new_state="rejected") & ~Q(meta__old_state="rejected"))


@dataclass(frozen=True)
class Participant:
    event: object
    owner_member_id: int
    registration: object = None
    application: object = None
    creation_operation_id: object = None


def resolve_participant(*, event, owner_id, creation_operation_id=None):
    application = HackathonApplication.objects.filter(event=event, member_id=owner_id).first()
    registration = application.registration if application and application.registration_id else None
    if registration is None or registration.member_id != owner_id:
        registration = EventRegistration.objects.filter(event=event, member_id=owner_id,
            status__in=("pending_approval", "waitlisted", "registered", "attended")).first()
    if registration is None:
        registration = EventRegistration.objects.filter(event=event, member_id=owner_id).order_by("-created_at", "-pk").first()
    return Participant(event, owner_id, registration, application, creation_operation_id)


def participation_live(row):
    registration, application = row.registration, row.application
    return not (registration and registration.status in ("cancelled", "rejected")) and not (
        application and application.state in ("rejected", "declined", "expired", "withdrawn"))


def require_virtual_context(event, actor):
    """A guessed event ID/creation UUID cannot expose an unpublished signup."""
    from apps.events.registration_access import require_registration_access
    from apps.events.capacity import registration_is_open
    from apps.events.hackathons.admission_models import HackathonConfig
    from apps.events.hackathons.admission_workflow import require_application_open
    from apps.payments.event_payouts.errors import require
    if event.is_public:
        require_registration_access(event, actor)
    else:
        from apps.events.views_member_events import _collaborative_events, _active_membership
        from apps.makerspaces.models import MakerspaceMembership
        from apps.presence.guard import MemberPresenceRequired
        from types import SimpleNamespace
        allowed = False
        for membership in MakerspaceMembership.objects.filter(user=actor, status="active").select_related("makerspace"):
            if not _collaborative_events(membership.makerspace).filter(pk=event.pk).exists():
                continue
            try:
                _active_membership(SimpleNamespace(user=actor), membership.makerspace_id)
                require_registration_access(event, actor, collaborative=True, via=membership.makerspace)
            except MemberPresenceRequired:
                continue
            allowed = True
            break
        require(allowed, "not_found", status=404)
    config = HackathonConfig.objects.filter(event=event, enabled=True).first()
    if config:
        require_application_open(event, config, timezone.now())
    else:
        require(registration_is_open(event, timezone.now()), "registration_closed")


def registration_accepted_at(registration):
    # Use published canonical history, not an edit timestamp or initial pending
    # registration time. Legacy rows without that history remain conservative.
    marker = AuditLog.objects.filter(makerspace_id=registration.event.makerspace_id,
        target_type="events.eventregistration", target_id=str(registration.pk),
        created_at__gte=registration.created_at).filter(
        Q(action="event.registration_promoted") |
        Q(action__in=("event.registration_approved", "event.registration_reaccepted"), meta__new_status="registered") |
        Q(action="event.registration_created", meta__status="registered")).order_by("created_at", "pk").first()
    return marker.created_at if marker else registration.created_at


def participation_history(assignment, subject):
    from .lifecycle import frozen_policy

    # Include earlier places owned by the same actor, even when readmission creates a new row.
    registrations = EventRegistration.objects.filter(event=subject.event).order_by()
    event_ids = registrations.values(target=Cast("pk", CharField()))
    owned_ids = event_ids.filter(member_id=subject.owner_member_id)
    scope = Q(target_type="events.eventregistration") & (
        Q(target_id__in=owned_ids, action__in=("event.registration_cancelled", "event.registration_rejected"))
        | Q(target_id__in=event_ids, action="event.ticket_transferred", meta__from_member_id=subject.owner_member_id)
    )
    if subject.application:
        policy = frozen_policy(assignment)
        interruptions = APPLICATION_INTERRUPTION
        if policy.stage in ("accepted_rsvp", "pre_event", "post_event"):
            previous = ("offered", "confirmed") if policy.stage == "accepted_rsvp" and (
                policy.activation_point == "accepted") else ("confirmed",)
            interruptions |= Q(action="event.hackathon.application_waitlisted", meta__old_state__in=previous)
        scope |= Q(target_type="events.hackathonapplication", target_id=str(subject.application.pk)) & interruptions
    return AuditLog.objects.filter(scope, makerspace_id=subject.event.makerspace_id)


def participation_generation(history):
    return history.order_by("-pk").values_list("pk", flat=True).first() or 0


def _assignment_changes(row, subject):
    # Assignment and participation audits share the event lock and sequence.
    baseline = AuditLog.objects.filter(makerspace_id=subject.event.makerspace_id,
        target_type="events.stageformassignment", target_id=str(row.pk), action__in=(
            "event.stage_form.assigned", "event.stage_form.reopened", "event.stage_form.import_reactivated",
        )).order_by("-pk").values_list("pk", flat=True).first()
    history = participation_history(row, subject)
    if baseline is not None:
        return history.filter(pk__gt=baseline)
    response = getattr(row, "response", None)
    return history.filter(created_at__gt=response.created_at if response else row.triggered_at)


def same_participant(row, subject):
    return (row.registration_id, row.application_id) == (
        subject.registration.pk if subject.registration else None,
        subject.application.pk if subject.application else None,
    ) or bool(row.creation_operation_id and not row.registration_id and not row.application_id and not subject.registration
              and subject.application and subject.application.state == "draft" and subject.application.submitted_at is None)


def participation_resumed(row, subject):
    if row.imported_paused or subject.event.status == "cancelled" or not participation_live(subject):
        return False
    if row.state == "cancelled" and (row.cancellation_reason_code != "participation_cancelled"
                                    or row.cancelled_at is None or row.cancelled_by_id is not None):
        return False
    if not same_participant(row, subject):
        return bool(subject.registration and _replaced_registration(row, subject))
    return _assignment_changes(row, subject).exists()


def require_fresh_draft_participation(event, actor, stage_form_id):
    from apps.payments.event_payouts.errors import require
    from .lifecycle import frozen_policy
    from .response_models import StageFormAssignment

    assignment = StageFormAssignment.objects.filter(
        event=event, stage_form_id=stage_form_id, owner_member=actor,
    ).select_related("event", "stage_form", "registration", "application").first()
    subject = resolve_participant(event=event, owner_id=actor.pk)
    require(participation_live(subject), "not_found", status=404)
    if assignment is None:
        return
    same = same_participant(assignment, subject) and participation_live(assignment)
    if same and assignment.state != "cancelled" and not _assignment_changes(assignment, subject).exists():
        return
    require(trigger_at(frozen_policy(assignment), subject) is not None
            and ((same and assignment.state != "cancelled") or participation_resumed(assignment, subject)),
            "not_found", status=404)


def _replaced_registration(row, subject):
    previous, replacement = row.registration, subject.registration
    if (previous is None or replacement.member_id != subject.owner_member_id
            or previous.event_id != subject.event.pk or replacement.event_id != subject.event.pk):
        return False
    if previous.member_id != subject.owner_member_id:
        return previous.member_id is not None and previous.transfers.filter(
            status=EventTicketTransfer.Status.ACCEPTED, from_member_id=subject.owner_member_id,
            decided_at__lt=replacement.created_at,
        ).exists()
    if (previous.status != "cancelled" or previous.cancelled_at is None
            or previous.cancelled_at >= replacement.created_at):
        return False
    # A paid re-registration can leave the old row in place. Prove cancellation
    # of that exact row, including a staff or system cancellation.
    return AuditLog.objects.filter(makerspace_id=subject.event.makerspace_id,
        action="event.registration_cancelled", target_type="events.eventregistration",
        target_id=str(previous.pk), created_at__gte=previous.cancelled_at, created_at__lt=replacement.created_at).exists()


def matches_audience(definition, subject):
    audience = validate_audience(definition.audience)
    if audience["roles"] or audience["track_ids"]:
        from apps.events.contributions.models_roles import EventRoleAssignment
        rows = list(EventRoleAssignment.objects.filter(event=subject.event, member_id=subject.owner_member_id,
            state__in=("approved", "completed"), imported_inert=False))
        roles = {row.role for row in rows} | ({"participant"} if subject.registration or subject.application or subject.creation_operation_id else set())
        tracks = {track for row in rows for track in row.track_ids}
        from apps.events.submissions.models import HackathonSubmission
        from apps.events.hackathons.team_models import HackathonTeamMember
        teams = HackathonTeamMember.objects.filter(event=subject.event, member_id=subject.owner_member_id,
            state="active", team__state__in=("forming", "locked")).values("team_id")
        for selected in HackathonSubmission.objects.filter(event=subject.event, team_id__in=teams).exclude(
            state__in=("withdrawn", "disqualified")).values_list("track_ids", flat=True):
            tracks.update(selected)
        if audience["roles"] and not roles.intersection(audience["roles"]):
            return False
        if audience["track_ids"] and not tracks.intersection(audience["track_ids"]):
            return False
    if audience["travel_requested"] is not None:
        # Query only retained declarations; module state cannot change frozen
        # assignment applicability. R runtime is not imported by this evaluator.
        from django.apps import apps
        model = apps.get_model("event_reimbursements", "GrantRequest")
        requested = model.objects.filter(event=subject.event, member_id=subject.owner_member_id).exclude(
            state__in=("draft", "withdrawn", "expired")).exists()
        if requested != audience["travel_requested"]:
            return False
    return True


def trigger_at(definition, subject):
    registration, application = subject.registration, subject.application
    if subject.event.status == "cancelled" or not participation_live(subject):
        return None
    if not matches_audience(definition, subject):
        return None
    if definition.stage == "shortlisted":
        marker = EventStageMilestone.objects.filter(event=subject.event, member_id=subject.owner_member_id,
            kind="shortlisted", withdrawn_at__isnull=True).first()
        return marker.published_at if marker else None
    if definition.stage == "accepted_rsvp":
        if application:
            if definition.activation_point == "accepted":
                return application.offered_at if application.state in ("offered", "confirmed") else None
            return application.rsvp_accepted_at if application.state == "confirmed" else None
        return registration_accepted_at(registration) if registration and registration.status in ("registered", "attended") else None
    if definition.stage == "application":
        if application:
            if application.state == "draft":
                return timezone.now() if subject.creation_operation_id else None
            return application.submitted_at or (timezone.now() if subject.creation_operation_id else None)
        return registration.created_at if registration else (timezone.now() if subject.creation_operation_id else None)
    if not registration or registration.status not in ("registered", "attended"):
        return None
    return subject.event.starts_at if definition.stage == "pre_event" else subject.event.ends_at


LATE_COMPLETION_WINDOW = timedelta(days=1)


def schedule(definition, *, subject, triggered_at):
    values = {key: getattr(definition, key) for key in ("opening_mode", "due_mode", "opens_at",
        "opening_offset_seconds", "due_at", "due_after_seconds", "due_event_offset_seconds")}
    dates = {"event_start": subject.event.starts_at, "event_end": subject.event.ends_at}
    try:
        return resolve(triggered_at=triggered_at, **dates, **values)
    except StagePolicyError as exc:
        published_at = getattr(definition, "published_at", None)
        if (exc.code != "stage_opening_not_before_due" or definition.opening_mode != "trigger"
                or definition.due_mode == "after_trigger" or definition.stage in ("pre_event", "post_event")
                or not published_at or triggered_at <= published_at):
            raise
        # Validate the original window before granting time to a late arrival.
        resolve(triggered_at=published_at, **dates, **values)
        return Schedule(opens_at=triggered_at, due_at=triggered_at + LATE_COMPLETION_WINDOW,
                        adjusted_for_late_trigger=True)


def catchup_subject(definition, *, event, owner_id):
    subject = resolve_participant(event=event, owner_id=owner_id)
    if (subject.registration or subject.application) and trigger_at(definition, subject) is not None:
        return subject
    return None


def applicable(definition, subject, *, now=None, include_future=False):
    if definition.state != "published" or definition.event_id != subject.event.pk:
        return None
    triggered = trigger_at(definition, subject)
    if triggered is None:
        return None
    # Read the clock after the trigger: an inline (virtual) child triggers "now", and a
    # clock read taken first would place that opening in the future and refuse it.
    now = now or timezone.now()
    # Publishing does not retroactively activate someone who passed the trigger.
    # Explicit catch-up creates an assignment with its reviewed future deadline.
    if triggered < definition.published_at:
        return None
    value = schedule(definition, subject=subject, triggered_at=triggered)
    return (triggered, value) if include_future or value.opens_at <= now else None
