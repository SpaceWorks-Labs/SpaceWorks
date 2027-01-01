"""Decision 2125: staff serve a data request that reached them by e-mail or at the desk.

Two audited actions for `manage_members`, each with a required reason: prepare the person's own data export,
and record an erasure request into the queue the member's own requests use. A member's file is never served
here: it lands in their own Your data. Only a walk-in, who cannot sign in, is handed theirs by staff.
"""
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.models import User
from apps.admin_api.privacy_export_reason import prepared_reason
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.views_member_memberships import _makerspace
from apps.admin_api.views_membership_l4_common import staff_space
from apps.constants import PRIVATE_NO_STORE
from apps.data_export import storage
from apps.data_export.models import DataExportJob
from apps.data_export.paused_download import person_link
from apps.data_export.serializers import DataExportDownloadUrlSerializer
from apps.data_export.subject_services import create_subject_export, signed_download, subject_jobs
from apps.data_export.subject_views import enqueue
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces import membership_erasure
from apps.makerspaces.guest_erasure import record_guest_erasure
from apps.makerspaces.member_unit_scope import require_user_in_scope
from apps.makerspaces.models import GuestPass, MakerspaceMembership, MembershipErasureRequest
from apps.makerspaces.platform import feature_enabled
from apps.payments.payout_session import require_own_payout_session

MANAGE = rbac.Action.MANAGE_MEMBERS
TAGS = ["Admin members"]
ERRORS = {400: OpenApiResponse(ErrorSerializer), 401: OpenApiResponse(ErrorSerializer),
          403: OpenApiResponse(ErrorSerializer), 404: OpenApiResponse(ErrorSerializer)}


class PrivacyRequestReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, help_text="How and when the request arrived. Kept in the audit log.")


class StaffDataExportSerializer(serializers.ModelSerializer):
    class Meta:
        model = DataExportJob
        fields = ("id", "status", "failure_code", "created_at", "expires_at")
        read_only_fields = fields


class StaffDataExportStateSerializer(serializers.Serializer):
    can_download = serializers.BooleanField(help_text="True only for a walk-in, who has no account to open the file in.")
    latest = StaffDataExportSerializer(allow_null=True)
    latest_reason = serializers.CharField(allow_blank=True, help_text="Why staff prepared the latest export, as typed then.")
    person_link = serializers.CharField(allow_blank=True, help_text="Set only for a finished file in a paused space: "
                                        "the page where this person signs in and downloads it. Send it to them.")
    can_record_erasure = serializers.BooleanField(
        help_text="Erasure requests are on here and no request of this person is waiting.")


class RecordedErasureSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    status = serializers.CharField()


def _person(actor, space, user_id):
    """A member of this space in the actor's units, or a walk-in this space recorded; else 404."""
    require_user_in_scope(actor, space.pk, user_id, MANAGE)
    known = MakerspaceMembership.objects.filter(makerspace=space, user_id=user_id).exists() or (
        GuestPass.objects.filter(makerspace=space, holder_id=user_id, holder__is_walk_in=True).exists())
    user = User.objects.filter(pk=user_id).first() if known else None
    if user is None:
        raise NotFound()
    return user


def _state(actor, space, user):
    waiting = MembershipErasureRequest.objects.filter(
        Q(membership__user=user) | Q(holder=user), makerspace=space, status="requested")
    latest = subject_jobs(actor, user, space.pk).filter(prepared_by_staff=True).first()
    ready = (latest is not None and latest.status == DataExportJob.Status.AVAILABLE and latest.expires_at > timezone.now()
             and not user.is_walk_in)
    return {"can_record_erasure": feature_enabled(space, "membership.erasure") and not waiting.exists(),
            "can_download": user.is_walk_in,
            "person_link": person_link(space, latest) if ready else "", "latest": latest,
            "latest_reason": prepared_reason(actor, space, latest)}


class MemberDataExportView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Data requests staff can serve for one person",
                   description="Status only. The file itself is in the person's own account.",
                   responses={200: StaffDataExportStateSerializer, **ERRORS})
    def get(self, request, makerspace_id, user_id):
        space = _makerspace(request.user, makerspace_id, MANAGE)
        user = _person(request.user, space, user_id)
        return Response(StaffDataExportStateSerializer(_state(request.user, space, user)).data)

    @extend_schema(tags=TAGS, summary="Prepare one person's data export",
                   description="For a request that arrived by e-mail or at the desk. Works where members cannot request "
                               "an export themselves. The person is notified and finds the file in their own Your data. "
                               "Audited with the reason.",
                   request=PrivacyRequestReasonSerializer,
                   responses={202: StaffDataExportStateSerializer, **ERRORS,
                              429: OpenApiResponse(ErrorSerializer, description="Already prepared in the last day.")})
    def post(self, request, makerspace_id, user_id):
        space = _makerspace(request.user, makerspace_id, MANAGE)
        user = _person(request.user, space, user_id)
        data = PrivacyRequestReasonSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        enqueue(create_subject_export(user, space, prepared_by=request.user, reason=data.validated_data["reason"]))
        return Response(StaffDataExportStateSerializer(_state(request.user, space, user)).data, status=202)


class MemberDataExportDownloadView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Open a walk-in's data export to hand it over",
                   description="Only for a walk-in, who has no sign-in. A member's file answers 403. Audited. "
                               "403 full_session_required for access tokens and API clients: the file states payouts.",
                   request=None,
                   responses={200: DataExportDownloadUrlSerializer, **ERRORS,
                              503: OpenApiResponse(ErrorSerializer, description="Object storage unavailable.")})
    def post(self, request, makerspace_id, user_id, job_id):
        require_own_payout_session(request)  # decision 2458: the file lists what the person was paid
        space = _makerspace(request.user, makerspace_id, MANAGE)
        user = _person(request.user, space, user_id)
        job = get_object_or_404(subject_jobs(request.user, user, space.pk), pk=job_id)
        try:
            payload = signed_download(job, user, handed_over_by=request.user)
        except storage.ExportStorageError:
            return Response({"detail": gettext("Export storage is temporarily unavailable."),
                             "code": "storage_unavailable"}, status=503)
        response = Response(DataExportDownloadUrlSerializer(payload).data)
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response


class MemberErasureRecordView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Record an erasure request a member made outside the product",
                   description="Creates the same request the member would, with the reason as its note. The queue, its "
                               "blockers and the decision are unchanged. Audited.",
                   request=PrivacyRequestReasonSerializer, responses={201: RecordedErasureSerializer, **ERRORS})
    def post(self, request, makerspace_id, user_id):
        space = staff_space(request.user, makerspace_id, "erasure")
        user = _person(request.user, space, user_id)
        membership = MakerspaceMembership.objects.filter(makerspace=space, user=user).first()
        data = PrivacyRequestReasonSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        reason = data.validated_data["reason"]
        row = (membership_erasure.record_erasure(request.user, membership, reason) if membership
               else record_guest_erasure(request.user, space, user, reason))  # decision 2363: `_person` admits walk-ins only
        return Response(RecordedErasureSerializer(row).data, status=201)
