"""Staff lifecycle actions for machine-service requests."""

from django.db import transaction
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.serializers_machine_service import (
    EmptyServiceActionSerializer,
    MachineServiceRequestSerializer,
    ServiceAcceptSerializer,
    ServiceCancelSerializer,
    ServiceCollectSerializer,
    ServiceCompleteSerializer,
    ServiceFailSerializer,
    ServiceRejectSerializer,
    ServiceReprintSerializer,
    ServiceStartSerializer,
)
from apps.admin_api.views_machine_service_common import (
    SERVICE_ERRORS,
    _manageable_request,
    _readable_or_collectable_request,
    _response,
)
from apps.machines import role_scope, service_workflow, service_workflow_failure
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.hardware_requests.submission_idempotency import IDEMPOTENCY_HEADER, SubmissionKey
from apps.machines.models import MachineServiceRequest
from apps.machines.service_workflow_helpers import _assert_request_write_allowed


class _MachineServiceActionView(APIView):
    permission_classes = [IsActiveStaff]
    input_serializer = EmptyServiceActionSerializer
    operation = None
    collect_partition = False

    @transaction.atomic
    def post(self, request, pk, *args, **kwargs):
        resolver = (
            _readable_or_collectable_request
            if self.collect_partition
            else _manageable_request
        )
        row = resolver(request.user, pk)
        serializer = self.input_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if self.operation in {"accept", "reject", "start", "complete", "fail"}:
            # Serialize dispatch with the final authority check. Reprint takes its
            # own makerspace-first locks. Cancel and collect already recheck in the workflow.
            _assert_request_write_allowed(row)
            # The workflow takes the same row FOR UPDATE, so take that strength at once.
            MachineServiceRequest.objects.select_for_update().only("pk").get(
                pk=row.pk, makerspace_id=row.makerspace_id,
            )
            row = _manageable_request(request.user, pk)
        if self.operation == "accept":
            row = service_workflow.accept(row, request.user, **data)
        elif self.operation == "reject":
            row = service_workflow.reject(row, request.user, **data)
        elif self.operation == "start":
            machine_scope = role_scope.manage_scope_for(
                request.user, row.makerspace_id
            )
            row = service_workflow.start(row, request.user, machine_scope, **data)
        elif self.operation == "complete":
            row = service_workflow.complete(row, request.user, **data)
        elif self.operation == "fail":
            row = service_workflow.fail(row, request.user, **data)
        elif self.operation == "collect":
            row = service_workflow.collect(row, request.user, **data)
        elif self.operation == "reprint":
            key = SubmissionKey.parse(request.headers.get("Idempotency-Key"), actor=request.user,
                                      operation="machine_job_reprint", payload={"job_id": row.pk, **data})
            row = service_workflow.create_reprint(row, request.user, key=key, fault=data.get("fault", ""))
            row = _manageable_request(request.user, row.pk)
        elif self.operation == "close_failed":
            row = service_workflow_failure.close_failed(row, request.user)
        elif self.operation == "cancel":
            row = service_workflow.cancel(row, request.user, reason=data.get("reason", ""),
                                         consumed_quantity=data.get("consumed_quantity"))
        else:
            raise AssertionError("Unknown service action")
        return _response(row)


class MachineServiceAcceptView(_MachineServiceActionView):
    input_serializer, operation = ServiceAcceptSerializer, "accept"

    @extend_schema(tags=["Admin machine service"], summary="Accept a machine service request", request=ServiceAcceptSerializer, responses={200: MachineServiceRequestSerializer, **SERVICE_ERRORS})
    def post(self, request, pk, *args, **kwargs):
        return super().post(request, pk, *args, **kwargs)


class MachineServiceRejectView(_MachineServiceActionView):
    input_serializer, operation = ServiceRejectSerializer, "reject"

    @extend_schema(tags=["Admin machine service"], summary="Reject a machine service request", request=ServiceRejectSerializer, responses={200: MachineServiceRequestSerializer, **SERVICE_ERRORS})
    def post(self, request, pk, *args, **kwargs):
        return super().post(request, pk, *args, **kwargs)


