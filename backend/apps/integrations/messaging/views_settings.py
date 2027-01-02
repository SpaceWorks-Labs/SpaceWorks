"""Space-Manager messaging settings, scoped through RBAC."""
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import gate_local_action
from apps.accounts.reauthentication import require_recent_reauth
from apps.integrations import outbound_names
from apps.makerspaces.member_unit_scope import is_narrowed, require_space_wide
from apps.makerspaces.models import Makerspace
from apps.makerspaces.platform import module_enabled
from apps.openapi_errors import errors
from .serializers import MessagingSettingsSerializer
from .settings_service import save_settings, settings_payload


def staff_space(actor, makerspace_id, before=None):
    return gate_local_action(actor, rbac.Action.MANAGE_MAKERSPACE, Makerspace.objects.all(), field="pk",
                             before=before, pk=makerspace_id)  # 593: local staff without the action get 403


def _channels_on(space_id):
    # This shared configuration surface belongs to either addressed channel.
    space = Makerspace.objects.get(pk=space_id)
    if not any(module_enabled(space, channel) for channel in ("sms", "whatsapp")):
        from apps.makerspaces.guards import module_off
        raise module_off("sms", "SMS and WhatsApp are turned off for this makerspace.")
    return space


def settings_space(actor, makerspace_id):
    space = staff_space(actor, makerspace_id, before=_channels_on)
    _channels_on(space.pk)
    return space


class MessagingSettingsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Messaging"], summary="Read messaging settings", responses={200: MessagingSettingsSerializer, **errors(400, 401, 403, 404)})
    def get(self, request, makerspace_id):
        space = settings_space(request.user, makerspace_id)
        data = settings_payload(space)
        if is_narrowed(request.user, space.pk, rbac.Action.MANAGE_MAKERSPACE):
            data["whatsapp_webhook_verify_token"] = ""  # staff limited to one unit read settings without secrets (2252)
        return Response(MessagingSettingsSerializer(data).data)

    @extend_schema(tags=["Messaging"], summary="Update messaging settings", request=MessagingSettingsSerializer,
                   responses={200: MessagingSettingsSerializer, **errors(400, 401, 403, 404, 409, 410, 423, 503)})
    def patch(self, request, makerspace_id):
        space = settings_space(request.user, makerspace_id)
        require_space_wide(request.user, space.pk, rbac.Action.MANAGE_MAKERSPACE)  # decision 2240
        require_recent_reauth(request)
        outbound_names.require_window(request.user, space.pk)
        serializer = MessagingSettingsSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        save_settings(request.user, space, serializer.validated_data)
        return Response(MessagingSettingsSerializer(settings_payload(space)).data)
