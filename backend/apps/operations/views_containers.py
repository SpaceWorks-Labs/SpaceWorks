from django.utils.translation import gettext
from django.db.models import OuterRef, Subquery
from django.db import transaction
from django.core.exceptions import ValidationError as ModelValidationError
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView


class ContainerPagination(PageNumberPagination):
    # Opt-in larger pages (?page_size=) so callers that need the FULL container list
    # (the direct-handout dropdown + its scan-membership check) aren't capped at page one.
    page_size_query_param = "page_size"
    max_page_size = 1000

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_action, require_action
from apps.audit import services as audit
from apps.boxes.exceptions import Conflict
from apps.boxes.models import Box, BoxScan, QrCode, QrScanEvent
from apps.boxes.serializers import BoxSerializer, validate_label_in_makerspace
from apps.inventory.models import InventoryAsset
from apps.managed_hosting.extra_quotas import check_extra_quota
from apps.makerspaces.guards import require_module, require_module_locked
from apps.makerspaces.guards import require_feature
from apps.makerspaces.models import Makerspace
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.operations.container_filters import CONTAINER_FILTER_PARAMETERS, narrow_containers
from apps.operations.serializers import (
    ContainerContentsSerializer,
    ContainerHistorySerializer,
    ContainerMoveSerializer,
    GenericObjectSerializer,
)


def _with_active_box_qr(queryset):
    active_qr = QrCode.objects.filter(
        makerspace_id=OuterRef("makerspace_id"),
        target_type=QrCode.TargetType.BOX,
        target_id=OuterRef("pk"),
        status=QrCode.Status.ACTIVE,
    ).order_by("id").values("id")[:1]
    return queryset.annotate(_active_qr_code_id=Subquery(active_qr))


@extend_schema_view(
    get=extend_schema(tags=["Containers"], summary="List containers", request=None, parameters=CONTAINER_FILTER_PARAMETERS, responses={200: BoxSerializer(many=True), **{code: ErrorSerializer for code in (400, 401, 403, 404)}}),
    post=extend_schema(tags=["Containers"], summary="Create container", request=BoxSerializer,
                       description="Returns 409 boxes_quota_reached when an active container would exceed the allowance.",
                       responses={201: BoxSerializer, **{code: ErrorSerializer for code in (400, 401, 403, 404, 409)}}),
)
class ContainerListCreateView(generics.ListCreateAPIView):
    serializer_class = BoxSerializer
    permission_classes = [IsActiveStaff]
    pagination_class = ContainerPagination

    def get_queryset(self):
        makerspace_id = self.kwargs["makerspace_id"]
        gate_local_action(self.request.user, rbac.Action.VIEW_INVENTORY, Makerspace.objects.all(), field="id",
                          pk=makerspace_id, before=lambda sid: require_module(sid, "containers"))
        require_module(makerspace_id, "containers")
        scoped = rbac.scope_by_action(self.request.user, rbac.Action.VIEW_INVENTORY, Box.objects.filter(makerspace_id=makerspace_id))
        return _with_active_box_qr(narrow_containers(scoped, self.request.query_params)).order_by("label")

    def create(self, request, *args, **kwargs):
        # The module gate answers before payload validation: an off module never reveals field errors.
        makerspace_id = self.kwargs["makerspace_id"]
        gate_local_action(request.user, rbac.Action.MANAGE_QR, Makerspace.objects.all(), field="id", pk=makerspace_id,
                          before=lambda sid: require_module(sid, "containers"))
        require_module(makerspace_id, "containers")
        return super().create(request, *args, **kwargs)

    @transaction.atomic
    def perform_create(self, serializer):
        makerspace_id = self.kwargs["makerspace_id"]
        space = require_module_locked(makerspace_id, "containers")
        require_action(self.request.user, rbac.Action.MANAGE_QR, makerspace_id)
        parent = serializer.validated_data.get("parent")
        if serializer.validated_data.get("kit_components"):
            require_feature(space, "loans.kit_checklist")
        if parent and parent.makerspace_id != makerspace_id:
            raise ValidationError({"parent": gettext("Parent belongs to a different makerspace.")})
        validate_label_in_makerspace(space, serializer.validated_data["label"])
        if serializer.validated_data.get("is_active", True):
            check_extra_quota(space, "boxes")
        box = serializer.save(makerspace_id=makerspace_id)
        QrCode.objects.get_or_create(
            makerspace_id=makerspace_id,
            target_type=QrCode.TargetType.BOX,
            target_id=box.id,
            status=QrCode.Status.ACTIVE,
            defaults={"payload": box.code, "created_by": self.request.user},
        )
        audit.record(self.request.user, "container.created", makerspace=box.makerspace, target=box)


