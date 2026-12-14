import uuid
from types import SimpleNamespace

from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.apiclients.throttling import MemberPrincipalRateThrottle
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.hardware_requests.submission_idempotency import IDEMPOTENCY_HEADER
from apps.machines import job_intake, service_workflow
from apps.machines.models import Machine, MachineServiceRequest
from apps.machines.public_service_serializers import (
    PublicMachineServiceSubmitResponseSerializer,
    PublicMachineServiceSubmitSerializer,
)
from apps.makerspaces.guards import require_module_for_servable
from apps.makerspaces.lookup import get_public_makerspace
from apps.machines.public_intake_access import require_public_machine_requester


SERVICE_SUBMIT_ERRORS = {
    400: OpenApiResponse(ErrorSerializer, description="Invalid machine service request input."),
    401: OpenApiResponse(ErrorSerializer, description="Authentication is required."),
    403: OpenApiResponse(ErrorSerializer, description="Active membership, waiver acceptance, and presence are required."),
    404: OpenApiResponse(ErrorSerializer, description="Makerspace or machine not found."),
    409: OpenApiResponse(ErrorSerializer, description="Machine service request conflict, including idempotency_key_reused."),
    429: OpenApiResponse(ErrorSerializer, description="Request rate limit exceeded."),
}


class PublicMachineServiceSubmitView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [MemberPrincipalRateThrottle]
    throttle_scope = "public_request_submit"

    @extend_schema(
        tags=["Public machine service"],
        summary="Submit a machine service request as a member",
        parameters=[IDEMPOTENCY_HEADER],
        request=PublicMachineServiceSubmitSerializer,
        responses={201: PublicMachineServiceSubmitResponseSerializer, **SERVICE_SUBMIT_ERRORS},
    )
    @transaction.atomic
    def post(self, request, makerspace_slug):
        makerspace = get_public_makerspace(makerspace_slug)
        require_module_for_servable(makerspace, "machine_service")
        require_public_machine_requester(request.user, makerspace)
        if _honeypot_filled(request.data):
            decoy = SimpleNamespace(
                public_token=uuid.uuid4(), status=MachineServiceRequest.Status.PENDING,
            )
            return Response(
                PublicMachineServiceSubmitResponseSerializer(decoy).data,
                status=status.HTTP_201_CREATED,
            )
        serializer = PublicMachineServiceSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        from apps.makerspaces.models import Makerspace
        makerspace = Makerspace.objects.select_for_update(no_key=True).get(pk=makerspace.pk)
        key = job_intake.submission_key(request, data, surface="machine")
        if (prior := job_intake.replay_submission(makerspace, request.user, key)) is not None:
            return Response(PublicMachineServiceSubmitResponseSerializer(prior).data, status=status.HTTP_201_CREATED)
        machine = get_object_or_404(
            Machine.objects.filter(makerspace=makerspace, is_active=True),
            pk=data["machine_id"],
        )
        # One intake for every type (#140): the same switch, per-type setting and limit.
        from apps.machines.job_rules import require_open_job_limit
        job_intake.require_member_job_gate(makerspace, request.user, machine.machine_type)
        require_open_job_limit(makerspace, request.user, machine.machine_type)
        service_request = service_workflow.submit(
            machine,
            request.user,
            member=request.user,
            actor=request.user,
            requester_name=request.user.display_name,
            contact_email=request.user.email,
            contact_phone=request.user.phone,
            title=data["title"],
            description=data.get("description", ""),
            source_link=data.get("source_link", ""),
            capability_payload=data.get("capability_payload"),
            certification_override_reason=data.get("certification_override_reason", ""),
        )
        job_intake.record_submission(service_request, key)
        return Response(
            PublicMachineServiceSubmitResponseSerializer(service_request).data,
            status=status.HTTP_201_CREATED,
        )


def _honeypot_filled(payload):
    try:
        value = payload.get("website", "")
    except AttributeError:
        return False
    return bool(str(value).strip())
