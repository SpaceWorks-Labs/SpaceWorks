"""Decision 989: the applicant's routes for application-form FILE questions.

Presign (staging only) -> complete (the server validates and promotes once) -> the file's reference goes in the
answers. Own uploads only: another person's upload is a 404. See `application_files.py` for the lifecycle.
"""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.card_designs.serializers_openapi import StagedUploadSerializer
from apps.evidence import storage
from apps.evidence.responses import storage_unavailable_response
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces import application_files as files
from apps.makerspaces import application_files_serve as serve
from apps.makerspaces.membership_admission_settings import application_schema_for, settings_for
from apps.makerspaces.membership_plan_policy import plan_policy
from apps.makerspaces.models import MembershipApplicationFile as File, MembershipPlan, MembershipRequest
from apps.makerspaces.throttles import MemberImagePresignThrottle
from apps.makerspaces.views_admission import ERRORS, own_admission_space

EDITABLE = ("changes_requested", "accepted_awaiting_form")
_ID = {"min_value": 1, "max_value": 9223372036854775807}
UPLOAD_ERRORS = {400: OpenApiResponse(ErrorSerializer, description=(
    "application_file_question_invalid, application_file_invalid (type/size), application_file_limit, "
    "application_file_closed, upload_size_required, limit_reached or storage_*_quota_reached."))}


class FilePresignSerializer(serializers.Serializer):
    question_id = serializers.CharField(max_length=64)
    size = serializers.IntegerField(min_value=1, max_value=10485760)
    content_type = serializers.CharField(max_length=100)
    plan_id = serializers.IntegerField(required=False, allow_null=True, **_ID)
    request_id = serializers.IntegerField(required=False, allow_null=True, **_ID)


class FileReferenceSerializer(serializers.Serializer):
    asset_id = serializers.IntegerField()
    generation = serializers.IntegerField()
    state = serializers.CharField()
    question_id = serializers.CharField()
    expected_bytes = serializers.IntegerField()
    actual_bytes = serializers.IntegerField(allow_null=True)
    canonical_mime = serializers.CharField(allow_blank=True)
    sha256 = serializers.CharField(allow_blank=True)


class FileUploadSerializer(StagedUploadSerializer):
    """Where to put the bytes. Send `file_key` back with `complete`; no file exists until then."""
    file_key = serializers.CharField()
    question_id = serializers.CharField()
    expected_bytes = serializers.IntegerField()
    content_type = serializers.CharField()


class FileCompleteSerializer(serializers.Serializer):
    file_key = serializers.CharField(max_length=80)
    question_id = serializers.CharField(max_length=64)
    size = serializers.IntegerField(min_value=1, max_value=10485760)
    content_type = serializers.CharField(max_length=100)
    plan_id = serializers.IntegerField(required=False, allow_null=True, **_ID)
    request_id = serializers.IntegerField(required=False, allow_null=True, **_ID)


class FileLinkSerializer(serializers.Serializer):
    url = serializers.CharField()
    expires_in = serializers.IntegerField()
    content_type = serializers.CharField()
    size_bytes = serializers.IntegerField()


def _schema(space, user, data):
    """The form the upload is for: the open request's pinned form, or the plan's current form for a new request."""
    if data.get("request_id"):
        row = get_object_or_404(MembershipRequest, pk=data["request_id"], user=user, makerspace=space)
        if row.state not in EDITABLE:
            raise files.refuse("application_file_closed", "This application is not waiting for files.")
        return row.application_schema
    base = settings_for(space)
    plan = (MembershipPlan.objects.filter(makerspace=space, pk=data["plan_id"], is_active=True).first()
            if data.get("plan_id") else base.default_plan)
    return application_schema_for(space, plan_policy(space, plan, base))


class MemberApplicationFilePresignView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [MemberImagePresignThrottle]

    @extend_schema(tags=["Memberships"], summary="Create an upload URL for an application-form file (staging only)",
                   description="Declare the exact size and type. Upload to the returned URL, then call `complete`; "
                               "the file's `{asset_id, generation, sha256}` goes in the answers.",
                   request=FilePresignSerializer, responses={201: FileUploadSerializer, **ERRORS, **UPLOAD_ERRORS})
    def post(self, request, makerspace_id):
        space = own_admission_space(request.user, makerspace_id)
        data = FilePresignSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        question = files.file_question(_schema(space, request.user, values), values["question_id"])
        try:
            payload = files.create_upload(request.user, space, question, size=values["size"],
                                          content_type=values["content_type"])
        except storage.StorageUnavailable:
            return storage_unavailable_response()
        return Response(payload, status=201)


class MemberApplicationFileCompleteView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "membership_application_files"

    @extend_schema(tags=["Memberships"], summary="Validate and accept an uploaded application-form file",
                   description="Send the `file_key` from the presign with the declared size and type. The server reads the staged "
                               "bytes, checks they decode as that type, hashes and scans them, writes the private object "
                               "once and returns the reference for the answers. Repeating the call is harmless.",
                   request=FileCompleteSerializer, responses={200: FileReferenceSerializer, **ERRORS, **UPLOAD_ERRORS})
    def post(self, request, makerspace_id):
        space = own_admission_space(request.user, makerspace_id)
        data = FileCompleteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        question = files.file_question(_schema(space, request.user, values), values["question_id"])
        try:
            payload = files.complete(request.user, space, question, file_key=values["file_key"],
                                     size=values["size"], content_type=values["content_type"])
        except storage.StorageUnavailable:
            return storage_unavailable_response()
        return Response(payload)


class MemberApplicationFileView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "membership_application_files"

    @extend_schema(tags=["Memberships"], summary="Remove one of your own unattached application-form uploads",
                   responses={204: None, **ERRORS})
    def delete(self, request, makerspace_id, asset_id):
        space = own_admission_space(request.user, makerspace_id)
        files.discard(request.user, space, asset_id)
        return Response(status=204)


class MemberApplicationFileLinkView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "membership_admission_reads"

    @extend_schema(tags=["Memberships"], summary="A short-lived download link for your own application file",
                   responses={200: FileLinkSerializer, **ERRORS})
    def get(self, request, makerspace_id, asset_id):
        space = own_admission_space(request.user, makerspace_id)
        row = get_object_or_404(File, pk=asset_id, makerspace=space, owner=request.user,
                                state__in=(File.State.READY, File.State.ATTACHED))
        try:
            return Response(serve.signed_link(row))
        except storage.StorageUnavailable:
            return storage_unavailable_response()

