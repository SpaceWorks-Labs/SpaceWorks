from django.utils.translation import gettext
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, IsActiveSuperAdmin, gate_local_action
from apps.makerspaces.guards import require_module
from apps.makerspaces.models import Makerspace
from apps.openapi_errors import errors
from apps.operations.ledger_audit import record_ledger_download
from apps.operations import ledger
from apps.operations.report_exports import _csv_response, _xlsx_response
from apps.operations.report_exports_provenance import (
    LEDGER_REPORT_KEY,
    LEDGER_REPORT_VERSION,
    actor_label,
    build_provenance,
    export_filters,
)
from apps.operations.serializers import EmptySerializer, LedgerResponseSerializer
from apps.operations.views_report_helpers import refuse_handout_only
from apps.operations.views_reports import (
    _page_params,
    _require_superadmin,
)

LEDGER_PARAMETERS = [
    OpenApiParameter("page", OpenApiTypes.INT, OpenApiParameter.QUERY),
    OpenApiParameter("page_size", OpenApiTypes.INT, OpenApiParameter.QUERY),
    OpenApiParameter("search", OpenApiTypes.STR, OpenApiParameter.QUERY),
    OpenApiParameter(
        "source",
        OpenApiTypes.STR,
        OpenApiParameter.QUERY,
        enum=["reviewed", "self_checkout", "direct"],
    ),
    OpenApiParameter("overdue", OpenApiTypes.BOOL, OpenApiParameter.QUERY),
    OpenApiParameter("due", OpenApiTypes.STR, OpenApiParameter.QUERY, enum=["today", "soon"]),
    OpenApiParameter(
        "sort",
        OpenApiTypes.STR,
        OpenApiParameter.QUERY,
        enum=[
            "item_name",
            "-item_name",
            "holder",
            "-holder",
            "quantity",
            "-quantity",
            "since",
            "-since",
            "due",
            "-due",
            "source",
            "-source",
            "makerspace_id",
            "-makerspace_id",
        ],
    ),
]

LEDGER_EXPORT_PARAMETERS = [
    *[parameter for parameter in LEDGER_PARAMETERS if parameter.name not in {"page", "page_size"}],
    OpenApiParameter("format", OpenApiTypes.STR, OpenApiParameter.QUERY, enum=["csv", "xlsx"]),
]

AGGREGATE_LEDGER_PARAMETERS = [
    *LEDGER_PARAMETERS,
    OpenApiParameter("makerspace", OpenApiTypes.INT, OpenApiParameter.QUERY),
    OpenApiParameter("makerspace_id", OpenApiTypes.INT, OpenApiParameter.QUERY, description="Alias for makerspace."),
]

AGGREGATE_LEDGER_EXPORT_PARAMETERS = [
    *LEDGER_EXPORT_PARAMETERS,
    *[parameter for parameter in AGGREGATE_LEDGER_PARAMETERS if parameter.name in {"makerspace", "makerspace_id"}],
]


def _gate_ledger(actor, makerspace_id, module_gate):
    """Check the module after concealment and before a local permission refusal (593/673/733)."""
    makerspace = gate_local_action(actor, rbac.Action.VIEW_INVENTORY, Makerspace.objects.all(), field="pk",
                                   pk=makerspace_id, before=module_gate)
    return module_gate(makerspace)


