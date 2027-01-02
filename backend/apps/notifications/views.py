from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.integrations.reminder_routing import lock_notification_makerspaces
from apps.accounts import rbac
from apps.audit import services as audit
from apps.admin_api.permissions import IsActiveStaff
from apps.notifications.access import legacy_staff_feed_space, require_shared_read_mark
from apps.notifications.legacy_feed_scope import scope_feed
from apps.notifications.models import Notification
from apps.notifications.serializers import NotificationSerializer
from apps.openapi_errors import errors
from apps.tenant_migration.gate_runtime import tenant_write


class NotificationPagination(PageNumberPagination):
    page_size = 24


class NotificationUnreadCountSerializer(serializers.Serializer):
    count = serializers.IntegerField()


class NotificationMarkAllReadSerializer(serializers.Serializer):
    updated = serializers.IntegerField()


NOTIFICATION_ERROR_RESPONSES = {
    403: OpenApiResponse(description="Permission denied."),
    404: OpenApiResponse(description="Not found, or the notifications module is turned off."),
}
NOTIFICATION_WRITE_RESPONSES = {**NOTIFICATION_ERROR_RESPONSES, **errors(423, 503)}
LEGACY_HEADERS = [
    OpenApiParameter("Deprecation", str, OpenApiParameter.HEADER, response=True,
                     description="RFC 9745 deprecation date. The shared staff feed remains available to existing clients."),
    OpenApiParameter("Link", str, OpenApiParameter.HEADER, response=True,
                     description="Links to the personal staff inbox for this makerspace."),
]


class LegacyStaffFeedView(APIView):
    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        # Decision date, as a Structured Field Date (RFC 9745).
        response["Deprecation"] = "@1797206400"
        if makerspace_id := self.kwargs.get("makerspace_id"):
            href = reverse("notifications:inbox-list", args=[makerspace_id])
            response["Link"] = f'<{href}>; rel="successor-version"'
        return response


@extend_schema(tags=["Notifications"], deprecated=True, parameters=LEGACY_HEADERS)
class NotificationListView(LegacyStaffFeedView):
    permission_classes = [IsActiveStaff]
    http_method_names = ["get", "head", "options"]
    pagination_class = NotificationPagination

    @extend_schema(
        summary="List makerspace notifications",
        parameters=[
            OpenApiParameter(
                "unread",
                OpenApiTypes.BOOL,
                OpenApiParameter.QUERY,
                description="When true, return only unread notifications.",
            ),
            OpenApiParameter("page", OpenApiTypes.INT, OpenApiParameter.QUERY),
        ],
        responses={200: NotificationSerializer(many=True), **NOTIFICATION_ERROR_RESPONSES},
    )
    def get(self, request, makerspace_id, *args, **kwargs):
        makerspace = legacy_staff_feed_space(request.user, makerspace_id)
        queryset = scope_feed(request.user, makerspace.id, Notification.objects.filter(makerspace=makerspace)).order_by("-created_at")
        if request.query_params.get("unread") == "true":
            queryset = queryset.filter(read_at__isnull=True)
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request, view=self)
        serializer = NotificationSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)


@extend_schema(tags=["Notifications"], deprecated=True, parameters=LEGACY_HEADERS)
class NotificationUnreadCountView(LegacyStaffFeedView):
    permission_classes = [IsActiveStaff]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        summary="Get unread makerspace notification count",
        responses={
            200: NotificationUnreadCountSerializer,
            **NOTIFICATION_ERROR_RESPONSES,
        },
    )
    def get(self, request, makerspace_id, *args, **kwargs):
        makerspace = legacy_staff_feed_space(request.user, makerspace_id)
        count = scope_feed(request.user, makerspace.id, Notification.objects.filter(
            makerspace=makerspace,
            read_at__isnull=True,
        )).count()
        return Response({"count": count})


@extend_schema(tags=["Notifications"], deprecated=True, parameters=LEGACY_HEADERS)
class NotificationMarkReadView(LegacyStaffFeedView):
    permission_classes = [IsActiveStaff]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Mark a makerspace notification read",
        description="The mark is shared by all staff: a reader limited to one unit gets 403 `unit_scope_forbids`.",
        request=None,
        responses={200: NotificationSerializer, **NOTIFICATION_WRITE_RESPONSES},
    )
    def post(self, request, makerspace_id, pk, *args, **kwargs):
        makerspace = legacy_staff_feed_space(request.user, makerspace_id)
        require_shared_read_mark(request.user, makerspace.pk)
        with tenant_write(makerspace.pk):
            lock_notification_makerspaces((makerspace.pk,), role="write")
            rows = scope_feed(request.user, makerspace.pk, Notification.objects.filter(makerspace=makerspace))
            notification = get_object_or_404(rows.select_for_update(), pk=pk)
            if notification.read_at is None:
                notification.read_at = timezone.now()
                notification.save(update_fields=["read_at"])
                audit.record(request.user, "notification.read", makerspace=makerspace, target=notification)
        return Response(NotificationSerializer(notification).data)


@extend_schema(tags=["Notifications"], deprecated=True, parameters=LEGACY_HEADERS)
class NotificationMarkAllReadView(LegacyStaffFeedView):
    permission_classes = [IsActiveStaff]
    http_method_names = ["post", "options"]

    @extend_schema(
        summary="Mark all makerspace notifications read",
        description="The mark is shared by all staff: a reader limited to one unit gets 403 `unit_scope_forbids`.",
        request=None,
        responses={
            200: NotificationMarkAllReadSerializer,
            **NOTIFICATION_WRITE_RESPONSES,
        },
    )
    def post(self, request, makerspace_id, *args, **kwargs):
        from apps.core.lock_order import lock_makerspaces

        makerspace = legacy_staff_feed_space(request.user, makerspace_id)
        require_shared_read_mark(request.user, makerspace.pk)
        with tenant_write(makerspace.pk):
            lock_makerspaces((makerspace.pk,), role="write")
            unread = Notification.objects.filter(makerspace=makerspace, read_at__isnull=True)
            # Freeze candidates before scope_feed takes its machine-provenance snapshot.
            candidates = list(unread.order_by().values_list("pk", flat=True))
            rows = scope_feed(request.user, makerspace.pk, unread.filter(pk__in=candidates))
            ids = list(rows.values_list("pk", flat=True))
            updated = Notification.objects.filter(pk__in=ids, read_at__isnull=True).update(read_at=timezone.now())
            if updated:
                audit.record(request.user, "notification.read_all", makerspace=makerspace, target=makerspace,
                             meta={"updated": updated})
        return Response({"updated": updated})
