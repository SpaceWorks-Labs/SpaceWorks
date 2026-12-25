"""POST platform/email-settings/test: one message through the platform's own mail account (persona-fx-backup F6).

It goes to the signed-in superadmin's own address only, so it cannot be used to send mail to anybody else.
"""
from django.core.exceptions import ValidationError
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.integrations.email import email_enabled
from apps.integrations.mail_providers.probe import probe_mail
from apps.openapi_errors import errors


class PlatformEmailTestThrottle(UserRateThrottle):
    scope = "platform_email_test"
    rate = "10/hour"


class PlatformEmailTestResultSerializer(serializers.Serializer):
    accepted = serializers.BooleanField()
    code = serializers.ChoiceField(choices=(
        "provider_accepted", "email_not_configured", "email_probe_not_accepted", "no_account_email"))


class PlatformEmailTestView(APIView):
    permission_classes = [IsActiveSuperAdmin]
    throttle_classes = [PlatformEmailTestThrottle]
    http_method_names = ["post", "options"]

    @extend_schema(tags=["Platform"], summary="Send a test message through platform email to yourself", request=None,
                   responses={200: PlatformEmailTestResultSerializer, 422: PlatformEmailTestResultSerializer,
                              **errors(401, 403, 429)})
    def post(self, request):
        code, accepted = self._probe(request.user)
        return Response({"accepted": accepted, "code": code},
                        status=status.HTTP_200_OK if accepted else status.HTTP_422_UNPROCESSABLE_ENTITY)

    @staticmethod
    def _probe(user):
        if not email_enabled():
            return "email_not_configured", False
        try:
            result = probe_mail(actor=user, recipient=(user.email or "").strip())
        except ValidationError:
            return "no_account_email", False
        return result.code, result.accepted