@extend_schema_view(
    get=extend_schema(tags=["Containers"], summary="Retrieve container", request=None, responses={200: BoxSerializer, **{code: ErrorSerializer for code in (400, 401, 403, 404)}}),
    patch=extend_schema(tags=["Containers"], summary="Update container", request=BoxSerializer,
                        description="Returns 409 boxes_quota_reached when reactivation would exceed the allowance.",
                        responses={200: BoxSerializer, **{code: ErrorSerializer for code in (400, 401, 403, 404, 409)}}),
)
class ContainerDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = BoxSerializer
    permission_classes = [IsActiveStaff]
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        action = rbac.Action.MANAGE_QR if self.request.method == "PATCH" else rbac.Action.VIEW_INVENTORY
        return rbac.scope_by_action(self.request.user, action, Box.objects.all())

    def get_object(self):
        # 593: standing without the action is 403 (module gate first), never a 404 from the scoped queryset.
        action = rbac.Action.MANAGE_QR if self.request.method == "PATCH" else rbac.Action.VIEW_INVENTORY
        gate_local_action(self.request.user, action, Box.objects.all(), pk=self.kwargs["pk"],
                          before=lambda sid: require_module(sid, "containers"))
        box = super().get_object()
        require_module(box.makerspace, "containers")
        return box

    @transaction.atomic
    def perform_update(self, serializer):
        space = require_module_locked(serializer.instance.makerspace_id, "containers")
        box = get_object_or_404(Box.objects.filter(makerspace=space), pk=serializer.instance.pk)
        old_parent_id = box.parent_id
        parent = serializer.validated_data.get("parent")
        if parent and parent.makerspace_id != serializer.instance.makerspace_id:
            raise ValidationError({"parent": gettext("Parent belongs to a different makerspace.")})
        box = serializer.save()
        action = "container.moved" if box.parent_id != old_parent_id else "container.updated"
        audit.record(self.request.user, action, makerspace=box.makerspace, target=box)


class ContainerMoveView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Containers"], summary="Move or update container", request=ContainerMoveSerializer,
        description="Returns 409 stale_container_version for a stale expected_updated_at or boxes_quota_reached when reactivation would exceed the allowance.",
        responses={200: BoxSerializer, **{code: ErrorSerializer for code in (400, 401, 403, 404, 409)}},
    )
    @transaction.atomic
    def post(self, request, pk, *args, **kwargs):
        # 593: local staff without the action get 403, but the module's 404 answers first (673).
        gate_local_action(request.user, rbac.Action.MANAGE_QR, Box.objects.all(), pk=pk,
                          before=lambda sid: require_module(sid, "containers"))
        scoped = rbac.scope_by_action(request.user, rbac.Action.MANAGE_QR, Box.objects.all())
        box = get_object_or_404(scoped, pk=pk)
        space = require_module_locked(box.makerspace_id, "containers")
        box = get_object_or_404(scoped.select_for_update(), pk=pk, makerspace=space)
        serializer = ContainerMoveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        expected_updated_at = data.get("expected_updated_at")
        if expected_updated_at is not None and box.updated_at != expected_updated_at:
            raise Conflict(
                detail=gettext("This container changed while you were editing it. Reload it before saving again."),
                code="stale_container_version",
            )
        if "kit_components" in data:
            require_feature(box.makerspace, "loans.kit_checklist")
        if "label" in data:
            validate_label_in_makerspace(space, data["label"], excluding=box.pk)
        old_parent_id = box.parent_id
        if "parent_id" in data:
            box.parent = None if data["parent_id"] is None else get_object_or_404(scoped, pk=data["parent_id"], makerspace=space)
        if not box.is_active and data.get("is_active"):
            check_extra_quota(space, "boxes")
        for field in ("label", "location", "description", "is_active", "kit_components"):
            if field in data:
                setattr(box, field, data[field])
        try:
            box.full_clean()
        except ModelValidationError as exc:
            raise ValidationError(exc.message_dict) from exc
        box.save()
        action = "container.moved" if box.parent_id != old_parent_id else "container.updated"
        audit.record(request.user, action, makerspace=box.makerspace, target=box)
        return Response(BoxSerializer(box).data)


