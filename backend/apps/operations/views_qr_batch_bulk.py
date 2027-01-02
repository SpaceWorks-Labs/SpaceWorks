"""Add many inventory items to a draft QR print batch in one call (persona-fx-lending F6).

The same rules as one-by-one adding (`CreateToolQrView` then `QrPrintBatchItemView`): MANAGE_QR in the
batch's space, both modules on, products only from that space; individual-tracked items need unit QRs,
so they are skipped and named rather than refused. All or nothing: one foreign id refuses the call.
"""
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_action, require_action
from apps.audit import services as audit
from apps.boxes.models import QrCode
from apps.inventory.models import InventoryProduct, TrackingMode
from apps.makerspaces.guards import require_module, require_module_locked
from apps.operations.models import QrPrintBatch
from apps.operations.services_qr_assets import add_qr_to_batch
from apps.operations.views_qr_batches import QR_MUTATION_ERRORS

MAX_BULK_ITEMS = 200


class QrPrintBatchBulkItemsSerializer(serializers.Serializer):
    product_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=9223372036854775807),
        min_length=1, max_length=MAX_BULK_ITEMS,
    )


class QrPrintBatchBulkSkipSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    code = serializers.ChoiceField(choices=["individual_tracking"])


class QrPrintBatchBulkResultSerializer(serializers.Serializer):
    added = serializers.IntegerField()
    skipped = QrPrintBatchBulkSkipSerializer(many=True)


class QrPrintBatchBulkItemsView(APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = QrPrintBatchBulkItemsSerializer

    @extend_schema(tags=["QR print batches"], summary="Add many inventory items to a draft print batch",
                   description=("Creates or reuses each item's QR and adds it to the batch. Individual-tracked "
                                "items are skipped (code individual_tracking): they print unit labels instead."),
                   request=QrPrintBatchBulkItemsSerializer,
                   responses={201: QrPrintBatchBulkResultSerializer, **QR_MUTATION_ERRORS})
    @transaction.atomic
    def post(self, request, pk, *args, **kwargs):
        gate_local_action(request.user, rbac.Action.MANAGE_QR, QrPrintBatch.objects.all(), pk=pk,
                          before=lambda sid: require_module(sid, "qr_print_batches"))
        batch = get_object_or_404(rbac.scope_by_action(request.user, rbac.Action.MANAGE_QR, QrPrintBatch.objects.all()), pk=pk)
        require_module(batch.makerspace, "qr_print_batches")
        serializer = QrPrintBatchBulkItemsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        space = require_module_locked(batch.makerspace_id, "qr_print_batches")
        space = require_module_locked(space, "qr_management")
        require_action(request.user, rbac.Action.MANAGE_QR, space.pk)
        ids = list(dict.fromkeys(serializer.validated_data["product_ids"]))
        products = {product.pk: product for product in InventoryProduct.objects.select_for_update().filter(
            pk__in=ids, makerspace=space).order_by("pk")}
        if len(products) != len(ids):
            raise Http404
        added, skipped = 0, []
        for product_id in ids:
            product = products[product_id]
            if product.tracking_mode == TrackingMode.INDIVIDUAL:
                skipped.append({"product_id": product_id, "code": "individual_tracking"})
                continue
            qr, created = QrCode.objects.get_or_create(
                makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk,
                status=QrCode.Status.ACTIVE, defaults={"created_by": request.user},
            )
            if created:  # A new QR identity is audited exactly as the one-by-one path does.
                audit.record(request.user, "qr.tool_created", makerspace=space, target=product, meta={"qr_id": qr.id})
            add_qr_to_batch(batch, qr, product.name)
            added += 1
        audit.record(request.user, "qr_print_batch.item_saved", makerspace=space, target=batch,
                     meta={"item_count": batch.items.count(), "added": added, "skipped": len(skipped)})
        return Response({"added": added, "skipped": skipped}, status=status.HTTP_201_CREATED)
