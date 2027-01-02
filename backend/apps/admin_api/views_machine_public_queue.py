from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_any_action
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.machines.service_public_queue import enable_public_queue, public_queue_setting, require_printer_queue_authority
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.models import Makerspace


class PublicPrinterQueueSetupSerializer(serializers.Serializer):
    enabled = serializers.BooleanField(default=True)


class PublicPrinterQueueSettingSerializer(serializers.Serializer):
    id = serializers.IntegerField(allow_null=True)
    enabled = serializers.BooleanField()


def _space(actor, makerspace_id):
    return gate_local_any_action(
        actor, (rbac.Action.MANAGE_MACHINES, rbac.Action.MANAGE_PRINTING),
        Makerspace.objects.all(), field="id", pk=makerspace_id,
        before=lambda space_id: require_module(space_id, "machine_service"),
    )


def _response(queue):
    return Response(PublicPrinterQueueSettingSerializer({
        "id": queue.pk if queue is not None else None,
        "enabled": queue.is_active if queue is not None else False,
    }).data)


class PublicPrinterQueueView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin machine service"], summary="Read the Public Requests printer queue setting",
                   responses={200: PublicPrinterQueueSettingSerializer, 401: ErrorSerializer,
                              403: ErrorSerializer, 404: ErrorSerializer})
    def get(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        return _response(public_queue_setting(space, request.user))

    @extend_schema(tags=["Admin machine service"], summary="Enable or disable the Public Requests printer queue",
                   request=PublicPrinterQueueSetupSerializer,
                   responses={200: PublicPrinterQueueSettingSerializer, 400: ErrorSerializer, 401: ErrorSerializer,
                              403: ErrorSerializer, 404: ErrorSerializer, 409: OpenApiResponse(
                                  ErrorSerializer, description="public_printer_queue_name_conflict when the name belongs to a different machine type.",
                              )})
    def post(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        require_printer_queue_authority(space, request.user)
        require_space_wide(request.user, space.pk, rbac.Action.MANAGE_MACHINES)  # one queue for every unit
        payload = PublicPrinterQueueSetupSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        return _response(enable_public_queue(space, request.user, **payload.validated_data))