class LedgerView(APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = LedgerResponseSerializer

    @extend_schema(
        tags=["Ledger"],
        summary="List outstanding inventory loans",
        request=None,
        parameters=LEDGER_PARAMETERS,
        responses={200: LedgerResponseSerializer},
    )
    def get(self, request, makerspace_id, *args, **kwargs):
        makerspace = _gate_ledger(request.user, makerspace_id,
                                 lambda space: require_module(space, "public_inventory"))
        refuse_handout_only(request.user, makerspace)
        return Response(_ledger_payload(makerspace.id, request))


class AggregateLedgerView(APIView):
    permission_classes = [IsActiveSuperAdmin]
    serializer_class = LedgerResponseSerializer

    @extend_schema(
        tags=["Ledger"],
        summary="List outstanding inventory loans across all makerspaces",
        request=None,
        parameters=AGGREGATE_LEDGER_PARAMETERS,
        responses={200: LedgerResponseSerializer, **errors(400, 401, 403, 404)},
    )
    def get(self, request, *args, **kwargs):
        _require_superadmin(request.user)
        return Response(_ledger_payload(_aggregate_ledger_makerspace_id(request), request))


class LedgerExportView(APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = EmptySerializer

    @extend_schema(
        tags=["Ledger"],
        summary="Export outstanding inventory loans",
        request=None,
        parameters=LEDGER_EXPORT_PARAMETERS,
        responses={
            (200, "text/csv"): OpenApiTypes.STR,
            (200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"): OpenApiTypes.BINARY,
        },
    )
    def get(self, request, makerspace_id, *args, **kwargs):
        makerspace = _gate_ledger(request.user, makerspace_id,
                                 lambda space: require_module(space, "public_inventory"))
        refuse_handout_only(request.user, makerspace)
        return _ledger_export_response(makerspace.id, request, f"ledger-{makerspace.slug}",
                                       timezone_name=makerspace.timezone)


class AggregateLedgerExportView(APIView):
    permission_classes = [IsActiveSuperAdmin]
    serializer_class = EmptySerializer

    @extend_schema(
        tags=["Ledger"],
        summary="Export outstanding inventory loans across all makerspaces",
        request=None,
        parameters=AGGREGATE_LEDGER_EXPORT_PARAMETERS,
        responses={
            (200, "text/csv"): OpenApiTypes.STR,
            (200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"): OpenApiTypes.BINARY,
            **errors(400, 401, 403, 404),
        },
    )
    def get(self, request, *args, **kwargs):
        _require_superadmin(request.user)
        return _ledger_export_response(
            _aggregate_ledger_makerspace_id(request),
            request,
            "ledger-all",
        )


def _ledger_payload(makerspace_id, request):
    page, page_size = _page_params(request)
    payload = ledger.ledger_page(
        makerspace_id,
        page=page,
        page_size=page_size,
        filters=_ledger_filters(request),
        viewer=request.user,
    )
    payload.update(_pagination_links(request, page, page_size, payload["count"]))
    serializer = LedgerResponseSerializer(payload)
    return serializer.data


def _ledger_export_response(makerspace_id, request, filename_base, *, timezone_name=None):
    fmt = _export_format(request)
    filters = _ledger_filters(request)
    rows = ledger.ledger_export_rows(makerspace_id, filters=filters, viewer=request.user)
    provenance = build_provenance(
        LEDGER_REPORT_KEY, version=LEDGER_REPORT_VERSION, makerspace_id=makerspace_id,
        generated_by=actor_label(request.user), filters=export_filters(extra=filters),
        timezone_name=timezone_name,
    )
    # Like every report download (decision 2219). The all-spaces file is recorded in each space it holds.
    space_column = rows[0].index("makerspace_id")
    record_ledger_download(request.user, [makerspace_id] if makerspace_id is not None
                           else sorted({row[space_column] for row in rows[1:]}), fmt, provenance)
    if fmt == "xlsx":
        return _xlsx_response(rows, f"{filename_base}.xlsx", provenance=provenance)
    return _csv_response(rows, f"{filename_base}.csv", provenance=provenance)


def _ledger_filters(request):
    search = (request.query_params.get("search") or "").strip()
    if len(search) > 200:
        raise ValidationError({"search": gettext("Search must be 200 characters or fewer.")})

    raw_source = (request.query_params.get("source") or "").strip()
    source = None
    if raw_source:
        source = ledger.normalize_source(raw_source)
        if source is None:
            raise ValidationError({"source": gettext("Use reviewed, self_checkout, or direct.")})

    raw_sort = (request.query_params.get("sort") or "").strip()
    sort = None
    if raw_sort:
        sort = ledger.normalize_sort(raw_sort)
        if sort is None:
            raise ValidationError({"sort": gettext("Use a supported ledger sort field.")})

    return {
        "search": search,
        "source": source,
        "overdue": _bool_param(request, "overdue"),
        "due": _due_param(request),
        "sort": sort,
    }


def _aggregate_ledger_makerspace_id(request):
    raw = (request.query_params.get("makerspace") or "").strip()
    alias = (request.query_params.get("makerspace_id") or "").strip()
    if raw and alias and raw != alias:
        raise ValidationError({"detail": gettext("Supply matching makerspace filters."),
                               "code": "makerspace_filter_conflict"})
    raw = raw or alias
    if not raw:
        return None
    try:
        makerspace_id = int(raw)
    except ValueError as exc:
        raise ValidationError({"makerspace": gettext("Enter a makerspace id.")}) from exc
    if not 1 <= makerspace_id <= 9223372036854775807:
        raise ValidationError({"makerspace": gettext("Enter a makerspace id.")})
    excluded = rbac.archived_makerspace_ids()
    queryset = Makerspace.objects.all()
    if excluded:
        queryset = queryset.exclude(pk__in=excluded)
    makerspace = queryset.filter(pk=makerspace_id).first()
    if makerspace is None:
        raise ValidationError({"makerspace": gettext("Makerspace is not available.")})
    # Decision 254: a space whose Inventory switch is off has no inventory ledger, however it is asked for.
    require_module(makerspace, "public_inventory")
    return makerspace_id


def _due_param(request):
    raw = (request.query_params.get("due") or "").strip().lower()
    if raw and raw not in {"today", "soon"}:
        raise ValidationError({"due": gettext("Use today or soon.")})
    return raw or None


def _bool_param(request, name):
    raw = (request.query_params.get(name) or "").strip().lower()
    if not raw:
        return None
    if raw in {"1", "true", "yes"}:
        return True
    if raw in {"0", "false", "no"}:
        return False
    raise ValidationError({name: gettext("Use true or false.")})


def _pagination_links(request, page, page_size, count):
    next_url = None
    previous_url = None
    if page * page_size < count:
        next_url = _page_url(request, page + 1)
    if page > 1:
        previous_url = _page_url(request, page - 1)
    return {"next": next_url, "previous": previous_url}


def _page_url(request, page):
    params = request.query_params.copy()
    params["page"] = page
    return request.build_absolute_uri(f"{request.path}?{params.urlencode()}")


def _export_format(request):
    fmt = (request.query_params.get("format") or "csv").strip().lower()
    if fmt not in {"csv", "xlsx"}:
        raise ValidationError({"format": gettext("Use csv or xlsx.")})
    return fmt


