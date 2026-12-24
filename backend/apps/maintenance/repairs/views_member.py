"""Members report a problem with what they used, and see their own reports (#103).

A member reports from their own loan, booking, machine job or machine session, or (decision 2139) on any
machine of a space where they are an active member; anything else answers `reporter_not_eligible`. Claim sessions (kiosk walk-in claims) never report. Members
never see staff notes, technicians, quotes or who works the job -- only the state.
"""

import json
from hashlib import sha256

from django.core.serializers.json import DjangoJSONEncoder
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.hardware_requests.exceptions import ErrorSerializer

from apps.apiclients.throttling import MemberPrincipalRateThrottle
from apps.core.ascii_int import ascii_int
from apps.evidence.responses import storage_unavailable_response
from apps.evidence.storage import StorageUnavailable
from apps.machines.views_service_cancel import _require_owner_session
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import servable_queryset

from . import areas, photos, reporting, services_issues as svc
from .serializers_actions import IssuePhotoUploadResponseSerializer, IssuePhotoUploadSerializer, IssueReportCreateSerializer
from .serializers_issues import IssueReportCreatedSerializer, MemberIssueReportSerializer
from .views_common import ERRORS

TAGS = ["Member repairs"]


class MemberIssuePhotoSerializer(IssuePhotoUploadSerializer):
    makerspace_id = serializers.IntegerField(min_value=1, required=False)
    makerspace_slug = serializers.SlugField(required=False, max_length=50)

    def validate(self, attrs):
        if not (attrs.get("makerspace_id") or attrs.get("makerspace_slug")):
            raise serializers.ValidationError({"makerspace_id": gettext("Name the makerspace.")})
        return attrs


def _space(pk=None, slug=None):
    lookup = {"pk": pk} if pk else {"slug": slug}
    space = get_object_or_404(servable_queryset(Makerspace.objects.all()), **lookup)
    if not areas.areas_on(space, areas.REPORTING):
        areas.refuse("issue reporting")
    return space


def report_subject(space, data, *, member=None, email_key=None, email=None):
    if data.get("loan_id"):
        origin, subject_type, subject = reporting.loan_subject(
            space, data["loan_id"], member=member, email_key=email_key, product_id=data.get("product_id"),
            asset_id=data.get("asset_id"))
        return "loan", origin, subject_type, subject
    if data.get("booking_id") or data.get("booking_token"):
        origin, subject_type, subject = reporting.booking_subject(
            space, data.get("booking_id"), token=data.get("booking_token"), member=member, email=email)
        return "booking", origin, subject_type, subject
    if data.get("machine_session_id"):
        origin, subject_type, subject = reporting.session_subject(space, data["machine_session_id"], member=member)
        return "session", origin, subject_type, subject
    if data.get("product_id"):
        origin, subject_type, subject = reporting.item_subject(space, data["product_id"], member=member, email_key=email_key)
        return "loan", origin, subject_type, subject
    if data.get("machine_id") and email:
        origin, subject_type, subject = reporting.booked_machine_subject(space, data["machine_id"], email=email)
        return "booking", origin, subject_type, subject
    if data.get("machine_id"):
        origin, subject_type, subject = reporting.machine_subject(space, data["machine_id"], member=member)
        return "machine", origin, subject_type, subject
    origin, subject_type, subject = reporting.job_subject(space, data["machine_job_id"], member=member)
    return "machine_job", origin, subject_type, subject