class MachineServiceStartView(_MachineServiceActionView):
    input_serializer, operation = ServiceStartSerializer, "start"

    @extend_schema(
        tags=["Admin machine service"], summary="Start machine service work", request=ServiceStartSerializer,
        responses={200: MachineServiceRequestSerializer, **SERVICE_ERRORS, 400: OpenApiResponse(
            ErrorSerializer, description=(
                "Invalid start input. machine_type_mismatch identifies machine_id. "
                "invalid_consumable_pool identifies consumable_pool for an unknown, foreign or incompatible pool."
            ),
        )},
    )
    def post(self, request, pk, *args, **kwargs):
        return super().post(request, pk, *args, **kwargs)


class MachineServiceCompleteView(_MachineServiceActionView):
    input_serializer, operation = ServiceCompleteSerializer, "complete"

    @extend_schema(tags=["Admin machine service"], summary="Complete machine service work", request=ServiceCompleteSerializer,
                   responses={200: MachineServiceRequestSerializer, **SERVICE_ERRORS, 400: OpenApiResponse(
                       ErrorSerializer, description="Invalid input or consumable_product_unavailable for a dead inventory link.",
                   )})
    def post(self, request, pk, *args, **kwargs):
        return super().post(request, pk, *args, **kwargs)


class MachineServiceFailView(_MachineServiceActionView):
    input_serializer, operation = ServiceFailSerializer, "fail"

    @extend_schema(tags=["Admin machine service"], summary="Mark machine service work failed", request=ServiceFailSerializer,
                   responses={200: MachineServiceRequestSerializer, **SERVICE_ERRORS, 400: OpenApiResponse(
                       ErrorSerializer, description="Invalid input or consumable_product_unavailable for a dead inventory link.",
                   )})
    def post(self, request, pk, *args, **kwargs):
        return super().post(request, pk, *args, **kwargs)


class MachineServiceCollectView(_MachineServiceActionView):
    input_serializer, operation = ServiceCollectSerializer, "collect"
    collect_partition = True

    @extend_schema(tags=["Admin machine service"], summary="Mark a machine service request collected",
                   description="Whoever collects shows the job's pickup code (typed or scanned); without it, "
                               "staff hand over to the member in person. The collector's name is recorded.",
                   request=ServiceCollectSerializer, responses={200: MachineServiceRequestSerializer, **SERVICE_ERRORS})
    def post(self, request, pk, *args, **kwargs):
        return super().post(request, pk, *args, **kwargs)


class MachineServiceReprintView(_MachineServiceActionView):
    input_serializer, operation = ServiceReprintSerializer, "reprint"

    @extend_schema(tags=["Admin machine service"], summary="Create a printer reprint", request=ServiceReprintSerializer,
                   parameters=[IDEMPOTENCY_HEADER], responses={200: MachineServiceRequestSerializer, **SERVICE_ERRORS})
    def post(self, request, pk, *args, **kwargs):
        return super().post(request, pk, *args, **kwargs)


class MachineServiceCancelView(_MachineServiceActionView):
    input_serializer, operation = ServiceCancelSerializer, "cancel"

    @extend_schema(
        tags=["Admin machine service"], summary="Cancel a waiting or running machine service request",
        description=("Manage-scoped staff only (never collect-only reach). Releases any consumable hold with "
                     "zero consumption and no charge, unless a running job confirms `consumed_quantity` "
                     "(0 to the held amount), which stays taken from stock and is costed but never "
                     "charged. A running job's machine is freed. Idempotent."),
        request=ServiceCancelSerializer, responses={200: MachineServiceRequestSerializer, **SERVICE_ERRORS},
    )
    def post(self, request, pk, *args, **kwargs):
        return super().post(request, pk, *args, **kwargs)


class MachineServiceCloseFailedView(_MachineServiceActionView):
    operation = "close_failed"

    @extend_schema(
        tags=["Admin machine service"], summary="Close a failed job that waits on a staff decision",
        description=("persona-fx-machines r2 F2. Manage-scoped staff only (404 outside machine scope). Only a "
                     "FAILED job whose `failure_outcome` is `staff_decide` closes; it becomes `closed` and leaves "
                     "the Queue board's `needs_decision` column. Audited as `machine_service.failed_closed`. "
                     "Idempotent: closing a closed job answers 200 and writes nothing. Any other job is 409 "
                     "`service_invalid_transition`."),
        request=EmptyServiceActionSerializer,
        responses={200: MachineServiceRequestSerializer, **SERVICE_ERRORS, 409: OpenApiResponse(
            ErrorSerializer, description="service_invalid_transition: the job is not a failed job awaiting a decision.",
        )},
    )
    def post(self, request, pk, *args, **kwargs):
        return super().post(request, pk, *args, **kwargs)
