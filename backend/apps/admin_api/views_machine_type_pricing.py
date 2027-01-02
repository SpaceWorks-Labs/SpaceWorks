from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.lock_order import lock_makerspace
from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.serializers_machine_type_pricing import (
    MachineTypePricingListSerializer, MachineTypePricingSerializer, MachineTypePricingSetSerializer,
)
from apps.audit import services as audit
from apps.machines.models import MachineType, MakerspaceMachineTypePricing
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.models import Makerspace
from apps.payments.models import MakerspacePaymentSettings
from apps.payments.price_drop.preview import PREVIEW_PARAMETER, previewable


def _authorize(actor, makerspace_id):
    require_module(makerspace_id, "machines")
    if not rbac.is_space_manager_identity(actor, makerspace_id):
        raise PermissionDenied()


def _types(makerspace_id):
    return MachineType.objects.filter(Q(makerspace__isnull=True) | Q(makerspace_id=makerspace_id))


class PriceStale(APIException):
    status_code = status.HTTP_409_CONFLICT

    def __init__(self):
        super().__init__({"code": "stale_version", "detail": gettext(
            "Someone changed this price while you were editing. Check the latest price, then save again.")}, "stale_version")


class MachineTypePricingListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin machines"], summary="List makerspace machine-type pricing", responses={200: MachineTypePricingListSerializer, 403: OpenApiResponse(description="Space-manager identity required.")})
    def get(self, request, makerspace_id):
        _authorize(request.user, makerspace_id)
        machine_types = list(_types(makerspace_id).only("id"))
        pricing_by_type = {row.machine_type_id: row for row in MakerspaceMachineTypePricing.objects.filter(makerspace_id=makerspace_id, machine_type_id__in=[row.pk for row in machine_types])}
        rows = [pricing_by_type.get(row.pk) or MakerspaceMachineTypePricing(makerspace_id=makerspace_id, machine_type_id=row.pk) for row in machine_types]
        makerspace = get_object_or_404(Makerspace.objects.all(), pk=makerspace_id)
        return Response({"currency": MakerspacePaymentSettings.for_makerspace(makerspace).default_currency, "results": MachineTypePricingSerializer(rows, many=True).data})


class MachineTypePricingDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin machines"], summary="Set makerspace machine-type pricing", request=MachineTypePricingSetSerializer, parameters=[PREVIEW_PARAMETER], responses={200: MachineTypePricingSerializer, 400: OpenApiResponse(description="Invalid price."), 403: OpenApiResponse(description="Space-manager identity required."), 404: OpenApiResponse(description="Machine type not found."), 409: OpenApiResponse(description="`stale_version`: `expected_updated_at` is no longer the stored one; nothing is saved.")})
    @previewable
    def put(self, request, makerspace_id, machine_type_id):
        _authorize(request.user, makerspace_id)
        require_space_wide(request.user, makerspace_id, rbac.Action.MANAGE_MAKERSPACE)  # decision 2252: a price
        machine_type = get_object_or_404(_types(makerspace_id), pk=machine_type_id)
        serializer = MachineTypePricingSetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = dict(serializer.validated_data)
        checked, expected = "expected_updated_at" in values, values.pop("expected_updated_at", None)
        with transaction.atomic():
            # The space first: the audit entry and the price-drop cases below take it after this row.
            lock_makerspace(makerspace_id, role="write", no_key=True)
            row, created = MakerspaceMachineTypePricing.objects.select_for_update().get_or_create(
                makerspace_id=makerspace_id, machine_type=machine_type,
                defaults={**values, "created_by": request.user, "updated_by": request.user},
            )
            if checked and expected != (None if created else row.updated_at):
                raise PriceStale()
            if not created:
                for field, value in values.items():
                    setattr(row, field, value)
                row.updated_by = request.user
                row.save(update_fields=[*values, "updated_by", "updated_at"])
            audit.record(request.user, "machine_type_pricing.set" if created else "machine_type_pricing.updated", makerspace=row.makerspace, target=row, target_type="machine_type_pricing", meta={"machine_type_id": machine_type.pk, "payment_enabled": row.payment_enabled, "rate_per_unit": str(row.rate_per_unit), "flat_fee": str(row.flat_fee)})
            # Lane L24: a lowered type price opens refund cases for prepaid jobs not yet started.
            from apps.payments.price_drop.triggers import after_machine_price
            after_machine_price(request.user, row.makerspace, row)
        return Response(MachineTypePricingSerializer(row).data)
