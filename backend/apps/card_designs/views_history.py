"""Version history and restore, the "Preview as" holder picker, and the calibration sheet."""
from django.http import HttpResponse
from django.utils.translation import gettext
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.list_options import PAGE_PARAMETER, page_schema, paginated_response
from apps.makerspaces.colleague_names import namer
from apps.openapi_errors import errors

from . import calibration, designs, history, holder_samples
from .authority import acted_for, design_for, require_edit
from .serializers import CardDesignSerializer
from .whole_space import history_action
from .serializers_history import (CardDesignRestoreSerializer, CardDesignRevisionDetailSerializer,
                                  CardDesignRevisionPageSerializer, CardHolderSampleSerializer,
                                  CardHolderValuesSerializer)
from apps.constants import PRIVATE_NO_STORE

TAGS = ["Card designs"]


class RevisionPagination(PageNumberPagination):
    page_size = 24


class CardDesignRevisionListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Version history: every saved revision, newest first",
                   parameters=[OpenApiParameter("page", int)], request=None,
                   responses={200: CardDesignRevisionPageSerializer, **errors(401, 403, 404)})
    def get(self, request, pk):
        design = design_for(request.user, pk)
        rows, approvals = history.revisions(design)
        paginator = RevisionPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        name_for = namer(request.user, design.makerspace_id, history_action(design))
        return paginator.get_paginated_response([history.describe(row, design, approvals, name_for) for row in page])


class CardDesignRevisionDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="One saved revision's document, to preview before restoring", request=None,
                   responses={200: CardDesignRevisionDetailSerializer, **errors(401, 403, 404)})
    def get(self, request, pk, revision):
        design = design_for(request.user, pk)
        row = history.revision(design, revision)
        _rows, approvals = history.revisions(design)
        name_for = namer(request.user, design.makerspace_id, history_action(design))
        return Response({**history.describe(row, design, approvals, name_for), "document": row.document})


class CardDesignRestoreView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Restore a saved revision as the new draft",
                   description="Saves the old document as a NEW revision (history is never rewritten) with "
                               "compare-and-swap on the current revision; cards keep the published version until "
                               "you publish. Audited `card_design.restored`.",
                   request=CardDesignRestoreSerializer,
                   responses={200: CardDesignSerializer, **errors(400, 401, 403, 404, 409)})
    def post(self, request, pk, revision):
        design = require_edit(request.user, design_for(request.user, pk))
        data = CardDesignRestoreSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        restored = history.restore(request.user, design, revision, expected_revision=data.validated_data["revision"],
                                   acted_for=acted_for(request.user, design))
        restored.refresh_from_db()
        return Response(CardDesignSerializer(restored, context={"request": request}).data)


class CardDesignHolderListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, operation_id="api_v1_admin_card_designs_holders_list",  # keeps the published name (2157)
                   summary="People with a live card this design prints (for \"Preview as\")",
                   description="Live cards the design applies to, newest first. `q` narrows by card number or account name "
                               "(names only when the viewer may read them). With `page`: the standard page (24 a page); "
                               "`truncated` means more member cards match than the picker walks, so search to narrow. "
                               "Without `page` the legacy bare array of the 30 newest is returned, for older clients. Names "
                               "are masked for a superadmin without a PII window. A ticket design lists the event's "
                               "confirmed registrations.", request=None,
                   parameters=[OpenApiParameter("q", str, required=False, description="Card number or name."), PAGE_PARAMETER],
                   responses={200: page_schema("CardHolderSamplePage", CardHolderSampleSerializer,
                                               truncated=serializers.BooleanField()), **errors(400, 401, 403, 404)})
    def get(self, request, pk):
        design = require_edit(request.user, design_for(request.user, pk))
        term = request.query_params.get("q", "")
        if len(term) > 100:
            raise ValidationError({"q": gettext("Search with 100 characters or fewer.")})
        context = {"request": request, "makerspace_id": design.makerspace_id}
        if "page" in request.query_params:  # line-web-01-r2 F2: every holder is reachable by search and paging
            kind, rows, truncated = holder_samples.holder_rows(design, request.user, term)
            response = paginated_response(request, self, rows, lambda page: CardHolderSampleSerializer(
                [holder_samples.row(kind, card) for card in page], many=True, context=context).data)
            response.data["truncated"] = truncated
            response["Cache-Control"] = PRIVATE_NO_STORE
            return response
        kind, cards = holder_samples.holders(design, request.user, term=term)
        rows = [holder_samples.row(kind, card) for card in cards]
        serializer = CardHolderSampleSerializer(rows, many=True, context=context)
        return Response(serializer.data, headers={"Cache-Control": PRIVATE_NO_STORE})


class CardDesignHolderValuesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="One holder's printable values, to preview the design as them",
                   description="Every printable merge tag for a person with a live card this design prints. The opt-in "
                               "sensitive tags (blood group, emergency contact) are never returned. 404 when the person has "
                               "no live card for this design (another space, programme or event); a superadmin needs an "
                               "open PII window. Read-only: no state changes.", request=None,
                   responses={200: CardHolderValuesSerializer, **errors(401, 403, 404)})
    def get(self, request, pk, holder_id):
        design = require_edit(request.user, design_for(request.user, pk))
        data = holder_samples.values_row(request.user, design, holder_id)
        serializer = CardHolderValuesSerializer(data, context={"request": request, "makerspace_id": design.makerspace_id})
        return Response(serializer.data, headers={"Cache-Control": PRIVATE_NO_STORE})


class CardDesignCalibrationView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Print calibration sheet (PDF) for this design's card size",
                   parameters=[OpenApiParameter("paper", str, enum=list(calibration.PAPERS))], request=None,
                   responses={(200, "application/pdf"): OpenApiTypes.BINARY, **errors(400, 401, 403, 404)})
    def get(self, request, pk):
        design = design_for(request.user, pk)
        document = designs.validated(design.makerspace_id, design.document, check_contrast=False)
        pdf = calibration.render(document, request.query_params.get("paper", "a4"))
        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="calibration-{document["stock"]}.pdf"'
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response
