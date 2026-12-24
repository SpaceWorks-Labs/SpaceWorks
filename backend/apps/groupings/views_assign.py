"""Decision 960 (item 4): who holds which value, and which values a staff member is confined to.

* `GET/PUT admin/makerspaces/<id>/memberships/<mid>/groupings` -- read / change a member's values (manage_members,
  narrowed by the caller's own unit and grouping scope: an out-of-scope member is 404, a value outside the caller's
  scope is the typed 400 `grouping_scope_forbids`).
* `GET/PUT admin/makerspaces/<id>/staff/<mid>/grouping-scope` -- confine a staff membership to values
  (manage_member_units, needs `membership.grouping_scoped_staff`; a scoped caller cannot change scopes).
"""
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.views_membership_l4_common import staff_space
from apps.admin_api.views_roles import ERRORS
from apps.groupings import assign
from apps.groupings.serializers import (
    MemberGroupingsSerializer, MemberGroupingsWriteSerializer, StaffScopeResultSerializer, StaffScopeSerializer,
)
from apps.groupings.views_structure import value_dict
from apps.makerspaces import member_unit_scope as unit_scope
from apps.makerspaces.models import MakerspaceMembership

TAG = "Admin groupings"
MEMBERS, MANAGE = rbac.Action.MANAGE_MEMBERS, rbac.Action.MANAGE_MEMBER_UNITS


def _member(request, makerspace_id, membership_id):
    space = staff_space(request.user, makerspace_id, "groupings", MEMBERS)
    membership = get_object_or_404(rbac.scope_by_action(
        request.user, MEMBERS, MakerspaceMembership.objects.filter(makerspace=space)), pk=membership_id)
    unit_scope.require_member_in_scope(request.user, membership, MEMBERS)
    return membership


def _payload(membership):
    return {"membership_id": membership.pk,
            "values": {str(dim): value_dict(value) for dim, value in assign.member_values(membership).items()}}


class MembershipGroupingsView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Read a member's grouping values",
                   description="Requires manage_members and membership.groupings; cross-tenant and out-of-scope "
                               "members are 404.",
                   responses={200: MemberGroupingsSerializer, **ERRORS})
    def get(self, request, makerspace_id, membership_id):
        return Response(_payload(_member(request, makerspace_id, membership_id)))

    @extend_schema(tags=[TAG], summary="Change a member's grouping values",
                   description="`{values: {dimension_id: value_id | null}}`. Archived values and dimensions take "
                               "no new members. Audited as membership.grouping_changed.",
                   request=MemberGroupingsWriteSerializer, responses={200: MemberGroupingsSerializer, **ERRORS})
    @transaction.atomic
    def put(self, request, makerspace_id, membership_id):
        membership = _member(request, makerspace_id, membership_id)
        data = MemberGroupingsWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        for dimension_id, value_id in data.validated_data["values"].items():
            assign.set_member_value(request.user, membership, dimension_id, value_id, action=MEMBERS)
        return Response(_payload(membership))


class StaffGroupingScopeView(APIView):
    permission_classes = [IsActiveStaff]

    def _staff(self, request, makerspace_id, membership_id):
        space = staff_space(request.user, makerspace_id, "grouping_scoped_staff", MANAGE)
        return get_object_or_404(rbac.scope_by_action(
            request.user, MANAGE, MakerspaceMembership.staff_tracks.filter(makerspace=space)), pk=membership_id)

    @extend_schema(tags=[TAG], summary="Read a staff member's grouping scope",
                   description="Requires manage_member_units and membership.grouping_scoped_staff.",
                   responses={200: StaffScopeResultSerializer, **ERRORS})
    def get(self, request, makerspace_id, membership_id):
        from apps.makerspaces.staff_limits import staff_row_in_scope
        staff = self._staff(request, makerspace_id, membership_id)
        if not staff_row_in_scope(request.user, staff, MANAGE):
            raise Http404
        return Response({"membership_id": staff.pk, "value_ids": assign.staff_scope_ids(staff)})

    @extend_schema(tags=[TAG], summary="Confine a staff member to grouping values",
                   description="Requires manage_member_units and membership.grouping_scoped_staff. Values of the "
                               "same dimension are ORed, different dimensions ANDed, and it is ANDed with any unit "
                               "scope. An empty list lifts the narrowing. Organization grants and superadmin are "
                               "never narrowed.",
                   request=StaffScopeSerializer, responses={200: StaffScopeResultSerializer, **ERRORS})
    def put(self, request, makerspace_id, membership_id):
        staff = self._staff(request, makerspace_id, membership_id)
        data = StaffScopeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        ids = assign.set_staff_scope(request.user, staff, data.validated_data["value_ids"])
        return Response({"membership_id": staff.pk, "value_ids": ids})
