from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.bare_lookup import get_or_bare_404
from apps.admin_api.permissions import IsActiveStaff, deny_local, require_action
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.warranty.serializers import WarrantySerializer, WarrantyUpsertSerializer
from apps.warranty.views_report import MakerspaceWarrantyReportView
from apps.warranty.access import (
    resolve_asset_host,
    resolve_machine_host,
)
from apps.makerspaces.guards import require_module
from apps.makerspaces.folded_capabilities import INVENTORY_WARRANTY, MACHINES_WARRANTY, require_capability
from apps.machines import access as machine_access
from apps.warranty.models import Warranty
from apps.warranty.services import upsert_warranty


# 404 also when the host's warranty switch (inventory.warranty / machines.warranty) is off.
ERRORS = {401: ErrorSerializer, 403: ErrorSerializer, 404: ErrorSerializer}
# DRF renders `Response(None)` as a 200 with an empty body, not as `null`: clients must accept it.
WARRANTY_OR_EMPTY = OpenApiResponse(WarrantySerializer, description="The warranty, or an empty body when none is recorded.")


class AssetWarrantyView(APIView):
    permission_classes = [IsActiveStaff]

    def _asset(self, request, pk):
        asset = resolve_asset_host(request.user, pk)
        require_action(request.user, rbac.Action.EDIT_INVENTORY, asset.makerspace_id)
        require_module(asset.makerspace_id, "staff_admin")
        require_capability(asset.makerspace_id, INVENTORY_WARRANTY)
        return asset

    @extend_schema(
        tags=["Admin warranty"],
        summary="Retrieve warranty details for an inventory asset",
        responses={200: WARRANTY_OR_EMPTY, **ERRORS},
    )
    def get(self, request, pk, *args, **kwargs):
        asset = self._asset(request, pk)
        warranty = _asset_warranty(asset)
        if warranty is None:
            return Response(None)
        return Response(WarrantySerializer(warranty).data)

    @extend_schema(
        tags=["Admin warranty"],
        summary="Create or update warranty details for an inventory asset",
        request=WarrantyUpsertSerializer,
        responses={
            200: WarrantySerializer,
            400: OpenApiResponse(description="Invalid warranty details."),
            **ERRORS,
        },
    )
    def put(self, request, pk, *args, **kwargs):
        asset = self._asset(request, pk)
        serializer = WarrantyUpsertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        warranty, _ = upsert_warranty(
            request.user, asset=asset, data=serializer.validated_data,
        )
        return Response(WarrantySerializer(_reload_warranty(warranty)).data)


class MachineWarrantyView(APIView):
    permission_classes = [IsActiveStaff]

    def _machine(self, request, pk):
        machine = resolve_machine_host(request.user, pk)
        if not machine_access.can_manage_machine(request.user, machine):
            # 593/733: staff standing without machine authority is 403 (after the capability switch); no standing is 404.
            deny_local(request.user, machine.makerspace_id,
                       before=lambda space_id: require_capability(space_id, MACHINES_WARRANTY))
        require_capability(machine.makerspace_id, MACHINES_WARRANTY)
        return machine

    @extend_schema(
        tags=["Admin warranty"],
        summary="Retrieve warranty details for a machine",
        description="A missing or foreign machine returns 404 not_found; staff of the space who cannot manage this machine (outside their scope) get 403 permission_denied.",
        responses={200: WARRANTY_OR_EMPTY, **ERRORS},
    )
    def get(self, request, pk, *args, **kwargs):
        machine = self._machine(request, pk)
        warranty = _machine_warranty(machine)
        if warranty is None:
            return Response(None)
        return Response(WarrantySerializer(warranty).data)

    @extend_schema(
        tags=["Admin warranty"],
        summary="Create or update warranty details for a machine",
        description="A missing or foreign machine returns 404 not_found; staff of the space who cannot manage this machine (outside their scope) get 403 permission_denied.",
        request=WarrantyUpsertSerializer,
        responses={
            200: WarrantySerializer,
            400: OpenApiResponse(description="Invalid warranty details."),
            **ERRORS,
        },
    )
    def put(self, request, pk, *args, **kwargs):
        machine = self._machine(request, pk)
        serializer = WarrantyUpsertSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        warranty, _ = upsert_warranty(
            request.user, machine=machine, data=serializer.validated_data,
        )
        return Response(WarrantySerializer(_reload_warranty(warranty)).data)


def _asset_warranty(asset):
    return _host_warranty("asset", asset)



def _machine_warranty(machine):
    return _host_warranty("machine", machine)


def _host_warranty(host_kind, host):
    return (
        Warranty.objects.select_related("asset", "machine")
        .prefetch_related("documents")
        .filter(makerspace_id=host.makerspace_id, **{host_kind: host})
        .first()
    )


def _reload_warranty(warranty):
    return get_or_bare_404(
        Warranty.objects.select_related("asset", "machine")
        .prefetch_related("documents"), pk=warranty.pk, makerspace_id=warranty.makerspace_id,
    )


__all__ = [
    "AssetWarrantyView",
    "MachineWarrantyView",
    "MakerspaceWarrantyReportView",
]
