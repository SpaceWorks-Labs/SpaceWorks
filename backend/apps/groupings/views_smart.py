"""Decision 960 (item 4): smart groups (staff routes).

* `GET/POST admin/makerspaces/<id>/smart-groups` -- list / create (manage_members).
* `GET/PATCH admin/makerspaces/<id>/smart-groups/<pk>`; `POST .../archive`, `POST .../restore`.
* `GET admin/makerspaces/<id>/smart-groups/questions` -- the join-form questions a rule can match (manage_members).
* `GET admin/makerspaces/<id>/smart-groups/<pk>/preview` -- how many members match, within the caller's own scope.

A smart group is a saved filter, so any member manager may use one; it can never reveal a member outside the
caller's unit/grouping scope because every evaluation starts from the scoped member set.
"""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.views_membership_l4_common import staff_space
from apps.admin_api.views_roles import ERRORS
from apps.groupings import smart, smart_questions, smart_services
from apps.groupings.models import SmartGroup
from apps.makerspaces import member_unit_scope as unit_scope
from apps.groupings.serializers import (
    SmartGroupPatchSerializer, SmartGroupPreviewSerializer, SmartGroupSerializer, SmartGroupWriteSerializer,
    SmartQuestionSerializer,
)

TAG = "Admin groupings"
MEMBERS = rbac.Action.MANAGE_MEMBERS


def group_dict(group):
    return {"id": group.pk, "name": group.name, "description": group.description, "definition": group.definition,
            "archived": group.archived_at is not None, "created_at": group.created_at,
            "updated_at": group.updated_at}


def _write_space(request, makerspace_id):
    """A smart group is shared space configuration (renewal eligibility, reminder targeting): a scoped lead cannot write one."""
    space = staff_space(request.user, makerspace_id, "groupings", MEMBERS)
    unit_scope.require_space_wide(request.user, space.pk, MEMBERS)
    return space


def _group(space, pk):
    return get_object_or_404(SmartGroup, pk=pk, makerspace=space)


class SmartGroupListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="List smart groups",
                   description="Requires manage_members and membership.groupings. Archived only with `archived=1`.",
                   parameters=[OpenApiParameter("archived", int, required=False)],
                   responses={200: SmartGroupSerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, "groupings", MEMBERS)
        rows = SmartGroup.objects.filter(makerspace=space)
        if request.query_params.get("archived") != "1":
            rows = rows.filter(archived_at__isnull=True)
        return Response([group_dict(row) for row in rows])

    @extend_schema(tags=[TAG], summary="Create a smart group",
                   description="The condition tree is validated (400 `smart_group_invalid`): unknown fields, "
                               "oversized trees and ids from another makerspace are refused.",
                   request=SmartGroupWriteSerializer, responses={201: SmartGroupSerializer, **ERRORS})
    def post(self, request, makerspace_id):
        space = _write_space(request, makerspace_id)
        data = SmartGroupWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        group = smart_services.create_smart_group(request.user, space, **data.validated_data)
        return Response(group_dict(group), status=status.HTTP_201_CREATED)


class SmartQuestionListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="List the application questions a smart group can match",
                   description="Requires manage_members and membership.groupings. Id, wording and choices only; sensitive "
                               "questions are left out because no rule can match them. Empty while the form is off.",
                   responses={200: SmartQuestionSerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id):
        return Response(smart_questions.smart_questions(staff_space(request.user, makerspace_id, "groupings", MEMBERS)))


class SmartGroupDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Read a smart group", responses={200: SmartGroupSerializer, **ERRORS})
    def get(self, request, makerspace_id, pk):
        space = staff_space(request.user, makerspace_id, "groupings", MEMBERS)
        return Response(group_dict(_group(space, pk)))

    @extend_schema(tags=[TAG], summary="Edit a smart group", request=SmartGroupPatchSerializer,
                   responses={200: SmartGroupSerializer, **ERRORS})
    def patch(self, request, makerspace_id, pk):
        space = _write_space(request, makerspace_id)
        data = SmartGroupPatchSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        return Response(group_dict(smart_services.update_smart_group(
            request.user, _group(space, pk), dict(data.validated_data))))


class SmartGroupArchiveView(APIView):
    permission_classes = [IsActiveStaff]
    archive = True

    @extend_schema(tags=[TAG], summary="Archive a smart group", request=None,
                   responses={200: SmartGroupSerializer, **ERRORS})
    def post(self, request, makerspace_id, pk):
        space = _write_space(request, makerspace_id)
        return Response(group_dict(smart_services.set_smart_group_archived(
            request.user, _group(space, pk), self.archive)))


class SmartGroupRestoreView(SmartGroupArchiveView):
    archive = False

    @extend_schema(tags=[TAG], summary="Restore an archived smart group", request=None,
                   responses={200: SmartGroupSerializer, **ERRORS})
    def post(self, request, makerspace_id, pk):
        return super().post(request, makerspace_id, pk)


class SmartGroupPreviewView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Preview who a smart group matches",
                   description="Counts only members the caller may already see (unit and grouping scope applied).",
                   responses={200: SmartGroupPreviewSerializer, **ERRORS})
    def get(self, request, makerspace_id, pk):
        space = staff_space(request.user, makerspace_id, "groupings", MEMBERS)
        rows = smart.smart_group_queryset(_group(space, pk), space, actor=request.user, action=MEMBERS)
        ids = list(rows.order_by("pk").values_list("pk", flat=True)[:50])
        return Response({"count": rows.count(), "membership_ids": ids})
