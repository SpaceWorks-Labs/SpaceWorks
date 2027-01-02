"""Staff decision batches: private preview/stage and explicit release."""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework.response import Response
from apps.events.programme.commands import preview_command
from . import admission_decisions, admission_rsvp
from .admission_errors import check_version
from .admission_models import HackathonApplication, HackathonApplicationCohort
from .admission_transactions import require_programme
from .application_scope import require_applications, require_subjects
from .api_base import AdminView, ProgrammeCommandThrottle
from .api_schema import AggregateSerializer, BatchSerializer, ERRORS
from .api_schema_details import PreviewSerializer
from .capacity_admission import occupancy, preview
from .review_projection import alias
from .review_models import ApplicationDecisionBatch
from .serializers_commands import BatchInput, ExtendRsvpInput, StageInput, StaffRsvpInput


def decision_aliases(decisions):
    """Who each decision reaches, by the same HMAC alias as the application queue: never a name, so blind review holds."""
    members = {}
    cohorts = [d.cohort_id for d in decisions if d.cohort_id]
    if cohorts:
        for cohort_id, pk in HackathonApplication.objects.filter(cohort_id__in=cohorts).order_by("pk").values_list("cohort_id", "pk"):
            members.setdefault(cohort_id, []).append(pk)
    return {d.pk: members.get(d.cohort_id, []) if d.cohort_id else [d.application_id] for d in decisions}


def project_batch(row):
    decisions = list(row.decisions.order_by("pk"))
    people = decision_aliases(decisions)
    return {"id": row.pk, "event_id": row.event_id, "version": row.version, "state": row.state,
            "allowed_actions": ["release", "cancel"] if row.state == "draft" else [],
            "decisions": [{"id": d.pk, "application_id": d.application_id, "cohort_id": d.cohort_id,
                           "outcome": d.outcome, "reason_code": d.reason_code, "stage_id": d.stage_id,
                           "aliases": [alias(row.event_id, pk) for pk in people[d.pk]],
                           "expected_version": d.expected_subject_version, "sent_revision": d.sent_revision}
                          for d in decisions]}


def require_batch(actor, event, batch_id):
    batch = get_object_or_404(ApplicationDecisionBatch, pk=batch_id, event=event)
    require_subjects(actor, event, list(batch.decisions.values("application_id", "cohort_id")))
    return batch


def staff_application(row):
    return {"id": row.pk, "event_id": row.event_id, "version": row.version, "state": row.state,
            "allowed_actions": [], "rsvp_due_at": row.rsvp_due_at}


class DecisionPreviewView(AdminView):
    @extend_schema(summary="Preview application decisions", tags=["Event programme review"], request=StageInput,
                   responses={200: PreviewSerializer, **ERRORS},
                   description="Reusing the operation ID for different input returns 409 idempotency_conflict.")
    def post(self, request, pk):
        event, _ = self.admin_target(request, pk)
        data = self.command_data(request, StageInput)
        require_subjects(request.user, event, data["decisions"])

        def calculate(event, _actor):
            config = require_programme(event)
            groups = []
            for item in data["decisions"]:
                model = HackathonApplicationCohort if "cohort_id" in item else HackathonApplication
                subject = get_object_or_404(model, event=event, pk=item.get("cohort_id", item.get("application_id")))
                check_version(subject, item["expected_version"])
                if item["outcome"] == "offer":
                    count = subject.applications.count() if isinstance(subject, HackathonApplicationCohort) else 1
                    groups.append((subject.pk, count))
            return {"counts": occupancy(event, config), "selection": preview(event, config, groups)}

        return Response(preview_command(event=event, actor=request.user, command="application_decisions.preview",
            payload=data, permission=self.permission, authorize=require_programme, calculate=calculate))


class DecisionStageView(AdminView):
    throttle_classes = [ProgrammeCommandThrottle]

    @extend_schema(summary="Stage application decisions", tags=["Event programme review"], request=StageInput, responses={201: BatchSerializer, **ERRORS})
    def post(self, request, pk):
        event, _ = self.admin_target(request, pk)
        data = self.command_data(request, StageInput)
        require_subjects(request.user, event, data["decisions"])
        row = admission_decisions.stage(event_id=pk, actor=request.user, data=data)
        return Response(project_batch(row), status=201)


class DecisionReleaseView(AdminView):
    throttle_classes = [ProgrammeCommandThrottle]
    cancel = False

    @extend_schema(summary="Release application decisions", tags=["Event programme review"], request=BatchInput, responses={200: BatchSerializer, **ERRORS})
    def post(self, request, pk):
        event, _ = self.admin_target(request, pk)
        data = self.command_data(request, BatchInput)
        require_batch(request.user, event, data["batch_id"])
        row = admission_decisions.finish_batch(event_id=pk, actor=request.user, data=data, cancel=self.cancel)
        return Response(project_batch(row))


@extend_schema_view(post=extend_schema(summary="Cancel an application decision batch"))
class DecisionCancelView(DecisionReleaseView):
    cancel = True


class DecisionDetailView(AdminView):
    @extend_schema(summary="Read an application decision batch", tags=["Event programme review"], request=None, responses={200: BatchSerializer, **ERRORS})
    def get(self, request, pk, batch_id):
        event, _ = self.admin_target(request, pk)
        return Response(project_batch(require_batch(request.user, event, batch_id)))


class ExtendRsvpView(AdminView):
    throttle_classes = [ProgrammeCommandThrottle]

    @extend_schema(summary="Extend an offer response deadline", tags=["Event programme review"], request=ExtendRsvpInput, responses={200: AggregateSerializer, **ERRORS})
    def post(self, request, pk, application_id):
        event, _ = self.admin_target(request, pk)
        require_applications(request.user, event, application_ids=[application_id])
        return Response(staff_application(admission_rsvp.extend_rsvp(event_id=pk, application_id=application_id,
            actor=request.user, data=self.command_data(request, ExtendRsvpInput))))


class StaffRsvpView(AdminView):
    throttle_classes = [ProgrammeCommandThrottle]

    @extend_schema(summary="Respond to an offer for an applicant", tags=["Event programme review"], request=StaffRsvpInput, responses={200: AggregateSerializer, **ERRORS},
                   description="Accepting can return 409 stage_incomplete or stage_policy_invalid.")
    def post(self, request, pk, application_id):
        event, _ = self.admin_target(request, pk)
        require_applications(request.user, event, application_ids=[application_id])
        return Response(staff_application(admission_rsvp.rsvp(event_id=pk, application_id=application_id,
            actor=request.user, data=self.command_data(request, StaffRsvpInput))))
