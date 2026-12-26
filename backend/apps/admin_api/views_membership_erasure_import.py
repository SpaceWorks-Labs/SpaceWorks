"""Staff routes for erasure requests (X29) and the member import (G18, #128 C-13).

`manage_members` in the space; each route 404s when its switch is off. The import reads
the uploaded file on the server (CSV, TSV or .xlsx, #123) or, under
`membership.import_sheets` (L13), a public Google Sheet's CSV export; the preview is a
dry run that writes nothing, the apply writes the whole file in one transaction.
"""
from django.db.models import Case, When
from django.utils.translation import gettext
import json

from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.exceptions import ParseError, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api import bulk_import_members as planner
from apps.admin_api import import_sources
from apps.admin_api.bulk_import_members_apply import apply_members
from apps.admin_api.bulk_import_members_terms import add_terms
from apps.admin_api.bulk_import_members_units import in_scope_imports, resolve_import_unit
from apps.admin_api.list_options import PAGE_PARAMETER, page_schema, paginated_response
from apps.admin_api.bulk_import_parsers import (
    MAX_IMPORT_ROWS, MAX_IMPORT_UPLOAD_BYTES, InvalidImportEncoding, rows_from_upload,
)
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.serializers_membership_l4 import (
    ErasureBlockedSerializer, ErasureDecisionInputSerializer, ImportedMemberSerializer, StaffErasureSerializer,
)
from apps.admin_api.views_membership_l4_common import scoped_row, staff_space
from apps.admin_api.views_roles import ERRORS
from apps.makerspaces import membership_erasure
from apps.makerspaces.erasure_origins import recorded_origins
from apps.makerspaces.member_unit_scope import narrow_by_unit_lookup
from apps.makerspaces.models import ImportedMember, MembershipErasureRequest

TAGS = ["Admin memberships"]
_PREVIEW = inline_serializer("MemberImportPreview", {
    "headers": serializers.ListField(child=serializers.CharField()), "mapping": serializers.DictField(),
    "suggested_mapping": serializers.DictField(), "counts": serializers.DictField(),
    "rows": serializers.ListField(child=serializers.DictField()), "total_rows": serializers.IntegerField(),
    "clears": serializers.ListField(child=serializers.DictField()),
    "source": serializers.CharField(required=False), "sheet_sha256": serializers.CharField(required=False)})
_RESULT = inline_serializer("MemberImportResult", {
    "batch_id": serializers.IntegerField(), "counts": serializers.DictField(),
    "rows": serializers.ListField(child=serializers.DictField())})


class MemberImportUploadSerializer(import_sources.ImportSourceSerializer):
    file = serializers.FileField(required=False, help_text="With source `file` (the default): CSV, TSV or .xlsx.", max_length=255)
    # JSON objects in multipart form fields: {field: column} and the staff row choices.
    mapping = serializers.CharField(required=False, allow_blank=True, max_length=100000)
    record_only_rows = serializers.CharField(required=False, allow_blank=True, max_length=100000)
    skip_rows = serializers.CharField(required=False, allow_blank=True, max_length=100000)
    # Parity O-B1: land every row in this unit; `verify` holds them for the unit lead to approve first.
    unit_id = serializers.IntegerField(required=False, min_value=1, max_value=9223372036854775807)
    verify = serializers.BooleanField(required=False, default=False)


