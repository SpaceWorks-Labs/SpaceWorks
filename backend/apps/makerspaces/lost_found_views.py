"""Lost and found routes (decision 980).

* Staff (`manage_members`, `membership.lost_found`): `GET/POST admin/makerspaces/<id>/lost-found`,
  `PATCH .../<pk>`, `POST .../<pk>/claim` (hand over), `POST .../<pk>/dispose`.
* Member: `GET member/makerspaces/<id>/lost-found` (unclaimed items), `POST .../<pk>/claim-request`.
"""
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.views_membership_l4_common import staff_space
from apps.makerspaces import lost_found_services as services
from apps.makerspaces.local_time import local_now
from apps.makerspaces.member_activity_service import active_membership
from apps.makerspaces.member_unit_scope import allowed_user_ids
from apps.makerspaces.models_lost_found import LostFoundItem
from apps.makerspaces.paged_lists import paged_response
from apps.openapi_errors import errors

TAG = "Member lost and found"
FEATURE_KEY = "lost_found"


class LostFoundItemWriteSerializer(serializers.Serializer):
    description = serializers.CharField(max_length=160, trim_whitespace=True, help_text="Shown to every member.")
    details = serializers.CharField(max_length=500, allow_blank=True, required=False, trim_whitespace=True,
                                    help_text="Identifying details an owner should be able to give. Staff only; never sent to members.")
    found_on = serializers.DateField(required=False)
    found_location = serializers.CharField(max_length=120, allow_blank=True, required=False, trim_whitespace=True)


class LostFoundItemPatchSerializer(LostFoundItemWriteSerializer):
    description = serializers.CharField(max_length=160, trim_whitespace=True, required=False)


class LostFoundHandOverSerializer(serializers.Serializer):
    claimed_by = serializers.IntegerField(required=False, help_text="User id of an active member of this space.")
    claimed_by_name = serializers.CharField(max_length=80, allow_blank=True, required=False, trim_whitespace=True)


class LostFoundDisposeSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=200, allow_blank=True, required=False, trim_whitespace=True)


class LostFoundClaimRequestSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=200, allow_blank=True, required=False, trim_whitespace=True)


class LostFoundStaffItemSerializer(serializers.ModelSerializer):
    claim_requested_by_name = serializers.SerializerMethodField()
    claimed_by_label = serializers.SerializerMethodField()
    claim_pending = serializers.SerializerMethodField(
        help_text="Somebody has asked for the item, also when the claimant is outside the reader's unit and unnamed.")

    class Meta:
        model = LostFoundItem
        fields = ("id", "description", "details", "found_on", "found_location", "status", "claim_requested_by",
                  "claim_requested_by_name", "claim_requested_at", "claim_note", "claim_pending", "claimed_by", "claimed_by_label",
                  "claimed_at", "disposed_at", "disposal_note", "created_at")
        read_only_fields = fields

    def to_representation(self, obj):
        data = super().to_representation(obj)
        visible = self.context.get("visible_claimants")
        if visible is not None:
            if obj.claim_requested_by_id not in visible:
                data.update(claim_requested_by=None, claim_requested_by_name="", claim_requested_at=None, claim_note="")
            if obj.claimed_by_id not in visible:
                data.update(claimed_by=None, claimed_by_label="")
        return data

    def get_claim_pending(self, obj) -> bool:
        return obj.claim_requested_by_id is not None

    def get_claim_requested_by_name(self, obj) -> str:
        user = obj.claim_requested_by
        return (user.get_full_name() or user.email) if user else ""

    def get_claimed_by_label(self, obj) -> str:
        user = obj.claimed_by
        return (user.get_full_name() or user.email) if user else obj.claimed_by_name


class LostFoundMemberItemSerializer(serializers.ModelSerializer):
    """Never `details`: they are what a claimant must know unprompted (screens-07 F8, decision 2206)."""
    my_claim_pending = serializers.SerializerMethodField()
    claim_pending = serializers.SerializerMethodField()

    class Meta:
        model = LostFoundItem
        fields = ("id", "description", "found_on", "found_location", "claim_pending", "my_claim_pending")
        read_only_fields = fields

    def get_my_claim_pending(self, obj) -> bool:
        return obj.claim_requested_by_id == self.context["user_id"]

    def get_claim_pending(self, obj) -> bool:
        return obj.claim_requested_by_id is not None


class LostFoundStaffItemListSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = LostFoundStaffItemSerializer(many=True)


class LostFoundMemberItemListSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = LostFoundMemberItemSerializer(many=True)


def _space(request, makerspace_id):
    return staff_space(request.user, makerspace_id, FEATURE_KEY)


def _row(item, request):
    visible = allowed_user_ids(request.user, item.makerspace_id, rbac.Action.MANAGE_MEMBERS)
    return LostFoundStaffItemSerializer(item, context={"visible_claimants": visible}).data


class StaffItemListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Lost and found items",
                   description="Newest first, paginated (24 a page; `page`, `page_size` up to 100). Defaults to the "
                               "items still waiting (`status=found`); `status=claimed|disposed` filters and "
                               "`status=all` returns every status. `count` is the true total.",
                   parameters=[OpenApiParameter("status", str, required=False),
                               OpenApiParameter("page", int, required=False),
                               OpenApiParameter("page_size", int, required=False)],
                   responses={200: LostFoundStaffItemListSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id):
        space = _space(request, makerspace_id)
        rows = (LostFoundItem.objects.filter(makerspace=space).select_related("claim_requested_by", "claimed_by")
                .order_by("-created_at", "-pk"))
        wanted = request.query_params.get("status") or LostFoundItem.Status.FOUND
        if wanted in LostFoundItem.Status.values:
            rows = rows.filter(status=wanted)
        visible = allowed_user_ids(request.user, space.pk, rbac.Action.MANAGE_MEMBERS)
        return paged_response(self, request, rows, LostFoundStaffItemSerializer, visible_claimants=visible)

    @extend_schema(tags=[TAG], summary="Log a found item", request=LostFoundItemWriteSerializer,
                   responses={201: LostFoundStaffItemSerializer, **errors(400, 401, 403, 404, 423)})
    def post(self, request, makerspace_id):
        space = _space(request, makerspace_id)
        data = LostFoundItemWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = {"found_on": local_now(space).date(), **data.validated_data}
        return Response(_row(services.log_item(request.user, space.pk, values), request), status=201)


class StaffItemDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Edit a found item", request=LostFoundItemPatchSerializer,
                   responses={200: LostFoundStaffItemSerializer, **errors(400, 401, 403, 404, 423)})
    def patch(self, request, makerspace_id, pk):
        space = _space(request, makerspace_id)
        data = LostFoundItemPatchSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        return Response(_row(services.update_item(request.user, space.pk, pk, data.validated_data), request))


class StaffItemClaimView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Hand an item over", request=LostFoundHandOverSerializer,
                   description="To a member of this space (`claimed_by`, defaulting to the member who asked) or "
                               "to a named visitor (`claimed_by_name`).",
                   responses={200: LostFoundStaffItemSerializer, **errors(400, 401, 403, 404, 423)})
    def post(self, request, makerspace_id, pk):
        space = _space(request, makerspace_id)
        data = LostFoundHandOverSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        item = services.hand_over(request.user, space.pk, pk, member_user_id=data.validated_data.get("claimed_by"),
                                  name=data.validated_data.get("claimed_by_name", ""))
        return Response(_row(item, request))


class StaffItemDisposeView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Dispose of an unclaimed item", request=LostFoundDisposeSerializer,
                   responses={200: LostFoundStaffItemSerializer, **errors(400, 401, 403, 404, 423)})
    def post(self, request, makerspace_id, pk):
        space = _space(request, makerspace_id)
        data = LostFoundDisposeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(_row(services.dispose(request.user, space.pk, pk, note=data.validated_data.get("note", "")), request))


class StaffItemDeclineClaimView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Decline a claim request", request=None,
                   description="Clears the member's pending claim so the item is open to the next claimant. "
                               "The item stays listed as found; the decision is audited.",
                   responses={200: LostFoundStaffItemSerializer, **errors(400, 401, 403, 404, 423)})
    def post(self, request, makerspace_id, pk):
        space = _space(request, makerspace_id)
        return Response(_row(services.decline_claim(request.user, space.pk, pk), request))


def _member_space(request, makerspace_id):
    from django.http import Http404
    membership = active_membership(request.user, makerspace_id)
    if membership is None:
        raise Http404
    return services.require_board(membership.makerspace)


class MemberItemListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[TAG], summary="Items waiting to be claimed", request=None,
                   description="Paginated, 24 a page (`page`, `page_size` up to 100) with the true `count`.",
                   parameters=[OpenApiParameter("page", int, required=False),
                               OpenApiParameter("page_size", int, required=False)],
                   responses={200: LostFoundMemberItemListSerializer, **errors(401, 404)})
    def get(self, request, makerspace_id):
        space = _member_space(request, makerspace_id)
        rows = services.unclaimed_items(space).order_by("-found_on", "-pk")
        return paged_response(self, request, rows, LostFoundMemberItemSerializer, user_id=request.user.pk)


class MemberItemClaimView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[TAG], summary="Say an item is mine", request=LostFoundClaimRequestSerializer,
                   description="Raises a claim request for staff to check; the item stays listed until staff "
                               "hand it over.",
                   responses={200: LostFoundMemberItemSerializer, **errors(400, 401, 404, 423)})
    def post(self, request, makerspace_id, pk):
        space = _member_space(request, makerspace_id)
        data = LostFoundClaimRequestSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        item = services.request_claim(request.user, space, pk, note=data.validated_data.get("note", ""))
        return Response(LostFoundMemberItemSerializer(item, context={"user_id": request.user.pk}).data)
