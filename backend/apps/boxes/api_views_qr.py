from django.db import transaction
from django.utils.translation import gettext
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.models import User
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.audit import services as audit
from apps.boxes.access import (
    inventory_qr_codes, makerspace_for_action, qr_for_action, refuse_revoked_label, require_labelable_asset,
    scanned_qr_for_action,
)
from apps.boxes.api_views_eligibility import _allowed_scanner_actions
from apps.boxes.scanner_active_loan import active_loan_payload
from apps.boxes.models import Box, QrCode, QrScanEvent
from apps.boxes.qr_lookup import label_value, scanned_or_404
from apps.boxes.qr_render import render_qr_label_svg
from apps.boxes.serializers import (
    BoxSerializer,
    CreateBoxQrSerializer,
    CreateToolQrSerializer,
    QrCodeSerializer,
    QrLabelSerializer,
    QrRebindResultSerializer,
    QrRebindTargetSerializer,
    QrResolveResultSerializer,
    QrResolveSerializer,
    QrScanResultSerializer,
    QrScanSerializer,
    qr_target_payload,
)
from apps.boxes.rebind import rebind_qr_target
from apps.boxes.services import label_box, revoke_qr_code
from apps.boxes.services_scans import record_scan
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode
from apps.makerspaces.guards import require_module, require_module_locked
from apps.openapi_errors import errors
from apps.tenant_rls.context import tenant_context
from apps.openapi import (
    QR_BOX_EXAMPLE, QR_RESOLVE_REQUEST_EXAMPLE, QR_RESOLVE_RESPONSE_EXAMPLE, QR_SCAN_EXAMPLE,
)


class QrPermissionMixin:
    permission_classes = [IsActiveStaff]

    def _require_qr(self, user, makerspace_id):
        require_module(makerspace_id, "qr_management")
        if (
            user.access_status != User.AccessStatus.ACTIVE
            or not rbac.can(user, rbac.Action.MANAGE_QR, makerspace_id)
        ):
            raise PermissionDenied()


class CreateBoxQrView(QrPermissionMixin, APIView):
    @extend_schema(
        tags=["QR assets"], summary="Create a QR-coded box",
        request=CreateBoxQrSerializer, examples=[QR_BOX_EXAMPLE],
        responses={201: BoxSerializer, **errors(400, 401, 403, 404, 423),
                   409: OpenApiResponse(description="boxes_quota_reached: QR box allowance reached.")},
    )
    @transaction.atomic
    def post(self, request, *args, **kwargs):
        serializer = CreateBoxQrSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        makerspace = makerspace_for_action(request.user, rbac.Action.MANAGE_QR, data["makerspace_id"])
        self._require_qr(request.user, makerspace.id)
        makerspace = require_module_locked(makerspace, "qr_management")
        parent = None
        if data.get("parent_id"):
            parent = get_object_or_404(Box, pk=data["parent_id"], makerspace=makerspace)
        from apps.managed_hosting.extra_quotas import check_extra_quota
        check_extra_quota(makerspace, "boxes")  # decision 284: typed 409 boxes_quota_reached
        box = serializer.save(makerspace=makerspace, parent=parent)
        QrCode.objects.create(
            makerspace=makerspace,
            payload=box.code,
            target_type=QrCode.TargetType.BOX,
            target_id=box.id,
            created_by=request.user,
        )
        audit.record(request.user, "qr.box_created", makerspace=makerspace, target=box)
        return Response(BoxSerializer(box).data, status=status.HTTP_201_CREATED)


