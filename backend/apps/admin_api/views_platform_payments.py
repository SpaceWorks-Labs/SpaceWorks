from django.conf import settings
from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics

from apps.accounts.reauthentication import require_recent_reauth
from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.admin_api import settings_audit
from apps.admin_api.serializers_payments import (
    PlatformStripeConnectSettingsSerializer,
)
from apps.audit import services as audit
from apps.makerspaces.domain_verification import hosts_other_spaces
from apps.openapi_errors import errors
from apps.payments import closed_sessions
from apps.payments.models import PlatformStripeConnectSettings

_SELF_HOST = "Self-hosted deployment: Stripe Connect is a managed-only surface."


@extend_schema_view(
    get=extend_schema(
        responses={
            200: PlatformStripeConnectSettingsSerializer,
            **errors(401, 403, 404, e404=_SELF_HOST),
        }
    ),
    patch=extend_schema(
        responses={
            200: PlatformStripeConnectSettingsSerializer,
            **errors(400, 401, 403, 404, e404=_SELF_HOST),
        }
    ),
)
@extend_schema(
    tags=["Platform"],
    summary="Retrieve or update platform Stripe Connect settings",
)
class PlatformStripeConnectSettingsView(generics.RetrieveUpdateAPIView):
    serializer_class = PlatformStripeConnectSettingsSerializer
    permission_classes = [IsActiveSuperAdmin]
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        if not hosts_other_spaces():
            raise Http404
        if self.request.method == "PATCH" and getattr(settings, "PLATFORM_SETTINGS_REAUTH_REQUIRED", False):
            require_recent_reauth(self.request)
        return PlatformStripeConnectSettings.load()

    def perform_update(self, serializer):
        # Stripe is asked before the row is locked.
        closed_sessions.release("connect", serializer.instance, serializer.validated_data)
        self._save(serializer)

    @transaction.atomic
    def _save(self, serializer):
        serializer.instance = PlatformStripeConnectSettings.objects.select_for_update().get(pk=serializer.instance.pk)
        requested = set(serializer.validated_data)
        before = settings_audit.snapshot(serializer.instance, requested)
        instance = serializer.save()
        audit.record(
            self.request.user,
            "platform.stripe_connect_settings_updated",
            target=instance,
            meta={"changed_fields": settings_audit.changed_fields(before, instance, requested),
                  "provider": "stripe_connect"},
        )
