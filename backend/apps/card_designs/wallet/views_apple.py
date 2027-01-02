"""Apple's pass web service (PassKit), mounted at /api/v1/wallet/apple/v1/.

Apple's servers and devices call these with `Authorization: ApplePass <token>`; the
token is checked here against the stored digest (constant time), never logged. There
is no account and no session: `authentication_classes = []`. Each pass names its own
space, so no request crosses tenants.
"""
import hmac
import logging
from datetime import datetime, timezone as dt_timezone

from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from django.utils.http import http_date
from django.utils.translation import gettext
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.constants import PRIVATE_NO_STORE
from apps.makerspaces.servability import is_servable, servable_q
from apps.openapi_errors import errors

from ..models import WalletPass
from .content import closed_space_q
from .credentials import apple_for, digest
from .devices import register_device, unregister_device

TAGS = ["Wallet passes"]
logger = logging.getLogger(__name__)


def _pass(request, pass_type, serial):
    header = request.headers.get("Authorization", "")
    if not header.startswith("ApplePass "):
        return None
    row = WalletPass.objects.filter(serial=serial, platform="apple").select_related("makerspace").first()
    if row is None or not hmac.compare_digest(row.auth_token_digest, digest(header[len("ApplePass "):])):
        return None
    # The pass names its own space, so the Pass Type ID must be the one that space (or the platform) signs with.
    creds = apple_for(row.makerspace_id)
    if creds is None or pass_type != creds.pass_type_id or row.pass_type_id not in ("", creds.pass_type_id):
        return None
    return row


class _Base(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []


class ApplePassRegistrationView(_Base):
    @extend_schema(tags=TAGS, summary="Register a device for pass updates", request=OpenApiTypes.OBJECT,
                   responses={201: None, 200: None, **errors(400, 401)})
    def post(self, request, device, pass_type, serial):
        row = _pass(request, pass_type, serial)
        if row is None:
            return Response(status=401)
        from .devices import PUSH_TOKEN_MAX, PUSH_TOKEN_SHAPE
        push = request.data.get("pushToken") if isinstance(request.data, dict) else None
        if not isinstance(push, str) or len(push) > PUSH_TOKEN_MAX or not PUSH_TOKEN_SHAPE.fullmatch(push):
            raise ValidationError({"detail": gettext("Send a valid push token.")})
        created = register_device(row, device, push)
        return Response(status=201 if created else 200)

    @extend_schema(tags=TAGS, summary="Unregister a device", request=None, responses={200: None, **errors(401)})
    def delete(self, request, device, pass_type, serial):
        row = _pass(request, pass_type, serial)
        if row is None:
            return Response(status=401)
        unregister_device(row, device)
        return Response(status=200)


class ApplePassSerialsView(_Base):
    @extend_schema(tags=TAGS, summary="Serial numbers of this device's passes updated since a tag", request=None,
                   responses={200: OpenApiTypes.OBJECT, 204: None, **errors(400)})
    def get(self, request, device, pass_type):
        rows = WalletPass.objects.filter(devices__device_digest=digest(device), platform="apple",
                                         pass_type_id=pass_type).filter(
            servable_q("makerspace") | closed_space_q() | Q(voided_at__isnull=False))
        since = request.query_params.get("passesUpdatedSince", "")
        if since:
            try:
                if not since.isascii() or not since.isdecimal() or len(since) > 14:
                    raise ValueError
                after = datetime.fromtimestamp(int(since), tz=dt_timezone.utc)
            except (ValueError, OverflowError, OSError):
                raise ValidationError({"detail": gettext("Send a valid pass update tag.")}) from None
            rows = rows.filter(last_updated_at__gt=after)
        # Use a timestamp captured before the query so an update during the read can be seen on the next poll.
        watermark = str(int(timezone.now().timestamp()))
        serials = list(rows.values_list("serial", flat=True))
        if not serials:
            return Response(status=204)
        response = Response({"serialNumbers": serials, "lastUpdated": watermark})
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response


class ApplePassLatestView(_Base):
    @extend_schema(tags=TAGS, summary="The latest version of a pass", request=None,
                   responses={(200, "application/vnd.apple.pkpass"): OpenApiTypes.BINARY, 304: None, **errors(401, 503)})
    def get(self, request, pass_type, serial):
        from ..holders import registered
        from .apple import build_pkpass
        from .content import pass_content
        row = _pass(request, pass_type, serial)
        if row is None:
            return Response(status=401)
        kind = row.holder_kind
        if kind not in registered():
            return Response(status=401)
        from .service import ENDED, update_allowed
        card = getattr(row, kind)
        content = pass_content(kind, card)
        ended = row.voided_at is not None or content["standing"] in ENDED
        if not ended and not is_servable(row.makerspace) or not update_allowed(kind, card, row, content):
            # Decision 329: wallet switched off, so the device keeps the pass it has unless it ended. The same
            # while the space is paused; in an archived space the pass has ended and is sent as void.
            return Response(status=304)
        try:
            data = build_pkpass(row, content)
        except Exception:
            logger.warning("wallet_pass_build_failed", extra={"pass_id": row.pk})
            return Response({"code": "wallet_pass_build_failed", "detail": gettext("The pass is temporarily unavailable.")},
                            status=503)
        response = HttpResponse(data, content_type="application/vnd.apple.pkpass")
        response["Last-Modified"] = http_date(row.last_updated_at.timestamp())
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response


class ApplePassLogView(_Base):
    @extend_schema(tags=TAGS, summary="Device error log (accepted and dropped)", request=OpenApiTypes.OBJECT,
                   responses={200: None})
    def post(self, request):
        # Apple's diagnostics can echo URLs and tokens; nothing is stored or logged.
        return Response(status=200)
