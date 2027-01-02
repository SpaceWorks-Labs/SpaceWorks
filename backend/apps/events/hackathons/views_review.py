"""Exact event authority and assignment-only review projections."""
from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from apps.events import event_authority
from . import review_workflow
from .admission_models import HackathonApplication
from .application_scope import narrow_applications, require_applications, require_subjects
from .admission_transactions import require_review_owner
from .api_base import AdminView, ProgrammeCommandThrottle, paginated
from .api_schema import ERRORS, ReviewSerializer
from .api_schema_staff import AssignmentResultSerializer, ReviewApplicationSerializer
from .review_models import ApplicationReviewAssignment, ApplicationDecision
from .review_projection import project_application, project_assignment, project_review_result, require_current_assignment
from .admission_errors import ProgrammeError
from .application_queue import STATE_PARAMETER, queue_page_schema, requested_states, state_counts
from .serializers_commands import ReviewAssignInput, ReviewInput


class ApplicationListView(AdminView):
    @extend_schema(summary="List event applications", tags=["Event programme review"], request=None, parameters=[STATE_PARAMETER],
                   responses={200: queue_page_schema(ReviewApplicationSerializer), **ERRORS})
    def get(self, request, pk):
        event, config = self.admin_target(request, pk)
        states = requested_states(request)
        rows = HackathonApplication.objects.filter(event=event).exclude(state="draft").order_by("submitted_at", "pk")
        if not event_authority.can(request.user, event, None):
            assignments = ApplicationReviewAssignment.objects.filter(event=event, reviewer=request.user).exclude(state="recused")
            rows = rows.filter(Q(pk__in=assignments.values("application_id")) | Q(cohort_id__in=assignments.values("cohort_id")))
            allowed_ids = set()
            for assignment in assignments:
                try:
                    require_current_assignment(assignment, config=config)
                except ProgrammeError:
                    continue
                if assignment.application_id:
                    allowed_ids.add(assignment.application_id)
                else:
                    allowed_ids.update(assignment.cohort.applications.values_list("pk", flat=True))
            rows = rows.filter(pk__in=allowed_ids)
        rows = narrow_applications(rows, request.user, event.makerspace_id)
        def project(app):
            result = project_application(app, config)
            own_review = ApplicationReviewAssignment.objects.filter(event=event, reviewer=request.user).filter(
                Q(application=app) | Q(cohort_id=app.cohort_id, cohort_id__isnull=False)).exclude(state="recused").order_by("-round", "-pk").first()
            result.update(cohort_id=app.cohort_id, cohort_version=app.cohort.version if app.cohort_id else None,
                          review_id=own_review.pk if own_review else None, rsvp_due_at=app.rsvp_due_at)
            if event_authority.can(request.user, event, None):
                draft = ApplicationDecision.objects.filter(batch__event=event, batch__state="draft", active_draft=True).filter(
                    Q(application=app) | Q(cohort_id=app.cohort_id, cohort_id__isnull=False)).first()
                result["draft_batch_id"] = draft.batch_id if draft else None
            return result
        counts = state_counts(rows)
        response = paginated(request, rows.filter(state__in=states) if states else rows, project)
        response.data["state_counts"] = counts
        return response


class ReviewAssignView(AdminView):
    throttle_classes = [ProgrammeCommandThrottle]

    @extend_schema(summary="Assign application reviewers", tags=["Event programme review"], request=ReviewAssignInput,
                   responses={200: AssignmentResultSerializer, **ERRORS})
    def post(self, request, pk):
        event, _ = self.admin_target(request, pk)
        data = self.command_data(request, ReviewAssignInput)
        require_subjects(request.user, event, data["subjects"])
        return Response(review_workflow.assign(event_id=pk, actor=request.user, data=data))


class ReviewView(AdminView):
    throttle_classes = [ProgrammeCommandThrottle]

    @extend_schema(summary="Read my application review assignment", tags=["Event programme review"], request=None, responses={200: ReviewSerializer, **ERRORS})
    def get(self, request, pk, review_id):
        event, config = self.admin_target(request, pk)
        row = get_object_or_404(ApplicationReviewAssignment, event=event, pk=review_id, reviewer=request.user)
        require_applications(request.user, event, application_ids=[row.application_id], cohort_ids=[row.cohort_id])
        return Response(project_assignment(row, actor=request.user, config=config))

    @extend_schema(summary="Submit an application review", tags=["Event programme review"], request=ReviewInput, responses={200: ReviewSerializer, **ERRORS})
    def patch(self, request, pk, review_id):
        event, config = self.admin_target(request, pk)
        require_review_owner(event, review_id, request.user)
        held = get_object_or_404(ApplicationReviewAssignment, event=event, pk=review_id)
        require_applications(request.user, event, application_ids=[held.application_id], cohort_ids=[held.cohort_id])
        row = review_workflow.submit(event_id=pk, review_id=review_id, actor=request.user, data=self.command_data(request, ReviewInput))
        return Response(project_review_result(row, actor=request.user, config=config))