class CreateToolQrView(QrPermissionMixin, APIView):
    @extend_schema(
        tags=["QR assets"],
        summary="Create or reuse a QR code for a product, asset or box",
        request=CreateToolQrSerializer,
        responses={201: QrCodeSerializer, **errors(400, 401, 403, 404, 423, e400="Invalid input or asset_retired.")},
    )
    @transaction.atomic
    def post(self, request, *args, **kwargs):
        serializer = CreateToolQrSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        makerspace = makerspace_for_action(request.user, rbac.Action.MANAGE_QR, data["makerspace_id"])
        self._require_qr(request.user, makerspace.id)
        makerspace = require_module_locked(makerspace, "qr_management")
        if data.get("box_id"):
            box = get_object_or_404(Box.objects.select_for_update(), pk=data["box_id"], makerspace=makerspace)
            return Response(QrCodeSerializer(label_box(request.user, box)).data, status=status.HTTP_201_CREATED)
        if data.get("asset_id"):
            target = get_object_or_404(
                InventoryAsset.objects.select_for_update(), pk=data["asset_id"], makerspace=makerspace,
            )
            require_labelable_asset(target)
            target_type = QrCode.TargetType.ASSET
        else:
            target = get_object_or_404(
                InventoryProduct.objects.select_for_update(), pk=data["product_id"], makerspace=makerspace,
            )
            if target.tracking_mode == TrackingMode.INDIVIDUAL:
                raise ValidationError(gettext("Individual-tracked inventory requires unit QR codes."))
            target_type = QrCode.TargetType.PRODUCT
        qr, created = QrCode.objects.get_or_create(
            makerspace=makerspace,
            target_type=target_type,
            target_id=target.id,
            status=QrCode.Status.ACTIVE,
            defaults={"created_by": request.user},
        )
        audit.record(
            request.user,
            "qr.tool_created" if created else "qr.tool_reused",
            makerspace=makerspace,
            target=target,
            meta={"qr_id": qr.id},
        )
        return Response(QrCodeSerializer(qr).data, status=status.HTTP_201_CREATED)


class QrScanView(QrPermissionMixin, APIView):
    @extend_schema(
        tags=["QR assets"],
        summary="Record a QR scan",
        description="Context is limited to issue or return and scan events are immutable.",
        request=QrScanSerializer,
        responses={201: QrScanResultSerializer, **errors(400, 401, 403, 404, 423)},
        examples=[QR_SCAN_EXAMPLE],
    )
    def post(self, request, *args, **kwargs):
        serializer = QrScanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        refuse_revoked_label(request.user, rbac.Action.MANAGE_QR, data, "qr_management")
        qr = scanned_qr_for_action(
            request.user, rbac.Action.MANAGE_QR, data["payload"], makerspace_id=data.get("makerspace_id"),
        )
        self._require_qr(request.user, qr.makerspace_id)
        target = qr_target_payload(qr)
        request_id = data.get("request_id")
        if request_id is not None:
            from apps.hardware_requests.models import HardwareRequest

            # The immutable scan inherits the QR's makerspace; a cross-tenant
            # request_id would silently mis-attribute it. Bind them.
            if not HardwareRequest.objects.filter(
                pk=request_id, makerspace_id=qr.makerspace_id
            ).exists():
                raise ValidationError({"request_id": gettext("Request belongs to a different makerspace.")})
        scan = record_scan(request.user, qr, data["context"], module="qr_management", request_id=request_id)
        return Response(
            {
                "qr": QrCodeSerializer(qr).data,
                "target": target,
                "scan_id": scan.id,
            },
            status=status.HTTP_201_CREATED,
        )


