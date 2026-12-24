"""Announcements (superadmin), the signed-in notices feed and the public paused check."""

from django.utils.translation import gettext
from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from apps.accounts.platform_authority import is_platform_superadmin
from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.openapi_errors import errors
from apps.operations import operator_alerts
from apps.hardware_requests.submission_idempotency import IDEMPOTENCY_HEADER, SubmissionKey

from . import announcements, notices
from .models import PlatformAnnouncement, PlatformAnnouncementTarget
from .public_state import public_state

TAGS = ["Platform announcements"]


class PlatformAnnouncementSerializer(serializers.ModelSerializer):
    makerspaces = serializers.SerializerMethodField()
    created_by = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()

    class Meta:
        model = PlatformAnnouncement
        fields = ("id", "title", "body", "severity", "audience", "makerspaces", "starts_at", "ends_at", "send_email",
                  "show_to_members", "email_sent_at", "email_recipient_count", "email_failed_count", "email_skipped_at",
                  "cancelled_at", "created_by",
                  "created_at", "status")
        read_only_fields = fields

    def get_makerspaces(self, obj) -> list[dict]:
        targets = getattr(obj, "prefetched_targets", None)
        if targets is None:
            targets = obj.targets.select_related("makerspace")
        return [{"id": row.makerspace_id, "name": row.makerspace.name} for row in targets]

    def get_created_by(self, obj) -> str | None:
        return (obj.created_by.display_name or obj.created_by.username) if obj.created_by else None

    def get_status(self, obj) -> str:
        return announcements.status(obj)


class PlatformAnnouncementCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=120)
    body = serializers.CharField(max_length=4000)
    severity = serializers.ChoiceField(choices=PlatformAnnouncement.Severity.choices, default="info")
    audience = serializers.ChoiceField(choices=PlatformAnnouncement.Audience.choices, default="all_spaces")
    makerspace_ids = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=9223372036854775807), required=False, default=list, max_length=1000)
    starts_at = serializers.DateTimeField(required=False, allow_null=True, default=None)
    ends_at = serializers.DateTimeField(required=False, allow_null=True, default=None)
    send_email = serializers.BooleanField(default=False)
    show_to_members = serializers.BooleanField(default=False)

    def validate(self, attrs):
        if attrs.get("ends_at") and attrs.get("starts_at") and attrs["ends_at"] <= attrs["starts_at"]:
            raise serializers.ValidationError({"ends_at": gettext("End after the start.")})
        return attrs


class AnnouncementListCreateView(RecentReauthenticationMixin, GenericAPIView):
    permission_classes = [IsActiveSuperAdmin]
    serializer_class = PlatformAnnouncementSerializer

    @extend_schema(tags=TAGS, summary="List platform announcements",
                   responses={200: PlatformAnnouncementSerializer(many=True), **errors(401, 403)})
    def get(self, request):
        page = self.paginate_queryset(
            PlatformAnnouncement.objects.select_related("created_by").prefetch_related(Prefetch(
                "targets", queryset=PlatformAnnouncementTarget.objects.select_related("makerspace"),
                to_attr="prefetched_targets",
            ))
        )
        return self.get_paginated_response(PlatformAnnouncementSerializer(page, many=True).data)

    @extend_schema(tags=TAGS, summary="Create a banner announcement (and optional email to Space Managers)",
                   request=PlatformAnnouncementCreateSerializer, parameters=[IDEMPOTENCY_HEADER],
                   responses={201: PlatformAnnouncementSerializer, **errors(400, 401, 403, 409)})
    def post(self, request):
        body = PlatformAnnouncementCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        submission = SubmissionKey.parse(request.headers.get("Idempotency-Key"), actor=request.user,
                                         operation="platform.announcement", payload=body.validated_data)
        row = announcements.create(request.user, body.validated_data, submission=submission)
        return Response(PlatformAnnouncementSerializer(row).data, status=status.HTTP_201_CREATED)