class MemberIssueListView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [MemberPrincipalRateThrottle]
    throttle_scope = "public_request_submit"

    @extend_schema(tags=TAGS, summary="Problems I reported", parameters=[OpenApiParameter("makerspace", int, required=False)],
                   responses={200: MemberIssueReportSerializer(many=True), **ERRORS})
    def get(self, request):
        from apps.maintenance.models import IssueReport
        user = _require_owner_session(request)
        rows = servable_queryset(IssueReport.objects.filter(reporter=user).select_related(
            "makerspace", "machine", "product", "asset", "room"), relation="makerspace")
        if space_id := ascii_int(request.query_params.get("makerspace")):
            rows = rows.filter(makerspace_id=space_id)
        visible = []
        # Filter streams before the cap so disabled history cannot crowd out live rows.
        for row in rows.order_by("-created_at", "-id").iterator(chunk_size=100):
            if areas.area_on(row.makerspace, row.area):
                visible.append(row)
                if len(visible) == 100:
                    break
        return Response(MemberIssueReportSerializer(visible, many=True).data)

    @extend_schema(tags=TAGS, summary="Report a problem with my loan, booking, machine job, machine session or a machine of my space",
                   parameters=[OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER,
                                                description="Optional replay key for this report, at most 64 characters.")],
                   request=IssueReportCreateSerializer,
                   responses={200: IssueReportCreatedSerializer, 201: IssueReportCreatedSerializer, **ERRORS})
    def post(self, request):
        user = _require_owner_session(request)
        body = IssueReportCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        if not (data.get("makerspace_id") or data.get("makerspace_slug")):
            raise serializers.ValidationError({"makerspace_id": gettext("Name the makerspace.")})
        space = _space(data.get("makerspace_id"), data.get("makerspace_slug"))
        source, origin, subject_type, subject = report_subject(space, data, member=user)
        areas.require(space, areas.REPORTING[areas.SUBJECT_AREA[subject_type]])
        key = request.headers.get("Idempotency-Key", "").strip()
        if len(key) > 64:
            raise serializers.ValidationError({"detail": gettext("The Idempotency-Key is too long."), "code": "idempotency_key_invalid"})
        operation = sha256(key.encode()).hexdigest() if key else ""
        fingerprint = (salted_hmac("member-issue-report", json.dumps(data, cls=DjangoJSONEncoder, sort_keys=True),
                                   algorithm="sha256").hexdigest() if operation else "")
        prior = svc.replayed_report(space, user, operation, fingerprint)
        if prior is not None:
            return Response({"id": prior.pk, "state": prior.state})
        try:
            validated = photos.validate(space, data["photos"], photos.owner_for_user(user))
        except serializers.ValidationError:
            # Another request can attach the photos after the first replay lookup.
            prior = svc.replayed_report(space, user, operation, fingerprint)
            if prior is not None:
                return Response({"id": prior.pk, "state": prior.state})
            raise
        issue, created = svc.file_report_with_status(
            space, reporter=user, source=source, origin=origin, subject_type=subject_type, subject=subject,
            title=data["title"], description=data["description"], validated=validated,
            reporter_name=user.display_name or user.get_full_name(), operation=operation, fingerprint=fingerprint,
        )
        return Response({"id": issue.pk, "state": issue.state},
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class MemberIssuePhotoUploadView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [MemberPrincipalRateThrottle]
    throttle_scope = "public_request_submit"

    @extend_schema(tags=TAGS, summary="Presign a private photo for my report (staging key)",
                   request=MemberIssuePhotoSerializer, responses={201: IssuePhotoUploadResponseSerializer, **ERRORS,
                   400: OpenApiResponse(ErrorSerializer, description="Invalid upload; upload_size_required (declare size in bytes on PUT-only storage), upload_limit (file/headroom) or limit_reached (combined storage)."),
                   409: OpenApiResponse(ErrorSerializer, description="storage_public_images_bytes_quota_reached."),
                   503: OpenApiResponse(ErrorSerializer, description="Storage unavailable.")})
    def post(self, request):
        user = _require_owner_session(request)
        body = MemberIssuePhotoSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        space = _space(body.validated_data.get("makerspace_id"), body.validated_data.get("makerspace_slug"))
        try:
            data = photos.issue_upload(space, body.validated_data["content_type"], photos.owner_for_user(user), **({"size": body.validated_data.get("size")} if body.validated_data.get("size") is not None else {}))
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response(data, status=status.HTTP_201_CREATED)


class LoanItemSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    asset_id = serializers.IntegerField(allow_null=True)
    name = serializers.CharField()


class MemberLoanItemsView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [MemberPrincipalRateThrottle]
    throttle_scope = "request_status"

    @extend_schema(tags=TAGS, summary="What I can report on from one of my loans",
                   parameters=[OpenApiParameter("makerspace", int), OpenApiParameter("loan", int)],
                   responses={200: LoanItemSerializer(many=True), **ERRORS})
    def get(self, request):
        from apps.hardware_requests.models import HardwareRequestItemAsset
        user = _require_owner_session(request)
        space_id = ascii_int(request.query_params.get("makerspace"))
        loan_id = ascii_int(request.query_params.get("loan"))
        if space_id is None or loan_id is None:
            raise serializers.ValidationError({"loan": gettext("Give the makerspace and the loan.")})
        loan = reporting._loan(_space(space_id), loan_id, user, None)
        units = HardwareRequestItemAsset.objects.filter(request_item__request=loan).select_related("asset__product")
        rows = [{"product_id": unit.asset.product_id, "asset_id": unit.asset_id,
                 "name": f"{unit.asset.product.name} ({unit.asset.asset_tag})"} for unit in units]
        with_units = {row["product_id"] for row in rows}
        rows += [{"product_id": item.product_id, "asset_id": None, "name": item.product.name}
                 for item in loan.items.select_related("product") if item.product_id not in with_units]
        return Response(rows)
