import logging
from ipaddress import ip_address
from time import monotonic

from django.db import DatabaseError
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.openapi_errors import errors
from apps.operations.serializers import GenericObjectSerializer, HealthSerializer, ReadinessSerializer
from apps.operations.serializers_health import ReadinessFailureSerializer
from config.client_ip import client_network, get_throttle_client_ip


# A full readiness scan reads every encrypted row when PII encryption is on, and probes come every few
# seconds. Only a success is remembered, per process.
ENCRYPTION_READY_SECONDS = 60
_encryption_ready_until = 0.0

logger = logging.getLogger(__name__)
# The failure last logged by this process: probes come every few seconds, so only a change is written.
_unavailable = None


def _assert_encryption_ready():
    from apps.encryption.readiness import assert_ready

    global _encryption_ready_until
    now = monotonic()
    if now < _encryption_ready_until:
        return
    assert_ready()
    _encryption_ready_until = now + ENCRYPTION_READY_SECONDS


def _log_unavailable(exc):
    """One record per change of state. These three types carry fixed or marker messages, never personal data."""
    global _unavailable
    current = None if exc is None else (type(exc).__name__, str(exc))
    if current is not None and current != _unavailable:
        logger.error("readiness_unavailable", extra={"error_class": current[0], "reason": current[1]})
    _unavailable = current


class ReadinessThrottle(SimpleRateThrottle):
    scope = "readiness"
    THROTTLE_RATES = {"readiness": "60/min"}

    def get_cache_key(self, request, view):
        meta = request.META
        forwarded = any(meta.get(header) for header in (
            "HTTP_FORWARDED", "HTTP_X_FORWARDED_FOR", "HTTP_X_FORWARDED_HOST",
            "HTTP_X_FORWARDED_PROTO", "HTTP_X_REAL_IP",
        ))
        try:
            loopback = ip_address(meta.get("REMOTE_ADDR", "")).is_loopback
        except ValueError:
            loopback = False
        if loopback and not forwarded:
            return None
        return self.cache_format % {"scope": self.scope, "ident": client_network(get_throttle_client_ip(request))}


class HealthView(APIView):
    permission_classes = [AllowAny]
    serializer_class = GenericObjectSerializer

    @extend_schema(
        tags=["Health"],
        summary="Health check",
        request=None,
        responses={
            200: HealthSerializer,
            **errors(400, 401, 503, e503="The recovery gate is closed: the database is unreachable or a restore is running."),
        },
    )
    def get(self, request, *args, **kwargs):
        return Response({"status": "ok"})


class ReadinessView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ReadinessThrottle]
    serializer_class = GenericObjectSerializer

    @extend_schema(
        tags=["Health"],
        summary="Readiness check",
        request=None,
        responses={
            200: ReadinessSerializer,
            **errors(400, 401, 429),
            503: OpenApiResponse(ReadinessFailureSerializer, description="A required deployment service is unavailable."),
        },
    )
    def get(self, request, *args, **kwargs):
        from django.conf import settings
        from apps.backup.host_readiness import HostReadinessError, assert_host_ready
        from apps.backup.managed.admission import ManagedAdmissionError
        from apps.encryption.crypto import PiiUnavailable

        try:
            assert_host_ready(settings.SPACEWORKS_HOST_MARKER_PATH)
            if settings.SPACEWORKS_DEPLOYMENT_MODE == "managed":
                from .cloud_runtime import check, assert_scheduler_adapters_ready
                check()
                assert_scheduler_adapters_ready()
            _assert_encryption_ready()
        except (HostReadinessError, ManagedAdmissionError, PiiUnavailable) as exc:
            _log_unavailable(exc)
            payload = {"status": "unavailable", "code": "readiness_unavailable"}
            if _may_read_readiness_detail(request):
                payload["detail"] = str(exc)
            return Response(
                payload, headers={"Cache-Control": "no-store"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        _log_unavailable(None)
        from .operator_alerts import check as check_operator_alerts
        check_operator_alerts()  # the container's probe keeps watching when the scheduler has stopped
        return Response({"status": "ready", "database": "ok"})


def _may_read_readiness_detail(request):
    from apps.accounts.platform_authority import is_platform_superadmin
    from apps.accounts.staff_identity import has_staff_role, require_staff_mfa
    from apps.admin_api.permissions import active_user

    actor = request.user
    if not active_user(actor):
        return False
    try:
        if not (is_platform_superadmin(actor) or has_staff_role(actor)):
            return False
        require_staff_mfa(actor, request.auth, route="readiness")
    except (APIException, DatabaseError):
        return False
    return True
