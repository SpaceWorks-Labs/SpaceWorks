"""The panel reviewer's workspace: only their own assignments in stages whose panel they sit on.

Panel membership is the whole authority here and it widens nothing: a reviewer-only
person reads no event, roster, decision or configuration, only the application answers
the form discloses to reviewers (identity stripped when the stage is blind).
"""
from django.utils.translation import gettext
import json
from contextlib import contextmanager

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.accounts.staff_identity import is_person
from apps.audit import services as audit
from apps.events import unit_scope
from apps.makerspaces.platform import feature_enabled, module_enabled
from apps.makerspaces.servability import is_servable

from .admission_errors import fail
from .admission_models import HackathonConfig
from .admission_stage_models import AdmissionStage, AdmissionStageAssignment, AdmissionStageReview, AdmissionStageReviewer
from .application_scope import require_applications
from .admission_stages import STAGES, has_reviewer_standing, require_feature
from .review_projection import alias, reviewer_answers


def _active(actor):
    from apps.events.event_authority import _active
    return _active(actor) and is_person(actor)


def on_panel(actor, stage):
    return (has_reviewer_standing(actor, stage.event)
            and AdmissionStageReviewer.objects.filter(stage=stage, reviewer=actor, removed_at__isnull=True).exists())


def authorize_panel(actor, stage):
    """Refuse a non-panel caller BEFORE the body is read: 403 with staff standing in the space, 404 without.

    Decisions 593(1), 733, 1204. Inactive callers, unavailable spaces and disabled review surfaces fall
    through to the service's existing 404 (673).
    """
    event = stage.event
    if (_active(actor) and is_servable(event.makerspace) and module_enabled(event.makerspace, "events")
            and feature_enabled(event.makerspace, STAGES) and not on_panel(actor, stage)):
        from apps.admin_api.permissions import deny_local
        deny_local(actor, event.makerspace_id)


def require_panel(actor, stage, *, open_only=True):
    event = stage.event
    if (not _active(actor) or not is_servable(event.makerspace) or not module_enabled(event.makerspace, "events")
            or not on_panel(actor, stage)):
        fail("not_found", gettext("Not found."), status=404)
    require_feature(event)
    if open_only and stage.state != AdmissionStage.State.OPEN:
        fail("stage_not_open", gettext("This review stage is not open."))
    now = timezone.now()
    if open_only and ((stage.opens_at and now < stage.opens_at) or (stage.closes_at and now >= stage.closes_at)):
        fail("stage_not_open", gettext("This review stage is outside its review window."))
    return stage


def _mine(actor, stage):
    """The reviewer's assignments; an assignment never widens a unit limit (decisions 2219, 2303)."""
    return unit_scope.narrow(AdmissionStageAssignment.objects.filter(stage=stage, reviewer=actor), actor,
                             stage.event.makerspace_id, "application__member_id")


def my_stages(actor):
    if not _active(actor):
        return []
    rows = (AdmissionStage.objects.filter(panel__reviewer=actor, panel__removed_at__isnull=True,
                                          state=AdmissionStage.State.OPEN, event__status="published")
            .select_related("event__makerspace").order_by("event__starts_at", "position").distinct())
    result = []
    for stage in rows:
        try:
            require_panel(actor, stage)
        except APIException as exc:
            if exc.status_code not in (404, 409):
                raise
            continue
        mine = _mine(actor, stage)
        result.append({**project_stage(stage), "event_title": stage.event.title,
                       "assigned": mine.filter(state="assigned").count(),
                       "submitted": mine.filter(state="submitted").count()})
    return result


def project_stage(stage):
    return {"id": stage.pk, "event_id": stage.event_id, "position": stage.position, "name": stage.name,
            "state": stage.state, "blind": stage.blind, "criteria": stage.criteria, "guidance": stage.guidance,
            "reviews_per_application": stage.reviews_per_application, "opens_at": stage.opens_at,
            "closes_at": stage.closes_at}


def project_assignment(assignment):
    stage, application = assignment.stage, assignment.application
    config = HackathonConfig.objects.get(event_id=stage.event_id)
    answers = reviewer_answers(json.loads(application.answers_snapshot), config.application_form, blind=stage.blind)
    review = getattr(assignment, "review", None) if assignment.state == "submitted" else None
    return {"id": assignment.pk, "stage_id": stage.pk, "state": assignment.state,
            "application": {"id": application.pk, "alias": alias(application.event_id, application.pk),
                            "answers": answers if assignment.state != "recused" else []},
            "scores": review.scores if review else None,
            "allowed_actions": ["submit", "recuse"] if assignment.state == "assigned" else []}


