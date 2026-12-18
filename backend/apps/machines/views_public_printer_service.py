from collections.abc import Mapping
from types import SimpleNamespace
import uuid

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.apiclients.throttling import ClientTierRateThrottle
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.hardware_requests.submission_idempotency import IDEMPOTENCY_HEADER
from apps.machines import job_intake
from apps.machines.models import MachineServiceRequest
from apps.machines.public_printer_service import public_pools, public_queues, public_status, stage_upload, submit_request
from apps.machines.public_printer_service_serializers import PublicPrinterPoolSerializer, PublicPrinterQueueSerializer, PublicPrinterStatusSerializer, PublicPrinterSubmitResponseSerializer, PublicPrinterSubmitSerializer, PublicPrinterUploadSerializer
from apps.makerspaces.lookup import get_public_makerspace
from apps.makerspaces.platform import module_enabled
from apps.machines.public_intake_access import require_job_requests
from apps.machines.views_public_service import require_public_machine_requester
from apps.machines.views_public_service_status import STATUS_ERRORS
from apps.machines.permissions import IsActiveRequester


def _require_printer_module(makerspace):
    """The public printer surface belongs to `machine_service`.

    The 3D print queue was a separate `printing` module until decision 340b folded it into
    machine service, which takes requests for every machine type. An edition that hides
    `machine_service` makes every one of these routes answer 404 first.
    """
    from apps.makerspaces.editions import require_public_surface

    require_public_surface("machine_service")
    if not module_enabled(makerspace, "machine_service"):
        from apps.makerspaces.guards import module_off
        raise module_off("machine_service")


class PublicPrinterQueuesView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = "public_read"

    @extend_schema(tags=["Public machine service"], summary="List public 3D print queues",
                   auth=[], responses={200: PublicPrinterQueueSerializer(many=True)})
    def get(self, request, makerspace_slug):
        makerspace = get_public_makerspace(makerspace_slug)
        _require_printer_module(makerspace)
        require_job_requests(makerspace)  # discovery follows the intake switch (dec 221e)
        return Response(PublicPrinterQueueSerializer(public_queues(makerspace), many=True).data)


class PublicPrinterPoolsView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = "public_read"

    @extend_schema(tags=["Public machine service"], summary="List public 3D printing materials",
                   auth=[], responses={200: PublicPrinterPoolSerializer(many=True)})
    def get(self, request, makerspace_slug):
        makerspace = get_public_makerspace(makerspace_slug)
        _require_printer_module(makerspace)
        require_job_requests(makerspace)  # discovery follows the intake switch (dec 221e)
        return Response(PublicPrinterPoolSerializer(public_pools(makerspace), many=True).data)


UPLOAD_ERRORS = {
    400: OpenApiResponse(ErrorSerializer, description="Invalid upload; upload_size_required (declare size in bytes on PUT-only storage), upload_limit (file/headroom) or limit_reached (combined storage)."),
    409: OpenApiResponse(ErrorSerializer, description="storage_public_images_bytes_quota_reached."),
    503: OpenApiResponse(ErrorSerializer, description="Storage unavailable."),
}


class PublicPrinterUploadView(APIView):
    permission_classes = [IsActiveRequester]
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = "print_request_submit"

    @extend_schema(tags=["Public machine service"], summary="Prepare a 3D print file upload",
                   request=PublicPrinterUploadSerializer,
                   responses={201: PublicPrinterSubmitResponseSerializer, 403: OpenApiResponse(ErrorSerializer),
                              404: OpenApiResponse(ErrorSerializer, description="Public machine intake unavailable or module off."), **UPLOAD_ERRORS})
    def post(self, request, makerspace_slug):
        makerspace = get_public_makerspace(makerspace_slug)
        _require_printer_module(makerspace)
        require_public_machine_requester(request.user, makerspace)
        serializer = PublicPrinterUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(stage_upload(makerspace, serializer.validated_data, request.user), status=status.HTTP_201_CREATED)


class PublicPrinterRequestView(APIView):
    permission_classes = [IsActiveRequester]
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = "print_request_submit"

    @extend_schema(tags=["Public machine service"], summary="Submit a 3D print request",
                   request=PublicPrinterSubmitSerializer, parameters=[IDEMPOTENCY_HEADER],
                   responses={201: PublicPrinterSubmitResponseSerializer, 400: OpenApiResponse(description="Invalid request."),
                              403: OpenApiResponse(ErrorSerializer),
                              404: OpenApiResponse(ErrorSerializer, description="Public machine intake unavailable or module off."),
                              409: OpenApiResponse(ErrorSerializer, description="Submission conflict, including idempotency_key_reused.")})
    def post(self, request, makerspace_slug):
        makerspace = get_public_makerspace(makerspace_slug)
        _require_printer_module(makerspace)
        data = request.data
        if isinstance(data, Mapping) and str(data.get("website", "")).strip():
            decoy = SimpleNamespace(public_token=uuid.uuid4(), status=MachineServiceRequest.Status.PENDING)
            return Response(PublicPrinterSubmitResponseSerializer(decoy).data, status=status.HTTP_201_CREATED)
        require_public_machine_requester(request.user, makerspace)
        serializer = PublicPrinterSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        key = job_intake.submission_key(request, data, surface="printer")
        row = submit_request(makerspace, data, request.user, submission_key=key)
        return Response(PublicPrinterSubmitResponseSerializer(row).data, status=status.HTTP_201_CREATED)


class PublicPrinterStatusView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = "request_status"

    @extend_schema(tags=["Public machine service"], summary="Get 3D print request status",
                   auth=[], responses={200: PublicPrinterStatusSerializer, **STATUS_ERRORS},
                   description="PII-free printer job status plus the shared derived `eta` (null once terminal).")
    def get(self, request, public_token):
        row, context = public_status(public_token)
        response = Response(PublicPrinterStatusSerializer(row, context=context).data)
        response["Cache-Control"] = "no-store"
        return response
