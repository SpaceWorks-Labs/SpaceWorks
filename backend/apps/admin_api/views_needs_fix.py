from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import generics, serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.lock_order import lock_makerspaces
from apps.accounts import rbac
from apps.accounts.staff_identity import has_staff_role
from apps.admin_api.permissions import IsActiveStaff, deny_local, gate_local_action
from apps.admin_api.serializers_inventory import InventoryProductAdminSerializer
from apps.admin_api.serializers_inventory_assets import ExpectedStockCountsSerializer
from apps.admin_api.views_inventory import InventoryPagination
from apps.audit import services as audit
from apps.inventory import availability
from apps.inventory.availability_quantities import check_expected_counts
from apps.inventory.availability_types import MAX_STOCK_QUANTITY, StaleStockCount
from apps.inventory.models import InventoryProduct
from apps.inventory.tracking_conversion_blockers import TrackingConversionRefused
from apps.makerspaces.guards import require_module
from apps.makerspaces.models import Makerspace
from apps.openapi_errors import errors
from apps.operations.exceptions import OperationsInvalidTransition


def _require_inventory(space_or_id):
    return require_module(space_or_id, "public_inventory")


@extend_schema_view(get=extend_schema(
    tags=["Admin inventory"],
    summary="List products awaiting repair",
    parameters=[OpenApiParameter("makerspace", int)],
    responses={200: InventoryProductAdminSerializer(many=True), **errors(400, 401, 403, 404)},
))
class NeedsFixShelfListView(generics.ListAPIView):
    """The to-be-fixed shelf: products that currently have units awaiting repair."""

    serializer_class = InventoryProductAdminSerializer
    permission_classes = [IsActiveStaff]
    pagination_class = InventoryPagination

    def get_queryset(self):
        actor = self.request.user
        action = rbac.Action.VIEW_INVENTORY
        qs = InventoryProduct.objects.select_related("makerspace", "box").filter(needs_fix_quantity__gt=0)
        if makerspace_id := self.request.query_params.get("makerspace"):
            makerspace_id = serializers.IntegerField(min_value=1).run_validation(makerspace_id)
            space = gate_local_action(
                actor, action, Makerspace.objects.all(), field="id", pk=makerspace_id, before=_require_inventory,
            )
            require_module(space, "public_inventory")
            qs = qs.filter(makerspace=space)
        elif not rbac.makerspaces_for_action(actor, action):
            # The unfiltered list has no target tenant. Check standing across spaces.
            if has_staff_role(actor) or rbac.has_any_org_authority(actor):
                raise PermissionDenied()
            raise Http404
        return rbac.scope_by_action(actor, action, qs).order_by("name")


class NeedsFixActionSerializer(ExpectedStockCountsSerializer):
    action = serializers.ChoiceField(choices=["repair", "scrap", "shelve"])
    quantity = serializers.IntegerField(min_value=1, max_value=MAX_STOCK_QUANTITY)


class NeedsFixActionView(APIView):
    """Move units onto the shelf, back to available, or out of inventory."""

    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin inventory"],
        summary="Move inventory units to, from, or out of the to-be-fixed shelf",
        request=NeedsFixActionSerializer,
        description="Returns 409 stale_count if any supplied expected count has changed.",
        responses={200: InventoryProductAdminSerializer, **errors(400, 401, 403, 404, 409)},
    )
    def post(self, request, pk, *args, **kwargs):
        product = gate_local_action(
            request.user, rbac.Action.VIEW_INVENTORY, InventoryProduct.objects.select_related("makerspace"),
            pk=pk, before=_require_inventory,
        )
        require_module(product.makerspace, "public_inventory")
        if not rbac.can(request.user, rbac.Action.EDIT_INVENTORY, product.makerspace_id):
            deny_local(request.user, product.makerspace_id)
        serializer = NeedsFixActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            with transaction.atomic():
                lock_makerspaces((product.makerspace_id,), role="write")
                product = InventoryProduct.objects.select_for_update().get(pk=product.pk, makerspace_id=product.makerspace_id)
                check_expected_counts(product, serializer.expected_counts)
                if data["action"] == "repair":
                    locked = availability.repair_from_needs_fix(product, data["quantity"])
                elif data["action"] == "shelve":
                    locked = availability.move_available_to_needs_fix(product, data["quantity"])
                else:
                    locked = availability.scrap_from_needs_fix(product, data["quantity"])
                audit.record(
                    request.user,
                    f"inventory.needs_fix_{data['action']}",
                    makerspace=locked.makerspace,
                    target=locked,
                    meta={"quantity": data["quantity"]},
                )
        except StaleStockCount as exc:
            raise OperationsInvalidTransition(str(exc), code="stale_count") from exc
        except availability.UnitOwnedStock as exc:
            # Decision 1091: an individual item's counts are its units; point at the per-unit fix-shelf action.
            raise TrackingConversionRefused("individual_stock_is_unit_owned", str(exc)) from exc
        except availability.InsufficientStock as exc:
            raise ValidationError(str(exc)) from exc
        return Response(InventoryProductAdminSerializer(locked).data)
