from django.utils.translation import gettext
from apps.operations.durable_dispatch import dispatch
from django.db import IntegrityError
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, PolymorphicProxySerializer, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.exceptions import ParseError, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api import bulk_import
from apps.admin_api.bulk_import_parsers import InvalidImportEncoding
from apps.admin_api.models import BulkImportJob
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.admin_api.serializers_bulk import (
    BulkImportApplyRefusalSerializer,
    BulkImportApplyResultSerializer,
    BulkImportJobCreateSerializer,
    BulkImportJobSerializer,
    BulkImportPreviewResultSerializer,
    BulkImportPreviewSerializer,
)
from apps.admin_api.tasks import process_bulk_import_job
from apps.makerspaces.guards import require_module
from apps.makerspaces.models import Makerspace
from apps.openapi import BULK_IMPORT_ROWS_EXAMPLE
from apps.openapi_errors import errors


_ENCODING_ERROR = inline_serializer("BulkImportEncodingError", {
    "code": serializers.ChoiceField(choices=["invalid_file_encoding"]),
    "detail": serializers.CharField(),
})


def _rows_from_upload(uploaded_file):
    """Parse an uploaded import file, mapping bad-input parse errors to 400."""
    try:
        return bulk_import.rows_from_upload(uploaded_file)
    except InvalidImportEncoding as exc:
        raise ParseError(str(exc), code="invalid_file_encoding") from exc
    except ValueError as exc:
        raise ValidationError({"file": str(exc) or gettext("Uploaded file could not be parsed.")})


def _authorized_makerspace(request, makerspace_id):
    makerspace = get_object_or_404(Makerspace, pk=makerspace_id)
    require_module(makerspace, "bulk_import")
    require_action(request.user, rbac.Action.EDIT_INVENTORY, makerspace_id)
    return makerspace


class BulkImportPreviewView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Bulk import"],
        summary="Preview inventory bulk import",
        request=BulkImportPreviewSerializer,
        responses={200: OpenApiResponse(BulkImportPreviewResultSerializer, description="Import preview with row errors."),
                   400: OpenApiResponse(_ENCODING_ERROR, description="Unsupported file encoding."),
                   **errors(401, 403, 404, 409)},
        examples=[BULK_IMPORT_ROWS_EXAMPLE],
    )
    def post(self, request, makerspace_id, *args, **kwargs):
        makerspace = _authorized_makerspace(request, makerspace_id)
        serializer = BulkImportPreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rows = serializer.validated_data.get("rows")
        if rows is None:
            rows = _rows_from_upload(serializer.validated_data["file"])
        try:
            result = bulk_import.preview_import(
                makerspace,
                rows,
                serializer.validated_data.get("mapping") or {},
                actor=request.user,
            )
        except IntegrityError:
            return Response(
                {"detail": gettext("Import failed due to a data conflict; no changes were applied.")},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(result)


class BulkImportApplyView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Bulk import"],
        summary="Apply inventory bulk import",
        request=BulkImportPreviewSerializer,
        responses={200: OpenApiResponse(BulkImportApplyResultSerializer, description="Import application result."),
                   400: OpenApiResponse(PolymorphicProxySerializer(
                       component_name="BulkImportApplyError",
                       serializers=[_ENCODING_ERROR, BulkImportApplyRefusalSerializer],
                       resource_type_field_name=None,
                   ), description="Invalid file encoding (invalid_file_encoding), invalid starting stock, or missing asset_units module."),
                   **errors(401, 403, 404, 409)},
        examples=[BULK_IMPORT_ROWS_EXAMPLE],
    )
    def post(self, request, makerspace_id, *args, **kwargs):
        makerspace = _authorized_makerspace(request, makerspace_id)
        serializer = BulkImportPreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rows = serializer.validated_data.get("rows")
        if rows is None:
            rows = _rows_from_upload(serializer.validated_data["file"])
        try:
            result = bulk_import.apply_import(
                request.user,
                makerspace,
                rows,
                serializer.validated_data.get("mapping") or {},
            )
        except IntegrityError:
            return Response(
                {"detail": gettext("Import failed due to a data conflict; no changes were applied.")},
                status=status.HTTP_409_CONFLICT,
            )
        if not result["applied"]:
            for row_error in result["errors"]:
                if row_error.get("code") in {"invalid_initial_stock", "module_disabled"}:
                    return Response(
                        {**result, "code": row_error["code"], "detail": gettext("Correct the flagged rows before applying the import.")},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
        return Response(result, status=status.HTTP_200_OK)


class BulkImportJobListCreateView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Bulk import"],
        summary="Create an async inventory bulk import job",
        request=BulkImportJobCreateSerializer,
        responses={201: BulkImportJobSerializer,
                   400: OpenApiResponse(_ENCODING_ERROR, description="Unsupported file encoding.")},
    )
    def post(self, request, makerspace_id, *args, **kwargs):
        makerspace = _authorized_makerspace(request, makerspace_id)
        serializer = BulkImportJobCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rows = serializer.validated_data.get("rows")
        if rows is None:
            rows = _rows_from_upload(serializer.validated_data["file"])
        job = BulkImportJob.objects.create(
            makerspace=makerspace,
            actor=request.user,
            mode=serializer.validated_data["mode"],
            rows=rows,
            mapping=serializer.validated_data.get("mapping") or {},
        )
        dispatch(process_bulk_import_job, job.id)
        job.refresh_from_db()
        return Response(BulkImportJobSerializer(job).data, status=status.HTTP_201_CREATED)


class BulkImportJobDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Bulk import"],
        summary="Get async inventory bulk import job status",
        responses={200: BulkImportJobSerializer},
    )
    def get(self, request, makerspace_id, job_id, *args, **kwargs):
        _authorized_makerspace(request, makerspace_id)
        job = get_object_or_404(
            BulkImportJob,
            pk=job_id,
            makerspace_id=makerspace_id,
        )
        return Response(BulkImportJobSerializer(job).data)
