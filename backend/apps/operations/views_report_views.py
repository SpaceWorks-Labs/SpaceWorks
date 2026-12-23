"""A saved report preference never confers authority on its owner or its reader."""

from django.utils.translation import gettext
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.list_options import StaffListPagination
from apps.admin_api.permissions import IsActiveStaff, active_user, require_action
from apps.audit import services as audit
from apps.makerspaces.guards import require_feature, require_module, require_module_locked
from apps.operations.models_saved_views import SavedView
from apps.operations.report_registry import REPORT_REGISTRY
from apps.operations.serializers_report_views import SavedReportViewListSerializer, SavedReportViewSerializer
from apps.operations.serializers_reports import ReportErrorSerializer
from apps.operations.views_report_helpers import _makerspace_for_catalog
from apps.operations.views_saved_views import check_owner_view_limit, validate_share

ERRORS = {code: ReportErrorSerializer for code in (400, 401, 403, 404, 423, 503)}


def space_for_views(actor, pk, *, lock=False):
    space = _makerspace_for_catalog(actor, pk)
    space = require_module_locked(space, "reports") if lock else require_module(space, "reports")
    require_feature(space, "reports.saved_views")
    return space


def authorize_view(actor, space, state):
    definition = REPORT_REGISTRY.get(state.get("report_key"))
    if definition is None:
        raise PermissionDenied(gettext("The saved report is unavailable."))
    from .report_subjects import require_report_action
    require_report_action(actor, definition, space.pk, state.get("filters", {}))
    from .report_sources import require_source
    for module in definition.required_modules:
        require_source(space, module)
    from .report_subjects import authorize
    authorize(actor, space, definition, state.get("filters", {}))
    return definition


def _may_save(actor, definition, space):
    from .report_subjects import report_action_allowed, subject_capable
    return report_action_allowed(
        actor, definition, space.pk,
        {"subject_kind": True} if subject_capable(definition) else None,
    )


def accessible_report_views(actor, space):
    keys = [key for key, definition in REPORT_REGISTRY.items()
            if definition.previewable and _may_save(actor, definition, space)]
    rows = SavedView.objects.none()
    from .report_types import definition_actions
    for action in {action for definition in REPORT_REGISTRY.values() for action in definition_actions(definition)}:
        rows = rows | rbac.scope_by_action(actor, action, SavedView.objects.all())
    return rows.filter(makerspace=space, entity="report", state__report_key__in=keys).filter(
        Q(owner=actor) | Q(shared=True),
    ).select_related("owner").order_by("name", "id")


def owner_authorized(row, space):
    try:
        authorize_view(row.owner, space, row.state)
    except (APIException, Http404):
        return False
    return active_user(row.owner)


def _reader_authorized(actor, space, state):
    try:
        authorize_view(actor, space, state)
    except (APIException, Http404):
        return False
    return True


class SavedReportViewListCreateView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Reports"], request=None, parameters=[OpenApiParameter("page", int)],
                   responses={200: SavedReportViewListSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        space = space_for_views(request.user, makerspace_id)
        # line-operations-02-r2 F2: the report keys the reader may open are filtered and paginated in
        # SQL; only the page's rows get the owner and subject re-checks, memoised per distinct state.
        pager = StaffListPagination()
        page = pager.paginate_queryset(accessible_report_views(request.user, space), request, view=self)
        owners, readers, rows = {}, {}, []
        for row in page:
            state = (row.state.get("report_key"), str(row.state.get("filters", {})))
            if (row.owner_id, *state) not in owners:
                owners[(row.owner_id, *state)] = owner_authorized(row, space)
            if state not in readers:
                readers[state] = _reader_authorized(request.user, space, row.state)
            if owners[(row.owner_id, *state)] and readers[state]:
                rows.append(row)
        return pager.get_paginated_response(SavedReportViewSerializer(rows, many=True).data)

    @extend_schema(tags=["Reports"], request=SavedReportViewSerializer, responses={201: SavedReportViewSerializer, **ERRORS})
    @transaction.atomic
    def post(self, request, makerspace_id):
        space = space_for_views(request.user, makerspace_id, lock=True)
        payload = SavedReportViewSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        authorize_view(request.user, space, payload.validated_data["state"])
        validate_share(request.user, space, payload.validated_data.get("shared", False))
        check_owner_view_limit(request.user, space)
        row = payload.save(makerspace=space, owner=request.user, entity="report")
        audit.record(request.user, "saved_view.created", makerspace=space, target=row)
        if row.shared:
            audit.record(request.user, "saved_view.shared", makerspace=space, target=row)
        return Response(SavedReportViewSerializer(row).data, status=201)


class SavedReportViewDetailView(APIView):
    permission_classes = [IsActiveStaff]

    def row(self, request, makerspace_id, pk, *, lock=False):
        # The module/capability gate answers before any row lookup, so a switched-off surface says
        # feature_disabled for a missing id exactly as it does for an existing one (and the tenant row
        # is locked before the view row, the same order every other writer takes).
        space = space_for_views(request.user, makerspace_id, lock=lock)
        rows = accessible_report_views(request.user, space)
        if lock:
            rows = rows.select_for_update(of=("self",))
        row = get_object_or_404(rows, pk=pk)
        authorize_view(request.user, space, row.state)
        if not owner_authorized(row, space):
            raise PermissionDenied(gettext("The view owner can no longer open this report."))
        return row, space

    @extend_schema(tags=["Reports"], request=None, responses={200: SavedReportViewSerializer, **ERRORS})
    def get(self, request, makerspace_id, pk):
        row, _space = self.row(request, makerspace_id, pk)
        return Response(SavedReportViewSerializer(row).data)

    @extend_schema(tags=["Reports"], request=SavedReportViewSerializer, responses={200: SavedReportViewSerializer, **ERRORS})
    @transaction.atomic
    def patch(self, request, makerspace_id, pk):
        row, space = self.row(request, makerspace_id, pk, lock=True)
        if row.owner_id != request.user.pk:
            raise PermissionDenied(gettext("Only the owner may edit this view."))
        payload = SavedReportViewSerializer(row, data=request.data, partial=True)
        payload.is_valid(raise_exception=True)
        authorize_view(request.user, space, payload.validated_data.get("state", row.state))
        validate_share(request.user, space, payload.validated_data.get("shared", row.shared))
        was_shared = row.shared
        payload.save()
        audit.record(request.user, "saved_view.updated", makerspace=space, target=row)
        if was_shared != row.shared:
            audit.record(request.user, "saved_view.shared" if row.shared else "saved_view.unshared", makerspace=space, target=row)
        return Response(SavedReportViewSerializer(row).data)

    @extend_schema(tags=["Reports"], request=None, responses={204: None, **ERRORS})
    @transaction.atomic
    def delete(self, request, makerspace_id, pk):
        row, space = self.row(request, makerspace_id, pk, lock=True)
        if row.owner_id != request.user.pk:
            raise PermissionDenied(gettext("Only the owner may delete this view."))
        audit.record(request.user, "saved_view.deleted", makerspace=space, target=row)
        row.delete()
        return Response(status=204)
