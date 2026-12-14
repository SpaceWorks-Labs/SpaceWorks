from django.utils.translation import gettext
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView

from apps.apiclients.throttling import MemberPrincipalRateThrottle
from apps.accounts import rbac
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.guards import require_module_for_servable
from apps.makerspaces.lookup import get_public_makerspace
from apps.openapi import PUBLIC_API_AUTH_PARAMETERS
from .models import InventoryProduct
from .notify_me import subscribe, tenant_watches, unsubscribe


class WatchResponseSerializer(serializers.Serializer):
    subscribed = serializers.BooleanField()


class WatchInputSerializer(serializers.Serializer):
    def validate(self, attrs):
        if self.initial_data:
            raise serializers.ValidationError(gettext("No contact details or other fields are accepted."))
        return attrs


ERRORS = {code: ErrorSerializer for code in (401, 403, 404, 423, 429, 503)}
ERRORS[400] = {"type": "object", "additionalProperties": True}


class PublicInventoryWatchView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [MemberPrincipalRateThrottle]
    throttle_scope = "public_request_submit"

    def product(self, slug, pk):
        space = get_public_makerspace(slug)
        require_module_for_servable(space, "public_inventory")
        if not space.public_inventory_enabled:
            raise ValidationError({"detail": gettext("Public inventory is disabled.")})
        return get_object_or_404(rbac.scope_public_catalogue(
            InventoryProduct.objects.all(), space,
        ).filter(is_public=True, is_archived=False), pk=pk)

    @extend_schema(parameters=PUBLIC_API_AUTH_PARAMETERS, description="Read the signed-in member’s own active stock watch.",
                   responses={200: WatchResponseSerializer, **ERRORS})
    def get(self, request, makerspace_slug, pk):
        from apps.makerspaces.guards import require_feature
        from apps.presence.guard import require_active_member
        from .notifications_p2 import public_availability

        product = self.product(makerspace_slug, pk)
        require_active_member(request.user, product.makerspace)
        require_feature(product.makerspace, "inventory.notify_when_back")
        if not public_availability(product) or product.available_quantity > 0:
            raise ValidationError({"detail": gettext("Stock notifications are unavailable for this item."),
                                   "code": "watch_unavailable"})
        subscribed = tenant_watches(product.makerspace).filter(
            user=request.user, product=product, notified_at__isnull=True,
        ).exists()
        return Response({"subscribed": subscribed}, headers={"Cache-Control": "private, no-store"})

    @extend_schema(request=WatchInputSerializer, parameters=PUBLIC_API_AUTH_PARAMETERS,
                   description="Subscribe once to a public, out-of-stock item with visible availability. Active membership required; no destination fields accepted.",
                   responses={200: WatchResponseSerializer, **ERRORS})
    def post(self, request, makerspace_slug, pk):
        serializer = WatchInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        subscribe(self.product(makerspace_slug, pk), request.user)
        return Response({"subscribed": True})

    @extend_schema(request=None, parameters=PUBLIC_API_AUTH_PARAMETERS, responses={204: None, **ERRORS})
    def delete(self, request, makerspace_slug, pk):
        unsubscribe(self.product(makerspace_slug, pk), request.user)
        return Response(status=204)
