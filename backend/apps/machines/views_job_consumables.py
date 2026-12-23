"""A job's profile consumables (decision 341): staff read and record; members self-report their own.

Staff go through the machine-service manage resolver (MANAGE_MACHINES plus machine scope), so a
Machine Manager reaches only jobs in their area. A member may report an actual only on their own
job, only for consumables the type lets members report, and only while the job is accepted,
running or done -- never before staff took it on.
"""

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.permissions import IsActiveStaff
from apps.apiclients.throttling import MemberPrincipalRateThrottle
from apps.makerspaces.guards import require_module, require_module_locked

from . import consumable_usage as usage
from .consumable_profile_services import with_usage
from .models import MachineServiceRequest
from .serializers_consumable_profiles import (
    ConsumableEntrySerializer, JobConsumablesSerializer, RecordConsumablesSerializer, JobConsumableUsageSerializer,
)
from .views_consumable_profiles import ERRORS

MEMBER_STATUSES = (MachineServiceRequest.Status.ACCEPTED, MachineServiceRequest.Status.IN_PROGRESS,
                   MachineServiceRequest.Status.COMPLETED)


# Decision 1229: staff may not record actual use on a job that ended without a completed run ...
NO_ACTUALS_STATUSES = (MachineServiceRequest.Status.CANCELLED, MachineServiceRequest.Status.REJECTED,
                       MachineServiceRequest.Status.FAILED)
# ... nor on one staff have not taken on yet: recording draws stock.
NOT_ACCEPTED_STATUSES = (MachineServiceRequest.Status.PENDING, MachineServiceRequest.Status.CHANGES_REQUESTED,
                         MachineServiceRequest.Status.QUOTED)


def snapshot(row):
    machine_type = usage.type_of(row)
    profile = with_usage(usage.definitions(row.makerspace, machine_type))
    actuals = usage.latest(row, usage.ACTUAL)
    recorded = {item.definition_id for item in actuals}
    return {"profile": profile, "estimates": usage.latest(row, usage.ESTIMATE), "actuals": actuals,
            "claims": usage.pending_claims(row),
            "missing_required": [item.key for item in profile if item.required and item.pk not in recorded]}


def _entries(validated):
    return [{"key": item["key"], "quantity": item["quantity"], "attributes": item.get("attributes") or {}}
            for item in validated]


class StaffJobConsumablesView(APIView):
    permission_classes = [IsActiveStaff]

    def _job(self, request, makerspace_id, pk):
        from apps.admin_api.views_machine_service_common import _manageable_request
        row = _manageable_request(request.user, pk)
        if row.makerspace_id != makerspace_id:
            raise NotFound()
        return row

    @extend_schema(tags=["Admin machine service"], summary="A job's profile consumables: estimates and actuals",
                   responses={200: JobConsumablesSerializer, **ERRORS})
    def get(self, request, makerspace_id, pk):
        return Response(JobConsumablesSerializer(snapshot(self._job(request, makerspace_id, pk))).data)

    @extend_schema(tags=["Admin machine service"], summary="Record estimates or actual use for a job",
                   description="Actuals are recorded once per consumable and draw linked stock; an identical "
                               "repeat is a no-op, a different one answers 400 consumable_already_recorded. "
                               "`claims` in the response are member reports no actual has settled yet.",
                   request=RecordConsumablesSerializer,
                   responses={200: JobConsumablesSerializer, **ERRORS,
                              409: OpenApiResponse(description="service_invalid_transition: actual use on a job that is not yet accepted, "
                                                           "or was cancelled, rejected or failed (1229, 1234).")})
    def post(self, request, makerspace_id, pk):
        row = self._job(request, makerspace_id, pk)
        payload = RecordConsumablesSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        entries = _entries(payload.validated_data["entries"])
        with transaction.atomic():
            space = require_module_locked(row.makerspace_id, "machine_service")
            locked = get_object_or_404(MachineServiceRequest.objects.select_for_update(no_key=True, of=("self",)),
                                       pk=row.pk, makerspace=space)
            if payload.validated_data["phase"] == "estimate":
                usage.record_estimates(locked, request.user, entries, source="staff")
            else:
                if locked.status in NO_ACTUALS_STATUSES + NOT_ACCEPTED_STATUSES:
                    from .service_errors import ServiceInvalidTransition
                    raise ServiceInvalidTransition(
                        gettext("Record actual use once the job is accepted.") if locked.status in NOT_ACCEPTED_STATUSES
                        else gettext("A job that did not complete cannot take actual consumables."))
                usage.record_actuals(locked, request.user, entries, source="staff")
        return Response(JobConsumablesSerializer(snapshot(locked)).data)


class MemberJobConsumablesView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [MemberPrincipalRateThrottle]
    throttle_scope = "public_request_submit"

    @extend_schema(tags=["Public machine service"], summary="Report what your own job used",
                   description="Only consumables this machine type lets members report. A report is a claim (`phase: "
                               "claim`): it draws no stock and sets no price until staff record the actual.",
                   request=ConsumableEntrySerializer(many=True, max_length=100), responses={200: JobConsumableUsageSerializer(many=True), **ERRORS})
    def post(self, request, pk):
        from .views_service_cancel import _owned, _require_owner_session
        user = _require_owner_session(request)
        row = _owned(user, Q(pk=pk))
        require_module(row.makerspace, "machine_service")
        payload = ConsumableEntrySerializer(data=request.data, many=True, max_length=100)
        payload.is_valid(raise_exception=True)
        with transaction.atomic():
            space = require_module_locked(row.makerspace_id, "machine_service")
            locked = get_object_or_404(MachineServiceRequest.objects.select_for_update(no_key=True, of=("self",)),
                                       pk=row.pk, makerspace=space, member_id=user.pk)
            if locked.status not in MEMBER_STATUSES:
                raise ValidationError({"detail": gettext("You can report use once staff have accepted the job."),
                                       "code": "job_not_running"})
            usage.record_claims(locked, user, _entries(payload.validated_data))
        return Response(JobConsumableUsageSerializer(
            usage.latest(row, usage.ACTUAL) + usage.pending_claims(row), many=True).data)
