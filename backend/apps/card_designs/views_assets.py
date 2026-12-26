"""Designer resources reached through a design the caller may edit: artwork uploads and
the card font library (list, prepare a family, and the font bytes the canvas loads)."""
from collections.abc import Mapping

from django.db import transaction
from django.utils.translation import gettext
from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, PolymorphicProxySerializer, extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.hardware_requests.exceptions import ErrorSerializer

from apps.core.lock_order import lock_makerspaces
from apps.evidence.responses import storage_unavailable_response
from apps.evidence.storage import StorageUnavailable
from apps.openapi_errors import errors
from .serializers_openapi import (CardAssetUploadSerializer, FontCoverageSerializer, FontPrepareRequestSerializer,
                                 FontPrepareResultSerializer, FontSubsetManifestSerializer)

from . import assets, font_fetch, font_store, fonts
from .authority import design_for, require_edit
from .serializers import (CardAssetFinalizeSerializer, CardAssetPresignSerializer, CardAssetSerializer,
                          CardFontPageSerializer)

TAGS = ["Card designs"]


def _asset(row):
    return {"asset_id": str(row.asset_id), "kind": row.kind, "width_px": row.width_px, "height_px": row.height_px,
            "mean_colour": row.mean_colour, "ready": row.ready}


class CardAssetUploadView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Start an artwork upload (staging presign only)",
                   request=CardAssetPresignSerializer,
                   responses={201: CardAssetUploadSerializer, **errors(401, 403, 404, 503),
                   400: OpenApiResponse(ErrorSerializer, description="Invalid upload; upload_size_required (declare size in bytes on PUT-only storage), upload_limit (file/headroom) or limit_reached (combined storage)."),
                   409: OpenApiResponse(ErrorSerializer, description="storage_public_images_bytes_quota_reached.")})
    def post(self, request, pk):
        design = require_edit(request.user, design_for(request.user, pk))
        data = CardAssetPresignSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            payload = assets.presign(request.user, design.makerspace, data.validated_data["kind"],
                                     data.validated_data["content_type"], **({"size": data.validated_data.get("size")} if data.validated_data.get("size") is not None else {}))
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response(payload, status=status.HTTP_201_CREATED)


class CardAssetFinalizeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Finish an artwork upload: checked, re-encoded, stored privately",
                   request=CardAssetFinalizeSerializer,
                   responses={200: CardAssetSerializer, **errors(401, 403, 404, 503),
                   400: OpenApiResponse(ErrorSerializer, description="Invalid upload; upload_size_required (declare size in bytes on PUT-only storage), upload_limit (file/headroom) or limit_reached (combined storage)."),
                   409: OpenApiResponse(ErrorSerializer, description="storage_public_images_bytes_quota_reached.")})
    def post(self, request, pk):
        design = require_edit(request.user, design_for(request.user, pk))
        data = CardAssetFinalizeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            row = assets.finalize(request.user, design.makerspace, data.validated_data["asset_id"])
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response(_asset(row))


class CardAssetContentView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Artwork bytes for the designer canvas", request=None,
                   responses={(200, "image/png"): OpenApiTypes.BINARY, **errors(401, 403, 404)})
    def get(self, request, pk, asset_id):
        design = require_edit(request.user, design_for(request.user, pk))
        response = HttpResponse(assets.read(design.makerspace, asset_id), content_type="image/png")
        response["Cache-Control"] = "private, max-age=3600"
        response["X-Content-Type-Options"] = "nosniff"
        return response


class CardFontListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Search the card font library", request=None,
                   parameters=[OpenApiParameter("q", str), OpenApiParameter("category", str),
                               OpenApiParameter("script", str), OpenApiParameter("offset", int)],
                   responses={200: CardFontPageSerializer, **errors(401, 403, 404)})
    def get(self, request, pk):
        require_edit(request.user, design_for(request.user, pk))
        try:
            offset = max(0, int(request.query_params.get("offset", 0)))
        except ValueError:
            offset = 0
        count, rows = fonts.search(request.query_params.get("q", ""), category=request.query_params.get("category", ""),
                                   script=request.query_params.get("script", ""), offset=offset)
        states = font_fetch.states_for([row["family"] for row in rows])
        return Response({"count": count, "results": [{**row, "weights": list(row["weights"]),
                                                      "scripts": list(row["scripts"]),
                                                      "state": states[row["family"]]} for row in rows]})


class CardFontPrepareView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Fetch a catalogue family onto this server (a background task)",
                   request=FontPrepareRequestSerializer,
                   responses={202: FontPrepareResultSerializer, **errors(400, 401, 403, 404)})
    def post(self, request, pk):
        design = design_for(request.user, pk)
        require_edit(request.user, design)
        data = request.data
        family = data.get("family") if isinstance(data, Mapping) else None
        if not isinstance(family, str) or not fonts.family_weights(family):
            raise ValidationError({"family": gettext("That family is not in the card font library.")})
        with transaction.atomic():
            lock_makerspaces((design.makerspace_id,), role="write")
            pending = font_fetch.request_family(family)
            if pending:  # New platform-wide font rows were queued for download.
                from apps.audit import services as audit
                audit.record(request.user, "card_design.font_requested", makerspace=design.makerspace,
                             target=design, meta={"family": family, "weights": len(pending)})
        return Response({"family": family, "pending_weights": pending, "state": font_fetch.state_of(family)},
                        status=status.HTTP_202_ACCEPTED)


class CardFontFileView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, operation_id="admin_card_design_font_file",
                   summary="A card font file for the designer (served by this app, never Google)",
                   parameters=[OpenApiParameter("coverage", bool, description="Return a face's CJK coverage instead of bytes."),
                               OpenApiParameter("subset", str, description="Subset id from the canvas-fallback/0 manifest.")],
                   description="The canvas-fallback family at weight 0 returns the bundled Noto subset manifest or the named subset.",
                   request=None, responses={(200, "font/ttf"): OpenApiTypes.BINARY,
                   (200, "application/json"): PolymorphicProxySerializer(component_name="CardFontMetadata",
                       serializers=[FontCoverageSerializer, FontSubsetManifestSerializer], resource_type_field_name=None),
                   **errors(401, 403, 404)})
    def get(self, request, pk, family_slug, weight):
        require_edit(request.user, design_for(request.user, pk))
        return font_store.canvas_font_response(family_slug, weight, subset=request.query_params.get("subset"),
                                               coverage=request.query_params.get("coverage") == "true")