def _json(raw, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise ValidationError({"detail": gettext("Mapping and row choices must be JSON.")}) from exc


def _read(request, space):
    data = MemberImportUploadSerializer(data=request.data)
    data.is_valid(raise_exception=True)
    sheet = import_sources.read_source(data.validated_data, space, import_sources.MEMBER_SHEETS,
                                       max_bytes=MAX_IMPORT_UPLOAD_BYTES, max_rows=MAX_IMPORT_ROWS)
    upload = sheet.as_upload() if sheet else data.validated_data["file"]
    try:
        rows = rows_from_upload(upload)
    except InvalidImportEncoding as exc:
        raise ParseError(str(exc), code="invalid_file_encoding") from exc
    except ValueError as exc:
        raise ValidationError({"file": str(exc) or gettext("The file could not be read.")}) from exc
    headers = list(rows[0].keys()) if rows else []
    mapping = _json(data.validated_data.get("mapping"), None) or planner.suggest_mapping(headers)
    if not isinstance(mapping, dict) or "email" not in mapping:
        raise ValidationError({"mapping": gettext("Choose which column holds the email address.")})
    return upload, rows, headers, mapping, data.validated_data, sheet


class MemberImportPreviewView(APIView):
    permission_classes = [IsActiveStaff]
    parser_classes = [MultiPartParser]

    @extend_schema(tags=TAGS, summary="Preview a member import (dry run)",
                   description="Maps columns (a mapping is suggested), normalises rows and reports what would "
                               "be created, updated or skipped and why. Writes nothing. CSV, TSV or .xlsx, "
                               "parsed on the server, or a public Google Sheet (`source=google_sheet`, `url`; "
                               "the response then carries `source` and `sheet_sha256`). "
                               "`clears` names every stored value an empty cell would erase; a column the file lacks keeps "
                               "its value. `rows[].term` holds the dates accepting will open. "
                               "Unsupported file encodings return 400 `invalid_file_encoding`.",
                   request={"multipart/form-data": MemberImportUploadSerializer},
                   responses={200: _PREVIEW, **ERRORS, **import_sources.SHEET_ERRORS})
    def post(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, "import")
        _upload, rows, headers, mapping, data, sheet = _read(request, space)
        # The same unit rule as apply, so a limited importer is told before reading a whole dry run.
        resolve_import_unit(request.user, space, data.get("unit_id"), bool(data.get("verify")))
        existing = planner.existing_state(space, request.user)
        planned = planner.plan_rows(space, rows, mapping, existing=existing)
        add_terms(space, planned, rows, mapping, existing)
        return Response({**planner.preview_payload(headers, mapping, planned),
                         **(sheet.response_fields() if sheet else {})})


class MemberImportApplyView(APIView):
    permission_classes = [IsActiveStaff]
    parser_classes = [MultiPartParser]

    @extend_schema(tags=TAGS, summary="Apply a member import",
                   description="Creates pending memberships. Each is emailed an invitation unless marked "
                               "record only; nothing links to an account until the person signs in with "
                               "that verified email and accepts. Audited as membership.imported. A Google "
                               "Sheet source is fetched again and refused with `sheet_changed` if it no "
                               "longer matches the preview's `sheet_sha256`. Unsupported file encodings "
                               "return 400 `invalid_file_encoding`.",
                   request={"multipart/form-data": MemberImportUploadSerializer},
                   responses={200: _RESULT, **ERRORS, **import_sources.SHEET_ERRORS})
    def post(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, "import")
        upload, rows, _headers, mapping, data, sheet = _read(request, space)
        batch, results = apply_members(
            request.user, space, rows, mapping,
            record_only_rows=_json(data.get("record_only_rows"), []), skip_rows=_json(data.get("skip_rows"), []),
            file_name="Google Sheet" if sheet else getattr(upload, "name", ""),
            file_kind="xlsx" if upload.name.lower().endswith(".xlsx") else "csv", source=import_sources.source_of(sheet),
            unit_id=data.get("unit_id"), verify=bool(data.get("verify")))
        return Response({"batch_id": batch.pk, "counts": batch.counts, "rows": results})


class ImportedMemberListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(operation_id="api_v1_admin_makerspaces_members_imported_list",
                   tags=TAGS, summary="Imported members waiting to accept, and record-only rows",
                   description="24 rows a page. A unit-limited actor sees only rows in their own units.",
                   parameters=[PAGE_PARAMETER],
                   responses={200: page_schema("PaginatedImportedMemberList", ImportedMemberSerializer), **ERRORS})
    def get(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, "import")
        rows = ImportedMember.objects.filter(makerspace=space).exclude(status=ImportedMember.Status.CANCELLED)
        rows = in_scope_imports(request.user, space, rows).select_related("plan").order_by("-created_at", "-pk")
        return paginated_response(request, self, rows, lambda page: ImportedMemberSerializer(
            page, many=True, context={"request": request}).data)


class ErasureQueueView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(operation_id="api_v1_admin_makerspaces_erasure_requests_list",
                   tags=TAGS, summary="Erasure requests in this space",
                   description="24 rows a page, undecided requests first. `blockers` lists what is still open here "
                               "(loans, money, bookings, jobs); an approval waits until it is empty.", parameters=[PAGE_PARAMETER],
                   responses={200: page_schema("PaginatedStaffErasureList", StaffErasureSerializer), **ERRORS})
    def get(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, "erasure")
        rows = MembershipErasureRequest.objects.filter(makerspace=space).select_related("membership__user", "holder")
        rows = narrow_by_unit_lookup(rows, request.user, space.pk, "membership__unit_assignment__unit__path",
                                     rbac.Action.MANAGE_MEMBERS)
        rows = rows.order_by(Case(When(status=MembershipErasureRequest.Status.REQUESTED, then=0), default=1),
                             "-created_at", "-pk")
        return paginated_response(request, self, rows, lambda page: StaffErasureSerializer(
            page, many=True, context={"request": request,
                                  "blockers": membership_erasure.blockers_for(page, space.pk),
                                  "origins": recorded_origins(page, space.pk, request.user)}).data)


class ErasureDecisionView(APIView):
    permission_classes = [IsActiveStaff]
    decision = "approve"

    @extend_schema(tags=TAGS, summary="Decide an erasure request",
                   description="Approve: this space's membership data is anonymised and the membership ends; "
                               "money rows and the audit log are kept; the account is never deleted. Reject: "
                               "a note for the member is required. The member is told. Audited. An approval "
                               "answers 409 `erasure_blocked` while the member has tools out, money owed or "
                               "other open work at this space.",
                   request=ErasureDecisionInputSerializer,
                   responses={200: StaffErasureSerializer, 400: OpenApiResponse(description="Already decided."),
                              409: OpenApiResponse(response=ErasureBlockedSerializer, description="erasure_blocked"),
                              **ERRORS})
    def post(self, request, pk):
        row = scoped_row(request.user, MembershipErasureRequest.objects.all(), pk, "erasure")
        data = ErasureDecisionInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        decide = membership_erasure.approve if self.decision == "approve" else membership_erasure.reject
        row = decide(request.user, row, data.validated_data["note"])
        return Response(StaffErasureSerializer(row, context={"request": request}).data)