class QrResolveView(QrPermissionMixin, APIView):
    @extend_schema(
        tags=["QR assets"],
        summary="Resolve QR target and scanner allowed actions",
        description=(
            "Resolve the opaque payload encoded in a physical QR label to its target "
            "(box, product, or asset) and the scanner actions the caller may take. "
            "`payload` is the raw 32-char lowercase hex token printed on the label "
            "(Python `uuid4().hex`, e.g. `3f9a1c2b4d5e6f7081920a1b2c3d4e5f`) - it is the "
            "value stored as `QrCode.payload` (and `Box.code` for boxes), not a URL or JSON. "
            "A label printed outside SpaceWorks and registered as an external code resolves "
            "by its raw value (trimmed, case-sensitive); send `makerspace_id` so a value held "
            "by several of your spaces is not ambiguous. An unknown value is a 404; qr_revoked for a revoked label. "
            "Resolving a QR atomically records an immutable scanner-lookup scan event and its audit entry. "
            "`active_loan` names the loan holding a scanned box or unit (reviewed), or the self-checkout or direct "
            "loan holding a scanned tool QR (`source`, `loan_id`), only for staff who may take returns in that space "
            "and see that loan's source (borrower masked without PII visibility); otherwise null."
        ),
        request=QrResolveSerializer,
        responses={200: QrResolveResultSerializer, **errors(400, 401, 403, 404, 423,
                   e403="Staff in this makerspace without view_inventory, after the scanner gate.")},
        examples=[QR_RESOLVE_REQUEST_EXAMPLE, QR_RESOLVE_RESPONSE_EXAMPLE],
    )
    def post(self, request, *args, **kwargs):
        qr, target = self.resolve_target(request)
        record_scan(request.user, qr, QrScanEvent.Context.SCANNER_LOOKUP, module="scanner")
        return Response({
            "qr": QrCodeSerializer(qr).data,
            "target": target,
            "allowed_actions": _allowed_scanner_actions(request.user, qr),
            "active_loan": active_loan_payload(request.user, qr),
        })

    def resolve_target(self, request):
        """Check the scanner action and resolve the target without recording a scan."""
        serializer = QrResolveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        refuse_revoked_label(request.user, rbac.Action.VIEW_INVENTORY, data, "scanner")
        codes = inventory_qr_codes().filter(status=QrCode.Status.ACTIVE)
        lookup = {"payload": data["payload"]}
        if "makerspace_id" in data:
            codes = codes.filter(makerspace_id=data["makerspace_id"])
            match = scanned_or_404(codes, data["payload"])
            lookup = {"pk": match.pk}
        qr = gate_local_action(
            request.user, rbac.Action.VIEW_INVENTORY, codes,
            before=lambda space: require_module(space, "scanner"), **lookup,
        )
        require_module(qr.makerspace, "scanner")
        return qr, qr_target_payload(qr)


class QrPrintView(QrPermissionMixin, APIView):
    @extend_schema(
        tags=["QR assets"],
        summary="Render QR label SVG",
        responses={
            200: OpenApiResponse(QrLabelSerializer, description="SVG QR label."),
            **errors(401, 403, 404, e403="Staff in this makerspace without manage_qr, after the module gate."),
        },
    )
    def get(self, request, pk, *args, **kwargs):
        qr = qr_for_action(request.user, rbac.Action.MANAGE_QR, pk=pk)
        self._require_qr(request.user, qr.makerspace_id)
        # An external label reprints its own value, never a SpaceWorks payload.
        return Response(
            {
                "payload": label_value(qr),
                "svg": render_qr_label_svg(label_value(qr)),
                "target": qr_target_payload(qr),
            }
        )


class QrRevokeView(QrPermissionMixin, APIView):
    @extend_schema(
        tags=["QR assets"],
        summary="Revoke active QR code",
        request=None,
        responses={
            200: QrCodeSerializer,
            **errors(400, 401, 403, 404, 423, e403="Staff in this makerspace without manage_qr, after the module gate."),
        },
    )
    @transaction.atomic
    def post(self, request, pk, *args, **kwargs):
        qr = qr_for_action(request.user, rbac.Action.MANAGE_QR, pk=pk)
        self._require_qr(request.user, qr.makerspace_id)
        qr = revoke_qr_code(request.user, qr, inventory=True)
        return Response(QrCodeSerializer(qr).data)


class QrRebindTargetView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["QR assets"],
        summary="Rebind a saved QR to another product or asset (cross-makerspace requires superadmin)",
        request=QrRebindTargetSerializer,
        responses={
            200: QrRebindResultSerializer,
            **errors(400, 401, 403, 404, 423, 503, e400="Invalid target, including asset_retired and target_product_individual.",
                     e403="Staff in this makerspace without manage_qr, after the module gate."),
            409: OpenApiResponse(description=(
                "asset_on_reviewed_request, asset_on_loan, asset_unavailable, asset_has_open_maintenance, target_product_archived "
                "or conflict for an active target QR or an outstanding loan on the source QR."
            )),
        },
    )
    def post(self, request, pk, *args, **kwargs):
        serializer = QrRebindTargetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            result = rebind_qr_target(request.user, pk, serializer.validated_data)
            with tenant_context(result.qr.makerspace_id, label="qr.rebind_response"):
                return Response({
                    "qr": QrCodeSerializer(result.qr).data,
                    "target": qr_target_payload(result.qr),
                })