@contextmanager
def panel_read(actor, stage):
    """Hold a live private-read admission for the stage's event while the applicant answers are projected.

    The answers are private reads and the panel check alone publishes no admission, so a legitimate reviewer hit
    500 events_admission_required (the 1044 shape). The standing re-checks panel membership on the fresh actor and
    stage, so it fails closed; a covered or non-strict scope just yields.
    """
    from apps.encryption.events_admission import effective_grant, grant_scope, strict_active
    from apps.events.runtime_admission import _admitting
    from apps.events.services_capabilities import admit_capabilities
    from apps.events.services_preflight import fresh_actor
    event = stage.event
    grant = effective_grant() if strict_active() else None
    covered = grant is not None and grant.scope.active and grant.lease.active and event.pk in grant.events
    if not strict_active() or covered or _admitting.get():
        yield
        return

    def standing(_fresh_event):
        require_panel(fresh_actor(actor), get_object_or_404(
            AdmissionStage.objects.select_related("event__makerspace"), pk=stage.pk, event_id=stage.event_id,
        ))
    with grant_scope():
        admit_capabilities(event, "services_capabilities.authority_read", actor=actor, revalidate=standing)
        yield


def project_for(actor, assignment):
    if assignment.reviewer_id != actor.pk:
        fail("not_found", gettext("Not found."), status=404)
    require_panel(actor, assignment.stage)
    with panel_read(actor, assignment.stage):
        return project_assignment(assignment)


def assignments_for(actor, stage):
    require_panel(actor, stage)
    rows = _mine(actor, stage).select_related(
        "stage", "application").order_by("assigned_at", "pk")
    with panel_read(actor, stage):
        return [project_assignment(row) for row in rows]


def submit(*, actor, stage_id, assignment_id, data):
    from apps.events.services_write_boundary import write_boundary
    initial = get_object_or_404(AdmissionStage.objects.select_related("event__makerspace"), pk=stage_id)
    get_object_or_404(AdmissionStageAssignment, pk=assignment_id, stage=initial, reviewer=actor)
    require_panel(actor, initial)
    with write_boundary(initial.event, lock_only_tenants=(),
        pii_tenants=(initial.event.makerspace_id,), write_tenants=(initial.event.makerspace_id,),
        actor=actor, command="hackathons.admission_stage_review.submit",
        revalidate=lambda fresh: require_panel(actor, AdmissionStage.objects.select_related("event__makerspace").get(pk=stage_id))):
        stage = AdmissionStage.objects.select_for_update(of=("self",)).select_related("event__makerspace").get(pk=stage_id)
        require_panel(actor, stage)
        row = get_object_or_404(AdmissionStageAssignment.objects.select_for_update(), pk=assignment_id,
                                stage=stage, reviewer=actor)
        require_applications(actor, stage.event, application_ids=[row.application_id])
        if row.state != AdmissionStageAssignment.State.ASSIGNED:
            fail("invalid_transition", gettext("This review is already finished."))
        from .review_workflow import conflicted
        if "recusal_code" in data:
            row.state = AdmissionStageAssignment.State.RECUSED
        else:
            if conflicted(stage.event_id, actor.pk, row.application):
                fail("review_conflict", gettext("Recuse from this application."), status=403)
            keys = {criterion["key"] for criterion in stage.criteria}
            scores = data.get("scores") or {}
            if set(scores) != keys or any(type(v) is not int or not 1 <= v <= 5 for v in scores.values()):
                fail("invalid_scores", gettext("Score every criterion from 1 to 5."), status=400)
            AdmissionStageReview.objects.create(assignment=row, scores=scores, notes=data.get("notes", ""))
            row.state, row.submitted_at = AdmissionStageAssignment.State.SUBMITTED, timezone.now()
            if stage.frozen_at is None:
                stage.frozen_at = row.submitted_at
                stage.save(update_fields=["frozen_at"])
        row.save()
        if row.state == AdmissionStageAssignment.State.RECUSED:
            audit.record(actor, "event.admission_stage.review_recused", makerspace=stage.event.makerspace,
                         target=row, meta={"event_id": stage.event_id, "stage_id": stage.pk, "assignment_id": row.pk,
                                           "recusal_code": data["recusal_code"]})
        else:
            audit.record(actor, "event.admission_stage.review_submitted", makerspace=stage.event.makerspace,
                         target=row, meta={"event_id": stage.event_id, "stage_id": stage.pk, "assignment_id": row.pk})
        return row


def coverage(stage, application):
    """Distinct live panel reviewers who submitted for this application in this stage."""
    rows = AdmissionStageAssignment.objects.filter(stage=stage, application=application, state="submitted",
                                                   review__isnull=False)
    return coverage_counts(stage, [application], rows)[application.pk]


def coverage_counts(stage, applications, submitted):
    """`coverage` for many applications: the panel and the conflicts are read once."""
    from .review_conflicts import conflicted_pairs
    links = AdmissionStageReviewer.objects.filter(stage=stage, removed_at__isnull=True).select_related("reviewer")
    panel = {link.reviewer_id for link in links if has_reviewer_standing(link.reviewer, stage.event)}
    rows = [row for row in submitted if row.reviewer_id in panel]
    blocked = conflicted_pairs(stage.event_id, {row.reviewer_id for row in rows}, applications)
    return {a.pk: len({row.reviewer_id for row in rows if row.application_id == a.pk
                       and (row.reviewer_id, a.pk) not in blocked}) for a in applications}
