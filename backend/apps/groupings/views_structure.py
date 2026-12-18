"""Decision 960 (item 4): dimensions and their values (staff routes).

* `GET/POST admin/makerspaces/<id>/grouping-dimensions` -- list (view_member_units) / create (manage_member_units).
* `PATCH .../grouping-dimensions/<pk>`, `POST .../archive`, `POST .../restore`.
* `POST .../grouping-dimensions/<pk>/values`; `PATCH .../grouping-values/<pk>`, `POST .../archive`, `POST .../restore`.

Every route 404s when `membership.groupings` is off or across tenants. Structure writes are space-wide: a scoped
caller gets the typed 403 `unit_scope_forbids`.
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
from apps.groupings import scope, services
from apps.groupings.models import GroupingDimension, GroupingValue
from apps.groupings.serializers import (
    DimensionCreateSerializer, DimensionUpdateSerializer, GroupingDimensionListSerializer,
    GroupingDimensionSerializer, GroupingValueSerializer, ValueCreateSerializer, ValueUpdateSerializer,
)
from apps.makerspaces import member_unit_scope as unit_scope

TAG = "Admin groupings"
VIEW, MANAGE = rbac.Action.VIEW_MEMBER_UNITS, rbac.Action.MANAGE_MEMBER_UNITS


def value_dict(value):
    return {"id": value.pk, "dimension_id": value.dimension_id, "parent_id": value.parent_id, "name": value.name,
            "slug": value.slug, "path": value.path, "sort_order": value.sort_order,
            "archived": value.archived_at is not None}


def dimension_dict(dimension, values=None):
    rows = values if values is not None else GroupingValue.objects.filter(dimension=dimension)
    return {"id": dimension.pk, "name": dimension.name, "slug": dimension.slug, "kind": dimension.kind,
            "ask_on_join": dimension.ask_on_join, "required_on_join": dimension.required_on_join,
            "sort_order": dimension.sort_order, "archived": dimension.archived_at is not None,
            "values": [value_dict(row) for row in rows]}


def _manage_space(request, makerspace_id):
    space = staff_space(request.user, makerspace_id, "groupings", MANAGE)
    unit_scope.require_space_wide(request.user, space.pk, MANAGE)
    return space


def _dimension(space, pk):
    return get_object_or_404(GroupingDimension, pk=pk, makerspace=space)


def _value(space, pk):
    return get_object_or_404(GroupingValue.objects.select_related("dimension"), pk=pk, makerspace=space)


class GroupingDimensionListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="List grouping dimensions with their values",
                   description="Requires view_member_units and membership.groupings. Archived rows only with "
                               "`archived=1`. A grouping-scoped caller sees only the values inside their scope "
                               "for the dimensions they are confined in.",
                   parameters=[OpenApiParameter("archived", int, required=False)],
                   responses={200: GroupingDimensionListSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, "groupings", VIEW)
        with_archived = request.query_params.get("archived") == "1"
        rules = scope.rules_for(request.user, space.pk, VIEW) or {}
        dimensions = GroupingDimension.objects.filter(makerspace=space)
        if not with_archived:
            dimensions = dimensions.filter(archived_at__isnull=True)
        out = []
        for dimension in dimensions:
            values = GroupingValue.objects.filter(dimension=dimension)
            if not with_archived:
                values = values.filter(archived_at__isnull=True)
            if dimension.pk in rules:
                values = [v for v in values if any(p and v.path and (v.path.startswith(p) or p.startswith(v.path))
                                                   for p in rules[dimension.pk])]
            out.append(dimension_dict(dimension, values))
        return Response({"dimensions": out, "scoped_dimension_ids": sorted(rules)})

    @extend_schema(tags=[TAG], summary="Create a grouping dimension",
                   description="Requires manage_member_units. At most 12 live dimensions per space.",
                   request=DimensionCreateSerializer, responses={201: GroupingDimensionSerializer, **ERRORS})
    def post(self, request, makerspace_id):
        space = _manage_space(request, makerspace_id)
        data = DimensionCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(dimension_dict(services.create_dimension(request.user, space, **data.validated_data)),
                        status=status.HTTP_201_CREATED)


class GroupingDimensionDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Edit a grouping dimension", request=DimensionUpdateSerializer,
                   responses={200: GroupingDimensionSerializer, **ERRORS})
    def patch(self, request, makerspace_id, pk):
        space = _manage_space(request, makerspace_id)
        data = DimensionUpdateSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        return Response(dimension_dict(services.update_dimension(
            request.user, _dimension(space, pk), dict(data.validated_data))))


class GroupingDimensionArchiveView(APIView):
    permission_classes = [IsActiveStaff]
    archive = True

    @extend_schema(tags=[TAG], summary="Archive a grouping dimension",
                   description="Archived, never deleted: members keep their values, the join form stops asking.",
                   request=None, responses={200: GroupingDimensionSerializer, **ERRORS})
    def post(self, request, makerspace_id, pk):
        space = _manage_space(request, makerspace_id)
        return Response(dimension_dict(services.set_dimension_archived(
            request.user, _dimension(space, pk), self.archive)))


class GroupingDimensionRestoreView(GroupingDimensionArchiveView):
    archive = False

    @extend_schema(tags=[TAG], summary="Restore an archived grouping dimension", request=None,
                   responses={200: GroupingDimensionSerializer, **ERRORS})
    def post(self, request, makerspace_id, pk):
        return super().post(request, makerspace_id, pk)


class GroupingValueCreateView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Add a value to a dimension",
                   description="A tree dimension may nest values (`parent_id`, up to four levels).",
                   request=ValueCreateSerializer, responses={201: GroupingValueSerializer, **ERRORS})
    def post(self, request, makerspace_id, pk):
        space = _manage_space(request, makerspace_id)
        data = ValueCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        value = services.create_value(request.user, _dimension(space, pk), **data.validated_data)
        return Response(value_dict(value), status=status.HTTP_201_CREATED)


class GroupingValueDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Edit a grouping value", request=ValueUpdateSerializer,
                   responses={200: GroupingValueSerializer, **ERRORS})
    def patch(self, request, makerspace_id, pk):
        space = _manage_space(request, makerspace_id)
        data = ValueUpdateSerializer(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        return Response(value_dict(services.update_value(request.user, _value(space, pk), dict(data.validated_data))))


class GroupingValueArchiveView(APIView):
    permission_classes = [IsActiveStaff]
    archive = True

    @extend_schema(tags=[TAG], summary="Archive a grouping value",
                   description="Archived, never deleted. Refused while it has live child values.",
                   request=None, responses={200: GroupingValueSerializer, **ERRORS})
    def post(self, request, makerspace_id, pk):
        space = _manage_space(request, makerspace_id)
        return Response(value_dict(services.set_value_archived(request.user, _value(space, pk), self.archive)))


class GroupingValueRestoreView(GroupingValueArchiveView):
    archive = False

    @extend_schema(tags=[TAG], summary="Restore an archived grouping value", request=None,
                   responses={200: GroupingValueSerializer, **ERRORS})
    def post(self, request, makerspace_id, pk):
        return super().post(request, makerspace_id, pk)
