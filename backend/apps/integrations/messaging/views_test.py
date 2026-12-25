"""A diagnostic sends only to the authenticated administrator's own consented phone."""
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from apps.audit.services import record
from apps.integrations import outbound_names
from apps.integrations.notification_cutover import boundary
from apps.openapi_errors import errors
from apps.tenant_migration.gate_runtime import tenant_write
from .projections import PROJECTION_KEYS
from .views_settings import settings_space


class MessagingTestThrottle(UserRateThrottle):
    scope = "messaging_test"
    rate = "5/hour"


class MessagingTestSerializer(serializers.Serializer):
    channel = serializers.ChoiceField(choices=["sms", "whatsapp"])
    feature = serializers.CharField(default="hardware_requests", max_length=64)
    event = serializers.CharField(default="accepted", max_length=64)

    def validate(self, attrs):
        if (attrs["feature"], attrs["event"], "staff") not in PROJECTION_KEYS:
            raise ValidationError(gettext("Select a reviewed staff event for the test template."))
        if self.initial_data.keys() - {"channel", "feature", "event"}:
            raise ValidationError(gettext("Only channel, feature and event are accepted; the recipient is always you."))
        return attrs


class MessagingTestResponseSerializer(serializers.Serializer):
    delivery_id = serializers.IntegerField()
    status = serializers.CharField()
    skip_reason = serializers.CharField()


class MessagingTestView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [MessagingTestThrottle]

    @extend_schema(tags=["Messaging"], summary="Send a test message to myself", request=MessagingTestSerializer,
        description="Diagnostic to your own verified, consented phone. The chosen event must pass feature/matrix, channel, consent, suppression, template and quota gates.", responses={
        202: MessagingTestResponseSerializer, **errors(400, 401, 403, 404, 423, 429, 503)})
    def post(self, request, makerspace_id):
        serializer = MessagingTestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        space = settings_space(request.user, makerspace_id)
        outbound_names.require_window(request.user, space.pk)
        values = serializer.validated_data
        from apps.integrations.notification_diagnostics import queue
        with boundary(), tenant_write(space.pk):
            row, envelope = queue(space, request.user, values["channel"],
                feature=values["feature"], event=values["event"])
            record(request.user, "messaging.test_enqueued", makerspace=space, target=envelope,
                   meta={"fields": ["channel"]})
        return Response({"delivery_id": row.pk if row else 0,
            "status": row.state if row else "skipped", "skip_reason": row.last_error if row else "live_eligibility_changed"}, status=202)
