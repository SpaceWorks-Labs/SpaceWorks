from datetime import timedelta

from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.tenant_refusal import has_staff_standing
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.integrations.models import EmailLog
from apps.integrations.retry_offer import can_retry
from apps.integrations.services import EmailRetryError, retry_email_log
from apps.makerspaces.guest_pass_invites import without_unknown_mail
from apps.makerspaces.servability import servable_queryset
from apps.makerspaces.member_unit_scope import require_space_wide


class EmailLogPagination(PageNumberPagination):
    page_size = 24


class EmailLogSerializer(serializers.ModelSerializer):
    can_retry = serializers.SerializerMethodField()

    def get_can_retry(self, log) -> bool:
        return can_retry(log)

    class Meta:
        model = EmailLog
        fields = (
            "id",
            "to_email",
            "subject",
            "stream",
            "event",
            "audience",
            "status",
            "error",
            "attempts",
            "created_at",
            "sent_at",
            "can_retry",
        )
        read_only_fields = fields


class EmailLogQuerySerializer(serializers.Serializer):
    recent_days = serializers.IntegerField(min_value=1, max_value=365, required=False)


@extend_schema(
    tags=["Email logs"],
    summary="List makerspace email delivery logs",
    parameters=[OpenApiParameter("status", str, OpenApiParameter.QUERY), OpenApiParameter("recent_days", int, description="Limit to the last 1–365 days.")],
    responses={
        200: EmailLogSerializer(many=True),
        400: OpenApiResponse(description="Invalid status filter."),
        401: OpenApiResponse(description="Authentication required."),
        403: OpenApiResponse(description="Permission denied."),
        404: OpenApiResponse(description="Makerspace not found."),
    },
)
class EmailLogListView(APIView):
    permission_classes = [IsActiveStaff]
    http_method_names = ["get", "head", "options"]
    pagination_class = EmailLogPagination

    def get(self, request, makerspace_id, *args, **kwargs):
        if not has_staff_standing(request.user, makerspace_id):
            raise NotFound()
        require_action(request.user, rbac.Action.MANAGE_MAKERSPACE, makerspace_id)
        makerspace = get_object_or_404(servable_queryset(), pk=makerspace_id)
        # Recipient addresses of the whole space, with no unit on a row (decision 2188).
        require_space_wide(request.user, makerspace.pk, rbac.Action.MANAGE_MAKERSPACE)
        queryset = without_unknown_mail(rbac.scope_by_action(
            request.user, rbac.Action.MANAGE_MAKERSPACE, EmailLog.objects.all()).filter(makerspace=makerspace)).order_by("-created_at")
        filters = EmailLogQuerySerializer(data=request.query_params)
        filters.is_valid(raise_exception=True)
        if days := filters.validated_data.get("recent_days"):
            queryset = queryset.filter(created_at__gte=timezone.now() - timedelta(days=days))
        status_filter = request.query_params.get("status")
        if status_filter:
            valid_statuses = {choice for choice, _ in EmailLog.Status.choices}
            if status_filter not in valid_statuses:
                return Response(
                    {"status": gettext("Unknown status.")},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            queryset = queryset.filter(status=status_filter)

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(queryset, request, view=self)
        serializer = EmailLogSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)


@extend_schema(
    tags=["Email logs"],
    summary="Retry a failed makerspace email",
    request=None,
    responses={
        200: EmailLogSerializer,
        400: OpenApiResponse(description="Email log cannot be retried."),
        404: OpenApiResponse(description="Email log not found."),
    },
)
class EmailLogRetryView(APIView):
    permission_classes = [IsActiveStaff]
    http_method_names = ["post", "options"]

    def post(self, request, makerspace_id, pk, *args, **kwargs):
        queryset = rbac.scope_by_action(
            request.user,
            rbac.Action.MANAGE_MAKERSPACE,
            without_unknown_mail(servable_queryset(EmailLog.objects.all(), relation="makerspace")),
            field="makerspace_id",
        )
        # The makerspace_id path segment gives the origin-scope guard tenant context
        # (so tenant-domain admins aren't 403'd); also pins the log to that makerspace.
        log = get_object_or_404(queryset, pk=pk, makerspace_id=makerspace_id)
        require_space_wide(request.user, log.makerspace_id, rbac.Action.MANAGE_MAKERSPACE)
        try:
            retry_email_log(request.user, log)
        except EmailRetryError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(EmailLogSerializer(log).data)
