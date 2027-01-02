"""Membership pause routes (decision 980): staff pause/resume/list, and the member's own pause.

* Staff (`manage_members`, `membership.freeze`): `POST/DELETE admin/makerspaces/<id>/memberships/<pk>/pause`,
  `GET admin/makerspaces/<id>/membership-pauses`.
* Member: `GET/POST/DELETE member/makerspaces/<id>/membership-pause`; starting needs the space's
  `membership.freeze_self_service` switch, resuming early is always allowed for the member's own pause.

404 while the module or switch is off or across tenants; 403 without the action.
"""
from django.http import Http404
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.views_membership_l4_common import staff_membership, staff_space
from apps.makerspaces import membership_freeze_services as services
from apps.makerspaces.member_activity_service import active_membership
from apps.makerspaces.member_unit_scope import narrow_memberships
from apps.makerspaces.membership_freeze import SELF_SERVICE_FEATURE, active_freeze, freeze_on
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_membership_freeze import MembershipFreeze
from apps.makerspaces.paged_lists import paged_response
from apps.makerspaces.platform import feature_enabled
from apps.openapi_errors import errors
from apps.constants import PRIVATE_NO_STORE_HEADERS

TAG = "Membership pause"


class MembershipPauseInputSerializer(serializers.Serializer):
    resume_on = serializers.DateField(help_text="The day the membership resumes, in the space's own calendar.")
    reason = serializers.CharField(max_length=200, allow_blank=True, required=False, trim_whitespace=True)


class MembershipPauseSerializer(serializers.ModelSerializer):
    member_name = serializers.SerializerMethodField()

    class Meta:
        model = MembershipFreeze
        fields = ("id", "membership", "member_name", "status", "starts_at", "resume_at", "resumed_at",
                  "shifted_seconds", "reason", "requested_by_member")
        read_only_fields = fields

    def get_member_name(self, obj) -> str:
        user = obj.membership.user
        return user.get_full_name() or user.email


class MembershipPauseStateSerializer(serializers.Serializer):
    pause = MembershipPauseSerializer(allow_null=True)
    can_start = serializers.BooleanField()


class MembershipPauseListSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = MembershipPauseSerializer(many=True)


class StaffPauseView(APIView):
    permission_classes = [IsActiveStaff]

    def _membership(self, request, makerspace_id, pk):
        membership = staff_membership(request.user, pk, "freeze")
        if membership.makerspace_id != makerspace_id:
            raise Http404
        return membership

    @extend_schema(tags=[TAG], summary="Pause a membership", request=MembershipPauseInputSerializer,
                   description="Holds the member's current term until `resume_on`: no charges, no renewal, "
                               "borrowing suspended. Needs manage_members and `membership.freeze`.",
                   responses={201: MembershipPauseSerializer, **errors(400, 401, 403, 404, 423)})
    def post(self, request, makerspace_id, pk):
        membership = self._membership(request, makerspace_id, pk)
        data = MembershipPauseInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        freeze = services.start_freeze(request.user, makerspace_id, membership.pk,
                                       resume_on=data.validated_data["resume_on"],
                                       reason=data.validated_data.get("reason", ""))
        return Response(MembershipPauseSerializer(freeze).data, status=201)

    @extend_schema(tags=[TAG], summary="Resume a paused membership now", request=None,
                   description="Moves the term (and later terms) later by the time paused.",
                   responses={200: MembershipPauseSerializer, **errors(400, 401, 403, 404, 423)})
    def delete(self, request, makerspace_id, pk):
        membership = self._membership(request, makerspace_id, pk)
        freeze = active_freeze(membership)
        if freeze is None:
            raise Http404
        return Response(MembershipPauseSerializer(services.end_freeze(request.user, makerspace_id, freeze.pk)).data)


class StaffPauseListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Membership pauses",
                   description="Active pauses first, then newest first; paginated (24 a page, `page`, `page_size` up "
                               "to 100) with the true `count`. Filter by `status=active|resumed` and `membership`.",
                   parameters=[OpenApiParameter("status", str, required=False),
                               OpenApiParameter("membership", int, required=False),
                               OpenApiParameter("page", int, required=False),
                               OpenApiParameter("page_size", int, required=False)],
                   responses={200: MembershipPauseListSerializer, **errors(400, 401, 403, 404)})
    def get(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, "freeze")
        members = narrow_memberships(MakerspaceMembership.objects.filter(makerspace=space), request.user,
                                     space.pk, rbac.Action.MANAGE_MEMBERS)
        rows = MembershipFreeze.objects.filter(makerspace=space, membership__in=members).select_related("membership__user")
        if request.query_params.get("status") in ("active", "resumed"):
            rows = rows.filter(status=request.query_params["status"])
        membership = request.query_params.get("membership")
        if membership is not None:
            try:
                membership_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1).run_validation(membership)
            except serializers.ValidationError as exc:
                raise serializers.ValidationError({"detail": gettext("Choose a valid membership ID."),
                                                   "code": "membership_invalid"}) from exc
            rows = rows.filter(membership_id=membership_id)
        # Sort active pauses before resumed pauses.
        return paged_response(self, request, rows.order_by("status", "-starts_at", "-pk"), MembershipPauseSerializer)


class MemberPauseView(APIView):
    permission_classes = [IsAuthenticated]

    def _membership(self, request, makerspace_id):
        membership = active_membership(request.user, makerspace_id)
        if membership is None or not freeze_on(membership.makerspace):
            raise Http404
        return membership

    @extend_schema(tags=[TAG], summary="My pause", request=None,
                   responses={200: MembershipPauseStateSerializer, **errors(401, 404)})
    def get(self, request, makerspace_id):
        membership = self._membership(request, makerspace_id)
        freeze = active_freeze(membership)
        can_start = freeze is None and feature_enabled(membership.makerspace, SELF_SERVICE_FEATURE)
        return Response({"pause": MembershipPauseSerializer(freeze).data if freeze else None, "can_start": can_start},
                        headers=PRIVATE_NO_STORE_HEADERS)

    @extend_schema(tags=[TAG], summary="Pause my own membership", request=MembershipPauseInputSerializer,
                   description="Needs the space's `membership.freeze_self_service` switch.",
                   responses={201: MembershipPauseSerializer, **errors(400, 401, 403, 404, 423)})
    def post(self, request, makerspace_id):
        membership = self._membership(request, makerspace_id)
        data = MembershipPauseInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        freeze = services.start_freeze(request.user, makerspace_id, membership.pk,
                                       resume_on=data.validated_data["resume_on"],
                                       reason=data.validated_data.get("reason", ""))
        return Response(MembershipPauseSerializer(freeze).data, status=201)

    @extend_schema(tags=[TAG], summary="Resume my membership now", request=None,
                   responses={200: MembershipPauseSerializer, **errors(400, 401, 403, 404, 423)})
    def delete(self, request, makerspace_id):
        membership = self._membership(request, makerspace_id)
        freeze = active_freeze(membership)
        if freeze is None:
            raise Http404
        return Response(MembershipPauseSerializer(services.end_freeze(request.user, makerspace_id, freeze.pk)).data)
