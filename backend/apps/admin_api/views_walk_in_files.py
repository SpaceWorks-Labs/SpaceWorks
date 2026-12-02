"""Decision 990: a front-desk member uploads the file a walk-in's application form asks for.

The person does not exist yet when the form is filled in, so the staff member owns the staged file; creating the walk-in
(`views_walk_in`) binds it to the new application and hands it to the person. Same gate as the walk-in form itself
(`ISSUE_DIRECT_LOAN`) plus an explicit `membership` module gate (decision 1000), same storage lifecycle as an applicant's upload, audited with `by_staff`.
"""
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.views_walk_in import ERRORS
from apps.evidence import storage
from apps.evidence.responses import storage_unavailable_response
from apps.hardware_requests.direct_loan_views import _makerspace_for_action, _require
from apps.makerspaces import application_files as files
from apps.makerspaces.guards import require_module
from apps.makerspaces.views_application_files import (
    FileCompleteSerializer, FilePresignSerializer, FileReferenceSerializer, FileUploadSerializer, UPLOAD_ERRORS, _schema,
)


def _space(request, makerspace_id):
    space = _makerspace_for_action(request.user, rbac.Action.ISSUE_DIRECT_LOAN, makerspace_id)
    _require(request.user, rbac.Action.ISSUE_DIRECT_LOAN, space.id)
    require_module(space, "membership")  # decision 1000: authority first, then the module (404 off), then validation
    return space


class WalkInFilePresignView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin memberships"], summary="Create an upload URL for a walk-in's application file (staging only)",
                   description="Requires issue_direct_loan. The file is staged under the staff member until the walk-in "
                               "is created with its reference, which binds it to the new application.",
                   request=FilePresignSerializer, responses={201: FileUploadSerializer, **ERRORS, **UPLOAD_ERRORS})
    def post(self, request, makerspace_id):
        space = _space(request, makerspace_id)
        data = FilePresignSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        question = files.file_question(_schema(space, request.user, {**values, "request_id": None}), values["question_id"])
        try:
            payload = files.create_upload(request.user, space, question, size=values["size"],
                                          content_type=values["content_type"], by_staff=True)
        except storage.StorageUnavailable:
            return storage_unavailable_response()
        return Response(payload, status=201)


class WalkInFileCompleteView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin memberships"], summary="Validate and accept a walk-in's uploaded application file",
                   description="Requires issue_direct_loan. Returns the reference to put in the walk-in's answers.",
                   request=FileCompleteSerializer, responses={200: FileReferenceSerializer, **ERRORS, **UPLOAD_ERRORS})
    def post(self, request, makerspace_id):
        space = _space(request, makerspace_id)
        data = FileCompleteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        question = files.file_question(_schema(space, request.user, {**values, "request_id": None}), values["question_id"])
        try:
            payload = files.complete(request.user, space, question, file_key=values["file_key"],
                                     size=values["size"], content_type=values["content_type"])
        except storage.StorageUnavailable:
            return storage_unavailable_response()
        return Response(payload)