class AnnouncementRetryEmailView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveSuperAdmin]

    @extend_schema(tags=TAGS, summary="Queue email again for failed announcement recipients", request=None,
                   responses={200: PlatformAnnouncementSerializer, **errors(401, 403, 404, 409)})
    def post(self, request, pk):
        get_object_or_404(PlatformAnnouncement, pk=pk)
        return Response(PlatformAnnouncementSerializer(announcements.retry_email(request.user, pk)).data)


class AnnouncementDetailView(APIView):
    permission_classes = [IsActiveSuperAdmin]

    @extend_schema(tags=TAGS, summary="Read a platform announcement",
                   responses={200: PlatformAnnouncementSerializer, **errors(401, 403, 404)})
    def get(self, request, pk):
        return Response(PlatformAnnouncementSerializer(get_object_or_404(PlatformAnnouncement, pk=pk)).data)


class AnnouncementCancelView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveSuperAdmin]

    @extend_schema(tags=TAGS, summary="Cancel a platform announcement", request=None,
                   responses={200: PlatformAnnouncementSerializer, **errors(401, 403, 404, 409)})
    def post(self, request, pk):
        get_object_or_404(PlatformAnnouncement, pk=pk)
        return Response(PlatformAnnouncementSerializer(announcements.cancel(request.user, pk)).data)


class PlatformNoticeAnnouncementSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    body = serializers.CharField()
    severity = serializers.CharField()
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField(allow_null=True)
    makerspace_ids = serializers.ListField(
        child=serializers.IntegerField(),
        help_text="The viewer's spaces this announcement reaches (empty for the superadmin = every space).")
    member_makerspace_ids = serializers.ListField(
        child=serializers.IntegerField(),
        help_text="The viewer's spaces where it reaches them as a member; member pages show only these.")


class PlatformNoticeSpaceSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    slug = serializers.CharField()
    state = serializers.ChoiceField(choices=("read_only", "suspended"))
    reason = serializers.CharField(allow_blank=True)
    since = serializers.DateTimeField(allow_null=True)


class OperatorAlertsSerializer(serializers.Serializer):
    backup = serializers.ChoiceField(choices=("ok", "off", "overdue", "external"))
    scheduler = serializers.ChoiceField(choices=("ok", "silent"))


class PlatformNoticesSerializer(serializers.Serializer):
    announcements = PlatformNoticeAnnouncementSerializer(many=True)
    spaces = PlatformNoticeSpaceSerializer(many=True)
    operator_alerts = OperatorAlertsSerializer(required=False, allow_null=True, help_text="Superadmins only.")


class PlatformNoticesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Live announcements and paused or read-only spaces for this account",
                   responses={200: PlatformNoticesSerializer, **errors(401)})
    def get(self, request):
        data = notices.notices_for(request.user)
        if is_platform_superadmin(request.user):
            data["operator_alerts"] = operator_alerts.check()
        return Response(PlatformNoticesSerializer(data).data)


class SpacePausedStateSerializer(serializers.Serializer):
    # `archived`: closed. `moved`: migrated to another deployment; no destination is returned.
    state = serializers.ChoiceField(choices=("active", "paused", "archived", "moved"))


class PublicAvailabilityView(APIView):
    """Tells the SPA which screen to show: the space, "paused", "closed" or "moved".

    A space's slug is public, so confirming it is archived or moved reveals nothing new. A missing
    space, one that never went live and an archived space hidden from the platform directory all
    stay the same 404, exactly like every other public route."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(tags=TAGS, summary="Whether a public space is active, paused, archived or moved",
                   responses={200: SpacePausedStateSerializer, **errors(404)})
    def get(self, request, makerspace_slug):
        state = public_state(str(makerspace_slug or "").strip())
        if state is None:
            raise Http404()
        return Response(SpacePausedStateSerializer({"state": state}).data)
