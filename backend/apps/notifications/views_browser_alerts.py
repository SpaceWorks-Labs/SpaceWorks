"""Browser-notification opt-in per person per space (X38). 404 while `notifications.web_push` is off."""

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from apps.integrations.reminder_routing import lock_notification_makerspaces
from apps.audit import services as audit
from apps.makerspaces.platform import feature_enabled
from apps.openapi_errors import errors
from apps.tenant_migration.gate_runtime import tenant_write

from .access import personal_space
from .browser_alerts import FEATURE, allowed_endpoint, configured, endpoint_hash, public_key
from .models_browser_alerts import BrowserAlertSubscription


ACTIVE_BROWSER_SUBSCRIPTION_LIMIT = 20


def subscription_limits_enabled():
    return getattr(settings, "WEB_PUSH_BROWSER_SUBSCRIPTION_LIMITS_ENABLED", True)


class BrowserAlertSubscribeThrottle(UserRateThrottle):
    scope = "browser-alert-subscribe"

    def get_rate(self):
        return "30/hour"


class BrowserAlertKeySerializer(serializers.Serializer):
    configured = serializers.BooleanField()
    public_key = serializers.CharField(allow_blank=True, help_text="VAPID applicationServerKey (base64url).")


class SubscriptionKeysSerializer(serializers.Serializer):
    p256dh = serializers.RegexField(r"^[A-Za-z0-9_-]{80,100}$")
    auth = serializers.RegexField(r"^[A-Za-z0-9_-]{16,32}$")


class SubscriptionWriteSerializer(serializers.Serializer):
    endpoint = serializers.URLField(max_length=1024)
    keys = SubscriptionKeysSerializer(required=False)


class SubscriptionStateSerializer(serializers.Serializer):
    subscribed_browsers = serializers.IntegerField(min_value=0)


class SubscriptionRemovedSerializer(SubscriptionStateSerializer):
    endpoint_in_use = serializers.BooleanField(help_text=(
        "Whether this endpoint is still subscribed in any space for any account. Only when false may the browser "
        "release its push subscription; while true another space or account still uses it."))


def endpoint_in_use(endpoint):
    """Decision 2097 (line-web-03-r3 F4): one yes/no across spaces and accounts. Presenting the endpoint proves
    possession of it, and nothing about the other subscriptions crosses the tenant line but this boolean."""
    from apps.tenant_rls.context import capability_context
    with capability_context("notification_fanout", label="browser_alerts.endpoint_in_use"):
        return BrowserAlertSubscription.objects.filter(
            endpoint_sha256=endpoint_hash(endpoint), revoked_at__isnull=True).exists()


class BrowserAlertKeyView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="Read the browser push public key", tags=["Personal notifications"], responses={200: BrowserAlertKeySerializer, **errors(401)})
    def get(self, request):
        return Response({"configured": configured(), "public_key": public_key()})


class BrowserAlertSubscriptionView(APIView):
    permission_classes = [IsAuthenticated]

    def get_throttles(self):
        throttles = super().get_throttles()
        if self.request.method == "POST" and subscription_limits_enabled():
            throttles.append(BrowserAlertSubscribeThrottle())
        return throttles

    def space(self, request, makerspace_id):
        space = personal_space(request.user, makerspace_id)
        if not feature_enabled(space, FEATURE) or not configured():
            raise NotFound()
        return space

    def _active_count(self, request, space):
        return BrowserAlertSubscription.objects.filter(
            makerspace=space, user=request.user, revoked_at__isnull=True,
        ).count()

    def _state(self, request, space):
        return Response({"subscribed_browsers": self._active_count(request, space)})

    @extend_schema(summary="Read browser push subscriptions", tags=["Personal notifications"], responses={200: SubscriptionStateSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id):
        return self._state(request, self.space(request, makerspace_id))

    @extend_schema(summary="Subscribe this browser to push alerts", tags=["Personal notifications"], request=SubscriptionWriteSerializer,
                   responses={200: SubscriptionStateSerializer, **errors(400, 401, 403, 404, 429)},
                   description="Opt this browser in. Only public push services are accepted as endpoints. "
                               "At most 20 browsers stay subscribed per person and space (a 21st distinct endpoint "
                               "answers 400 on `endpoint`; re-sending an existing one is allowed) and subscribing "
                               "is limited to 30 calls an hour (429).")
    def post(self, request, makerspace_id):
        space = self.space(request, makerspace_id)
        payload = SubscriptionWriteSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        if not allowed_endpoint(data["endpoint"]) or "keys" not in data:
            raise ValidationError({"endpoint": gettext("Use a browser push subscription from a supported browser.")})
        limit_subscriptions = subscription_limits_enabled()
        with tenant_write(space.pk):
            lock_notification_makerspaces((space.pk,), role="write", serialize=limit_subscriptions)
            # fix839: lock the existing row; if two first-time subscribes race, the unique constraint decides
            # and the loser re-reads the winner's row under lock instead of failing with a 500.
            identity = {"makerspace": space, "user": request.user, "endpoint_sha256": endpoint_hash(data["endpoint"])}
            mine = BrowserAlertSubscription.objects.filter(**identity)
            for attempt in (1, 2):
                row = mine.select_for_update().first()
                if (limit_subscriptions and (row is None or row.revoked_at is not None)
                        and self._active_count(request, space) >= ACTIVE_BROWSER_SUBSCRIPTION_LIMIT):
                    raise ValidationError({"endpoint": gettext("Limit reached")})
                if row is None:
                    row = BrowserAlertSubscription(**identity)
                row.set_secrets(data["endpoint"], data["keys"]["auth"])
                row.p256dh, row.revoked_at, row.failures = data["keys"]["p256dh"], None, 0
                try:
                    with transaction.atomic():
                        row.save()
                    break
                except IntegrityError:
                    if attempt == 2:
                        raise
            audit.record(request.user, "notification.browser_alert_subscribed", makerspace=space, target=space)
        return self._state(request, space)

    @extend_schema(summary="Unsubscribe this browser from push alerts", tags=["Personal notifications"], request=SubscriptionWriteSerializer,
                   responses={200: SubscriptionRemovedSerializer, **errors(400, 401, 403, 404)},
                   description="Opt this browser out (send the same endpoint). `endpoint_in_use` says whether the "
                               "endpoint is still subscribed elsewhere; the browser releases its push subscription "
                               "only when it is false.")
    def delete(self, request, makerspace_id):
        space = self.space(request, makerspace_id)
        payload = SubscriptionWriteSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        with tenant_write(space.pk):
            lock_notification_makerspaces((space.pk,), role="write")
            BrowserAlertSubscription.objects.filter(
                makerspace=space, user=request.user, endpoint_sha256=endpoint_hash(payload.validated_data["endpoint"]),
                revoked_at__isnull=True).update(revoked_at=timezone.now())
            audit.record(request.user, "notification.browser_alert_unsubscribed", makerspace=space, target=space)
            in_use = endpoint_in_use(payload.validated_data["endpoint"])
        return Response({"subscribed_browsers": self._active_count(request, space), "endpoint_in_use": in_use})
