from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import gate_local_action
from apps.hardware_requests import workflow
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.hardware_requests.permissions import CanReviewRequest
from apps.hardware_requests.serializers import (
    AcceptRequestSerializer,
    AdminRequestSerializer,
    RejectRequestSerializer,
)
from apps.hardware_requests.view_helpers import (
    ACTION_ERROR_RESPONSES,
    request_queryset,
)
from apps.makerspaces.guards import require_module
from apps.makerspaces.models import Makerspace


class AcceptRequestView(APIView):
    permission_classes = [CanReviewRequest]

    @extend_schema(
        tags=["Admin requests"],
        summary="Accept borrow request",
        request=AcceptRequestSerializer,
        responses={
            200: AdminRequestSerializer, **ACTION_ERROR_RESPONSES,
            400: OpenApiResponse(ErrorSerializer, description="Invalid quantities or product_archived."),
            403: OpenApiResponse(ErrorSerializer, description="Permission denied or requester_blocked."),
        },
    )
    def post(self, request, pk, *args, **kwargs):
        hardware_request = _scoped_request(request.user, pk, rbac.Action.ACCEPT_REQUEST)
        serializer = AcceptRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Distinguish "field omitted" (accept all, as in Django admin)
        # from an explicitly-provided map. A provided map is authoritative: items not
        # listed default to 0 in accept_request, so an explicit [] declines everything
        # and hits the all-zero 400 rather than silently accepting the whole request.
        if "accepted_quantities" in serializer.validated_data:
            accepted = {
                entry["item_id"]: entry["quantity"]
                for entry in serializer.validated_data["accepted_quantities"]
            }
        else:
            accepted = None
        updated = workflow.accept_request(
            request.user,
            hardware_request,
            accepted=accepted,
        )
        return Response(AdminRequestSerializer(updated, context={"request": request}).data)


class RejectRequestView(APIView):
    permission_classes = [CanReviewRequest]

    @extend_schema(
        tags=["Admin requests"],
        summary="Reject borrow request",
        request=RejectRequestSerializer,
        responses={200: AdminRequestSerializer, **ACTION_ERROR_RESPONSES},
    )
    def post(self, request, pk, *args, **kwargs):
        hardware_request = _scoped_request(request.user, pk, rbac.Action.REJECT_REQUEST)
        serializer = RejectRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = workflow.reject_request(
            request.user,
            hardware_request,
            serializer.validated_data["reason"],
        )
        return Response(AdminRequestSerializer(updated, context={"request": request}).data)


def _scoped_request(user, pk, action):
    # 593: staff standing in the request's space without this action (an accept-only or reject-only custom role on
    # the other surface) is 403 after the module gate (448); no standing stays 404.
    hardware_request = gate_local_action(
        user, action, request_queryset(), pk=pk,
        before=lambda space_id: require_module(Makerspace.objects.get(pk=space_id), "request_workflow"))
    require_module(hardware_request.makerspace, "request_workflow")
    return hardware_request
