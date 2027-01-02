"""Moves that left this server, and the receipts already signed. Nothing here signs or changes anything."""

from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from apps.audit import services as audit

from .models_protocol import MigratedOutHandoff, MigrationReceipt, ReceiptConsumption
from .protocol_errors import ReceiptWithdrawnError
from .receipts import persisted_envelope
from .serializers_moves import MovePageSerializer, MoveSerializer, StoredReceiptSerializer
from .views_admission_export import MigrationAPIView
from .views_common import AUTH_ERRORS, CONFLICT, NOT_FOUND, protocol_error


class MovePagination(PageNumberPagination):
    page_size = 24


class MoveListView(MigrationAPIView):
    @extend_schema(tags=["Tenant migration"], summary="List spaces that moved from this server",
                   parameters=[OpenApiParameter("page", int)],
                   responses={200: MovePageSerializer, 404: NOT_FOUND, **AUTH_ERRORS})
    def get(self, request):
        moves = MigratedOutHandoff.objects.select_related("source_tenant", "pairing").order_by(
            "-migrated_out_at", "-pk")
        paginator = MovePagination()
        page = paginator.paginate_queryset(moves, request, view=self)
        audit.record(request.user, "tenant_migration.moves_read", target=request.user,
                     meta={"move_count": len(page), "format_version": 1})
        return paginator.get_paginated_response(MoveSerializer(page, many=True).data)


class MoveReceiptView(MigrationAPIView):
    @extend_schema(tags=["Tenant migration"], summary="Read the stored switch-over receipt of one move",
                   description="Refused with 409 `receipt_withdrawn` once the space was opened again here: the receipt "
                               "would switch on a second live copy.",
                   responses={200: StoredReceiptSerializer, 404: NOT_FOUND, 409: CONFLICT, **AUTH_ERRORS})
    def get(self, request, move_id):
        move = get_object_or_404(MigratedOutHandoff.objects.select_related("source_cutover_receipt"), pk=move_id)
        if move.reopened_at is not None:
            return protocol_error(ReceiptWithdrawnError())
        return _receipt(request, move.source_cutover_receipt)


class TargetReceiptView(MigrationAPIView):
    @extend_schema(tags=["Tenant migration"],
                   summary="Read the stored abort or activation receipt of one import",
                   responses={200: StoredReceiptSerializer, 404: NOT_FOUND, **AUTH_ERRORS})
    def get(self, request, job_id, pairing_id):
        # The import row may be gone already; the pairing and its receipts stay.
        receipts = MigrationReceipt.objects.filter(pairing_id=pairing_id, pairing__migration_id=job_id)
        receipt = receipts.filter(
            operation=MigrationReceipt.Operation.TARGET_ABORT, issued_here=True,
        ).first() or receipts.filter(
            operation=MigrationReceipt.Operation.SOURCE_CUTOVER,
            consumption__purpose=ReceiptConsumption.Purpose.ACTIVATE_TARGET,
        ).first()
        if receipt is None:
            raise Http404()
        return _receipt(request, receipt)


def _receipt(request, receipt):
    audit.record(request.user, "tenant_migration.receipt_read", target=receipt, meta={
        "migration_id": str(receipt.migration_id), "receipt_id": str(receipt.receipt_id),
        "operation": receipt.operation, "format_version": 1,
    })
    return Response({"receipt": persisted_envelope(receipt)})
