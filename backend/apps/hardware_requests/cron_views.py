from django.conf import settings
from django.http import Http404
from django.utils.crypto import constant_time_compare
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.ip_rules import parse_address
from apps.hardware_requests.services_return_reminders import run_return_reminders
from apps.operations.sweep_isolation import fails_once


ReturnReminderCronResponseSerializer = inline_serializer(
    name="ReturnReminderCronResponse",
    fields={
        "sent": serializers.IntegerField(),
        "skipped": serializers.IntegerField(),
    },
)


def _secret_is_safe_in_transit(request):
    """HTTPS, or a scheduler inside the deployment talking straight to the backend port.

    `api/v1/internal/` skips the HTTPS redirect for in-network callers, so a scheduler set up with `http://` from
    outside would otherwise keep working and send the secret in the clear (aud-security P2-F20).
    """
    if request.is_secure():
        return True
    if request.headers.get("X-Forwarded-For") or request.headers.get("X-Forwarded-Proto"):
        return False
    peer = parse_address(request.META.get("REMOTE_ADDR"))
    return peer is not None and (peer.is_private or peer.is_loopback)


class ReturnReminderCronView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    @extend_schema(
        tags=["Health"],
        summary="Run return reminders",
        auth=[],
        request=None,
        responses={
            200: OpenApiResponse(
                response=ReturnReminderCronResponseSerializer,
                description="Return reminder run result.",
            ),
            403: OpenApiResponse(description="Invalid cron secret, or a request from outside the deployment without HTTPS."),
            404: OpenApiResponse(description="Cron endpoint is not configured."),
        },
    )
    def post(self, request):
        secret = settings.CRON_SECRET
        if not secret:
            raise Http404()
        provided = request.headers.get("X-Cron-Secret", "")
        # constant_time_compare encodes both sides, so a non-ASCII header is a plain
        # mismatch (403) rather than the TypeError -> 500 that compare_digest(str, str)
        # raises on any character outside ASCII.
        if not _secret_is_safe_in_transit(request) or not constant_time_compare(provided, secret):
            return Response(status=403)
        # The caller gets its counts. What failed is logged and told; the claims keep a second call from mailing twice.
        with fails_once(raising=False):
            result = run_return_reminders()
        return Response(result, status=200)
