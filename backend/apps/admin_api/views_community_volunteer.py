"""Decision 223 (k): staff routes for volunteer hours and the membership credit they earn (lane L3b).

`manage_members` logs hours for a member (approved at once), decides pending entries, imports verified event
shifts and voids an unused credit. Every route answers 404 while `membership.volunteer_credit` is off, and
every write is audited by the service. Credits reduce a membership charge only through the charge path
(`volunteer_credit.reduce_charge`); nothing here edits a price.
"""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.models import User
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.views_membership_l4_common import staff_space
from apps.admin_api.views_roles import ERRORS
from apps.core.ascii_int import ascii_int
from apps.hardware_requests.submission_idempotency import IDEMPOTENCY_HEADER, SubmissionKey
from apps.hardware_requests.workflow_errors import RequestValidationError
from apps.makerspaces import volunteer_credit, volunteer_hours
from apps.makerspaces.member_unit_scope import narrow_user_queryset, require_space_wide
from apps.makerspaces.models import MakerspaceMembership, VolunteerCredit, VolunteerHourEntry
from apps.makerspaces.serializers_community import (
    VoidInputSerializer, VolunteerCreditSerializer, VolunteerDecisionSerializer, VolunteerEntrySerializer,
    VolunteerImportResultSerializer, VolunteerLogInputSerializer,
)
from django.utils.translation import gettext

TAG = "Admin community"
FEATURE = "volunteer_credit"


class _Pager(PageNumberPagination):
    page_size = 24


def _member_filter(rows, request):
    raw = request.query_params.get("member_id")
    if raw is None or raw == "":
        return rows
    member_id = ascii_int(raw)
    if member_id is None:
        raise RequestValidationError(gettext("Give a valid member id."), code="invalid_member_id")
    return rows.filter(member_id=member_id)


def _in_scope(rows, request, space, user_lookup="member_id"):
    """Decision 2188: unit-limited staff see and act on their own unit's members only (others are 404)."""
    return narrow_user_queryset(rows, request.user, space.pk, user_lookup, rbac.Action.MANAGE_MEMBERS)


class VolunteerHoursListView(APIView):
    permission_classes = [IsActiveStaff]
    pagination_class = _Pager

    @extend_schema(tags=[TAG], summary="List volunteer hour entries",
                   description="Requires manage_members and membership.volunteer_credit. Filter by `status` "
                               "(pending, approved, rejected) or `member_id`. Invalid IDs return 400 `invalid_member_id`. "
                               "Unit-limited staff see their own unit's members only.",
                   parameters=[OpenApiParameter("status", str), OpenApiParameter("member_id", int)],
                   responses={200: VolunteerEntrySerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, FEATURE)
        rows = _in_scope(VolunteerHourEntry.objects.filter(makerspace=space).select_related("member"),
                         request, space)
        if request.query_params.get("status") in VolunteerHourEntry.Status.values:
            rows = rows.filter(status=request.query_params["status"])
        rows = _member_filter(rows, request)
        pager = _Pager()
        return pager.get_paginated_response(
            VolunteerEntrySerializer(pager.paginate_queryset(rows, request), many=True).data)

    @extend_schema(tags=[TAG], summary="Log volunteer hours for a member",
                   description="Staff-logged hours are approved at once and may convert into a credit. The "
                               "member must hold an active membership. A matching key replays with 200. Audited. "
                               "403 `self_verification_forbidden` for your own hours; 404 for a member outside "
                               "your unit.",
                   parameters=[IDEMPOTENCY_HEADER], request=VolunteerLogInputSerializer,
                   responses={200: VolunteerEntrySerializer, 201: VolunteerEntrySerializer, **ERRORS})
    def post(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, FEATURE)
        data = VolunteerLogInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = dict(data.validated_data)
        members = _in_scope(MakerspaceMembership.objects.filter(makerspace=space, status="active"),
                            request, space, "user_id")
        member = User.objects.filter(pk=values.pop("member_id", None), pk__in=members.values("user_id")).first()  # gmem3: no account oracle
        if member is None:
            raise NotFound(gettext("No account matches that member."))
        key = SubmissionKey.parse(request.headers.get("Idempotency-Key"), actor=request.user,
                                  operation="volunteer_hours_log", payload={**values, "member_id": member.pk})
        entry, replayed = volunteer_hours.log_staff_hours(request.user, space, member, key=key, **values)
        return Response(VolunteerEntrySerializer(entry).data,
                        status=status.HTTP_200_OK if replayed else status.HTTP_201_CREATED)


class VolunteerHoursDecideView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Approve or reject a pending volunteer entry",
                   description="Approving converts approved minutes into credits when the policy asks for it. "
                               "409 `entry_not_pending` once decided. Audited. "
                               "403 `self_verification_forbidden` when approving your own entry; 404 outside "
                               "your unit.",
                   request=VolunteerDecisionSerializer, responses={200: VolunteerEntrySerializer, **ERRORS})
    def post(self, request, makerspace_id, entry_id):
        space = staff_space(request.user, makerspace_id, FEATURE)
        entries = _in_scope(VolunteerHourEntry.objects.select_related("member"), request, space)
        entry = get_object_or_404(entries, pk=entry_id, makerspace=space)
        data = VolunteerDecisionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = volunteer_hours.review_entry(request.user, entry, approve=data.validated_data["approve"],
                                           note=data.validated_data.get("note", ""))
        return Response(VolunteerEntrySerializer(row).data)


class VolunteerHoursImportView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Offer verified event-shift hours for approval",
                   description="Creates pending entries from verified event contribution hours not yet "
                               "imported; needs events.volunteering. Importing twice creates nothing new. "
                               "403 `unit_scope_forbids` for unit-limited staff.",
                   request=None, responses={200: VolunteerImportResultSerializer, **ERRORS})
    def post(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, FEATURE)
        require_space_wide(request.user, space.pk, rbac.Action.MANAGE_MEMBERS)  # decision 2188
        from apps.events.volunteer_hours_adapter import import_verified_hours
        return Response({"created": import_verified_hours(request.user, space)})


class VolunteerCreditListView(APIView):
    permission_classes = [IsActiveStaff]
    pagination_class = _Pager

    @extend_schema(tags=[TAG], summary="List volunteer credits",
                   description="Requires manage_members and membership.volunteer_credit. Filter by `member_id`. "
                               "Invalid IDs return 400 `invalid_member_id`. Unit-limited staff see their own unit only.",
                   parameters=[OpenApiParameter("member_id", int)],
                   responses={200: VolunteerCreditSerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, FEATURE)
        rows = VolunteerCredit.objects.filter(makerspace=space).select_related("member").order_by("-created_at", "-pk")
        rows = _in_scope(rows, request, space)
        rows = _member_filter(rows, request)
        pager = _Pager()
        return pager.get_paginated_response(
            VolunteerCreditSerializer(pager.paginate_queryset(rows, request), many=True).data)


class VolunteerCreditVoidView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Void an unused volunteer credit",
                   description="Only an available credit can be voided; an applied one is history. Audited. "
                               "404 for a member outside your unit.",
                   request=VoidInputSerializer, responses={200: VolunteerCreditSerializer, **ERRORS})
    def post(self, request, makerspace_id, credit_id):
        space = staff_space(request.user, makerspace_id, FEATURE)
        credit = get_object_or_404(_in_scope(VolunteerCredit.objects.all(), request, space),
                                   pk=credit_id, makerspace=space)
        data = VoidInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(VolunteerCreditSerializer(
            volunteer_credit.void_credit(request.user, credit, data.validated_data.get("reason", ""))).data)