class ContainerContentsView(APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = GenericObjectSerializer

    @extend_schema(tags=["Containers"], summary="Get container contents", request=None,
                   description="Includes current units assigned to the container. Retired units are omitted.",
                   responses={200: ContainerContentsSerializer})
    def get(self, request, pk, *args, **kwargs):
        # 593: local staff without the action get 403, but the module's 404 answers first (673).
        gate_local_action(request.user, rbac.Action.VIEW_INVENTORY, Box.objects.all(), pk=pk,
                          before=lambda sid: require_module(sid, "containers"))
        queryset = _with_active_box_qr(
            rbac.scope_by_action(request.user, rbac.Action.VIEW_INVENTORY, Box.objects.all())
        )
        box = get_object_or_404(queryset, pk=pk)
        require_module(box.makerspace, "containers")
        children = _with_active_box_qr(box.children.all()).order_by("label")
        return Response(
            {
                "container": BoxSerializer(box).data,
                "products": [
                    {"id": p.id, "name": p.name, "available_quantity": p.available_quantity, "tracking_mode": p.tracking_mode}
                    for p in box.products.filter(is_archived=False).order_by("name")
                ],
                "assets": [
                    {"id": a.id, "asset_tag": a.asset_tag, "product": a.product.name, "status": a.status}
                    for a in box.assets.exclude(status=InventoryAsset.Status.RETIRED)
                    .select_related("product").order_by("asset_tag")
                ],
                "children": BoxSerializer(children, many=True).data,
            }
        )


class ContainerHistoryView(APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = GenericObjectSerializer

    @extend_schema(tags=["Containers"], summary="Get container scan history", request=None, responses={200: ContainerHistorySerializer})
    def get(self, request, pk, *args, **kwargs):
        # 593: local staff without the action get 403, but the module's 404 answers first (673).
        gate_local_action(request.user, rbac.Action.VIEW_INVENTORY, Box.objects.all(), pk=pk,
                          before=lambda sid: require_module(sid, "containers"))
        box = get_object_or_404(rbac.scope_by_action(request.user, rbac.Action.VIEW_INVENTORY, Box.objects.all()), pk=pk)
        require_module(box.makerspace, "containers")
        qr_scans = [
            {
                "id": f"qr:{scan.id}",
                "source": "qr_scan_event",
                "context": scan.context,
                "actor": scan.actor_id,
                "created_at": scan.created_at,
            }
            for scan in QrScanEvent.objects.filter(
                makerspace=box.makerspace,
                qr_code__target_type=QrCode.TargetType.BOX,
                qr_code__target_id=box.id,
            ).order_by("-created_at")[:100]
        ]
        box_scans = [
            {
                "id": f"box:{scan.id}",
                "source": "box_scan",
                "context": scan.context,
                "actor": scan.actor_id,
                "created_at": scan.created_at,
            }
            for scan in BoxScan.objects.filter(
                makerspace=box.makerspace,
                box=box,
            ).order_by("-created_at")[:100]
        ]
        scans = sorted(
            [*qr_scans, *box_scans],
            key=lambda scan: scan["created_at"],
            reverse=True,
        )[:100]
        return Response({"container": box.id, "scans": scans})
