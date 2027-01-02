from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.reauthentication_permissions import require_secret_step_up
from apps.admin_api.permissions import gate_local_action
from apps.integrations.models_timing import NotificationTimingPolicy
from apps.integrations.serializers_timing import TimingPolicySerializer
from apps.makerspaces.models import Makerspace
from apps.makerspaces.guards import require_module
from apps.openapi_errors import errors


def policy_space(actor, makerspace_id):
    space = gate_local_action(actor, rbac.Action.MANAGE_MAKERSPACE, Makerspace.objects.all(), field='pk',
                              before=lambda sid: require_module(sid, 'notifications'), pk=makerspace_id)  # 593: local staff without the action get 403
    require_module(space, 'notifications')
    return space


def payload(policy, space):
    from apps.makerspaces.platform import module_enabled
    from .notification_money_timing import DEFAULTS, QUEUES
    offered = [key for key in sorted(set(DEFAULTS) | QUEUES) if key.startswith("event_payout.")
        or module_enabled(space, "events") and module_enabled(space, "event_reimbursements")]
    return {'quiet_start': policy.quiet_start, 'quiet_end': policy.quiet_end,
            'channels': policy.channels, 'digest_at': policy.digest_at,
            'daily_digest_default': policy.daily_digest_default, 'event_options': policy.event_options,
            'available_event_options': offered, 'bounce_configured': bool(policy.bounce_secret)}


class TimingPolicyView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="Read notification timing settings", tags=['Notifications'], responses={200: TimingPolicySerializer, **errors(400, 401, 403, 404)})
    def get(self, request, makerspace_id):
        space = policy_space(request.user, makerspace_id)
        policy = rbac.scope_notification_policy(NotificationTimingPolicy.objects.all(), makerspace_id=space.pk).first()
        return Response(TimingPolicySerializer(payload(policy or NotificationTimingPolicy(), space)).data)

    @extend_schema(summary="Change notification timing settings", tags=['Notifications'], request=TimingPolicySerializer,
                   responses={200: TimingPolicySerializer, **errors(400, 401, 403, 404, 423, 503,
                       e403="Manager access is required; changing bounce_secret also needs recent reauthentication.")})
    def patch(self, request, makerspace_id):
        space = policy_space(request.user, makerspace_id)
        serializer = TimingPolicySerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        require_secret_step_up(request, serializer.validated_data)
        from apps.integrations.timing_settings import update_policy
        policy = update_policy(request.user, space, serializer.validated_data)
        return Response(TimingPolicySerializer(payload(policy, space)).data)
