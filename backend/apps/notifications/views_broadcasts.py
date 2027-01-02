from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema, OpenApiParameter
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import gate_local_action
from apps.audit.models import AuditLog
from apps.makerspaces.member_unit_scope import allowed_user_ids
from apps.makerspaces.models import Makerspace
from apps.makerspaces.guards import require_module
from apps.makerspaces.platform import feature_enabled
from apps.notifications.access import personal_space
from apps.notifications.broadcasts import BROADCAST_LIMIT, segment_members, send_broadcast
from apps.notifications.models_broadcasts import MemberBroadcast
from apps.notifications.models_inbox import NotificationInboxRow
from apps.notifications.serializers_inbox import InboxSerializer, InboxPageSerializer
from apps.notifications.serializers_broadcasts import (
    BroadcastHistoryPageSerializer, BroadcastHistoryRowSerializer, BroadcastInputSerializer, BroadcastOptionsSerializer,
    BroadcastRecipientPreviewSerializer, BroadcastResultSerializer, BroadcastSegmentSerializer,
)
from apps.openapi_errors import errors
from apps.tenant_migration.gate_runtime import tenant_write
from apps.constants import PRIVATE_NO_STORE, PRIVATE_NO_STORE_HEADERS


def require_broadcasts(space):
    require_module(space, 'membership')
    require_module(space, 'notifications')
    if not feature_enabled(space, 'membership.broadcasts'):
        from apps.makerspaces.guards import feature_off
        raise feature_off('membership.broadcasts', gettext('Member broadcasts are turned off.'))


def _broadcast_space(request, makerspace_id):
    space = gate_local_action(request.user, rbac.Action.MANAGE_MEMBERS, Makerspace.objects.all(), field='pk',
                              before=lambda sid: require_broadcasts(Makerspace.objects.get(pk=sid)),
                              pk=makerspace_id)  # 593: 403 after the module and feature gates
    require_broadcasts(space)
    return space


class BroadcastCreateView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="Read member announcement options", tags=['Member communication'], responses={200: BroadcastOptionsSerializer, **errors(400, 401, 403, 404)})
    def get(self, request, makerspace_id):
        from apps.makerspaces.models import MembershipPlan
        from apps.makerspaces.platform import module_enabled
        space = _broadcast_space(request, makerspace_id)
        plans = rbac.scope_notification_policy(MembershipPlan.objects.all(), makerspace_id=space.pk).order_by('name', 'pk').values('id', 'name')
        machine_types = []
        if module_enabled(space, 'machines'):
            from django.db.models import Q
            from apps.machines.models import MachineType
            machine_types = MachineType.objects.filter(Q(makerspace_id=space.pk) | Q(makerspace__isnull=True)).order_by('name', 'pk').values('id', 'name')
        return Response(BroadcastOptionsSerializer({'plans': list(plans), 'machine_types': list(machine_types)}).data)

    @extend_schema(summary="Send a member announcement", tags=['Member communication'], request=BroadcastInputSerializer,
                   description='Identical title, message and audience segment from the same sender in this space '
                               'within 10 minutes return the existing broadcast and original recipient count.',
                   responses={201: BroadcastResultSerializer, **errors(400, 401, 403, 404, 423, 503)})
    def post(self, request, makerspace_id):
        space = _broadcast_space(request, makerspace_id)
        serializer = BroadcastInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with tenant_write(space.pk):
            broadcast, count, replayed = send_broadcast(
                space, actor=request.user, include_replay=True, **serializer.validated_data,
            )
        result = BroadcastResultSerializer({'broadcast': broadcast, 'recipients': count, 'replayed': replayed})
        return Response(result.data, status=201)


class BroadcastRecipientPreviewView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=['Member communication'], parameters=[BroadcastSegmentSerializer],
                   summary='Count eligible members for an announcement',
                   description='Counts the current segment before channel preferences and delivery checks.',
                   responses={200: BroadcastRecipientPreviewSerializer, **errors(400, 401, 403, 404, 429, 503)})
    def get(self, request, makerspace_id):
        space = _broadcast_space(request, makerspace_id)
        serializer = BroadcastSegmentSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        count = segment_members(space, serializer.validated_data, actor=request.user).count()
        return Response({'recipients': count, 'limit': BROADCAST_LIMIT}, headers=PRIVATE_NO_STORE_HEADERS)


class BroadcastHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=['Member communication'], parameters=[OpenApiParameter('page', int)],
                   summary='List announcements previously queued by staff in this space',
                   description='Recipient counts, when available, are from the original send. '
                               'Staff scoped to member units see only their own announcements.',
                   responses={200: BroadcastHistoryPageSerializer, **errors(400, 401, 403, 404, 429, 503)})
    def get(self, request, makerspace_id):
        space = _broadcast_space(request, makerspace_id)
        action = rbac.Action.MANAGE_MEMBERS
        rows = rbac.scope_by_action(request.user, action, MemberBroadcast.objects.filter(makerspace=space))
        if allowed_user_ids(request.user, space.pk, action) is not None:
            rows = rows.filter(created_by=request.user)
        paginator = PageNumberPagination()
        paginator.page_size = 24
        page = paginator.paginate_queryset(rows, request, view=self)
        audits = AuditLog.objects.filter(
            makerspace=space, action='notification.broadcast_created', target_type=MemberBroadcast._meta.label_lower,
            target_id__in=[str(row.pk) for row in page],
        ).values_list('target_id', 'meta')
        counts = {target_id: meta.get('recipient_count') for target_id, meta in audits}
        for row in page:
            row.recipients = counts.get(str(row.pk))
        response = paginator.get_paginated_response(BroadcastHistoryRowSerializer(page, many=True).data)
        response['Cache-Control'] = PRIVATE_NO_STORE
        return response


class AnnouncementFeedView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="Read member announcements", tags=['Member communication'], parameters=[OpenApiParameter('page', int)],
                   responses={200: InboxPageSerializer, **errors(400, 401, 403, 404)})
    def get(self, request, makerspace_id):
        space = personal_space(request.user, makerspace_id)
        require_broadcasts(space)
        rows = rbac.scope_personal_notifications(request.user, NotificationInboxRow.objects.all()).filter(
            makerspace=space, feature='members', event='broadcast',
        )
        paginator = PageNumberPagination()
        paginator.page_size = 24
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response(InboxSerializer(page, many=True, context={"request": request}).data)
