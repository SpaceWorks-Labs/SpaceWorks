"""Station/lease-only replay HTTP boundary; never accepts image bytes."""

import logging

from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.exceptions import (
    APIException, NotFound, ParseError, PermissionDenied, Throttled, UnsupportedMediaType, ValidationError,
)
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.evidence.storage import StorageUnavailable
from apps.hardware_requests.lending_privacy import handover_borrower_id, shown_code
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.hardware_requests.replay_authorization import authenticate
from apps.hardware_requests.replay_execute import execute
from apps.hardware_requests.replay_failures import ReplayFailure
from apps.hardware_requests.replay_prepare import prepare
from apps.hardware_requests.replay_serializers import ReplayEnvelopeSerializer, ReplayResultSerializer
from apps.hardware_requests.replay_throttles import (
    ReplayExecuteThrottle, ReplayPrepareThrottle, ReplayExecuteIpThrottle, ReplayPrepareIpThrottle,
)
from apps.makerspaces.kiosk_station_services import observed_station
from apps.makerspaces.servability import admitting_paused
from apps.makerspaces.station_auth import KioskStationCookieAuthentication
from apps.makerspaces.station_views_public import LEASE_HEADER_PARAM, no_store
from apps.tenant_migration.gate_runtime import assert_write_allowed, boundary_tenant_write
from apps.tenant_migration.gate_errors import SourceMigrationGateError

logger = logging.getLogger(__name__)

ERRORS = {code: OpenApiResponse(ErrorSerializer, description=detail) for code, detail in (
    (400, "Invalid command or target; upload_size_required (declare size in bytes on PUT-only storage), upload_limit or limit_reached."),
    (404, "A required module or feature is turned off (`module_disabled` / `feature_disabled`)."),
    (403, "Station, origin, session, operator lease or live permission refused."),
    (409, "Ownership conflict, expired command, predecessor refusal or concurrent claim."),
    (423, "Tenant migration source gate is closed."),
    (429, "Replay rate limit exceeded."), (503, "Storage or replay temporarily unavailable."),
)}
PARAMETERS = [LEASE_HEADER_PARAM, OpenApiParameter("X-Station-CSRF", str, OpenApiParameter.HEADER, required=True)]


def _operator(identity, envelope):
    return identity.live(envelope["kind"])[2]


def _borrower(envelope, station):
    return lambda: handover_borrower_id(station.makerspace_id, envelope["payload"])


def _shown_result(result, identity, envelope, station):
    context = {"viewer": lambda: _operator(identity, envelope), "makerspace_id": station.makerspace_id,
               "borrower_id": _borrower(envelope, station)}
    return no_store(Response(ReplayResultSerializer(result, context=context).data))


class _ReplayView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = [KioskStationCookieAuthentication]
    parser_classes = [JSONParser]

    def locked_admission_actor(self, targets):
        """Resolve the live operator for a lock notice without dispatching replay."""
        public_token = self.kwargs["public_token"]
        station = observed_station(public_token)
        if station is None or targets != (station.makerspace_id,):
            raise NotFound()
        try:
            identity = authenticate(self.request, station, public_token)
            serializer = ReplayEnvelopeSerializer(data=self.request.data)
            serializer.is_valid(raise_exception=True)
            envelope = serializer.validated_data
            client_command_id = self.kwargs.get("client_command_id")
            if client_command_id is not None and client_command_id != envelope["client_command_id"]:
                raise NotFound()
            # Only the lock notice: a paused space tells its live operator 423, so the handover is kept and sent later.
            with admitting_paused():
                _, _, actor = identity.live(envelope["kind"])
        except (ReplayFailure, ParseError, UnsupportedMediaType):
            raise NotFound() from None
        return actor

    def handle_exception(self, exc):
        if isinstance(exc, SourceMigrationGateError):
            return super().handle_exception(exc)
        if isinstance(exc, Throttled):
            exc = ReplayFailure("rate_limited")
        elif isinstance(exc, (ParseError, UnsupportedMediaType)):
            exc = ReplayFailure("invalid_command")
        elif not isinstance(exc, (ReplayFailure, APIException, StorageUnavailable)):
            logger.error("kiosk_replay_boundary_failure", extra={"error_type": type(exc).__name__})
            exc = ReplayFailure("server_unavailable")
        if isinstance(exc, (ReplayFailure, StorageUnavailable, ValidationError, PermissionDenied)):
            if isinstance(exc, StorageUnavailable):
                exc = ReplayFailure("storage_unavailable")
            elif isinstance(exc, ValidationError):
                if isinstance(exc.detail, dict) and str(exc.detail.get("code")) in {
                    "upload_size_required", "upload_limit", "limit_reached",
                }:
                    return no_store(Response(exc.detail, status=exc.status_code))
                exc = ReplayFailure("invalid_command")
            elif isinstance(exc, PermissionDenied):
                exc = ReplayFailure("session_mismatch")
            return no_store(Response({"code": exc.code, "detail": exc.detail}, status=exc.status))
        return super().handle_exception(exc)


class KioskReplayPrepareView(_ReplayView):
    permission_classes = [AllowAny]
    throttle_classes = [ReplayPrepareThrottle, ReplayPrepareIpThrottle]

    @extend_schema(tags=["Kiosk stations"], summary="Prepare an ordered command and staging evidence upload",
                   description="Requires the path-bound Station cookie, exact Origin/Referer, X-Station-CSRF and signed human lease; no browser login required. Send the identical envelope to execute.",
                   request=ReplayEnvelopeSerializer, parameters=PARAMETERS,
                   responses={200: ReplayResultSerializer, **ERRORS})
    def post(self, request, public_token, *args, **kwargs):
        station = observed_station(public_token)
        if station is None:
            raise ReplayFailure("station_revoked")
        with boundary_tenant_write(station.makerspace_id):
            assert_write_allowed(station.makerspace_id)
            identity = authenticate(request, station, public_token)
            serializer = ReplayEnvelopeSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            envelope = serializer.validated_data
            return _shown_result(prepare(identity, envelope), identity, envelope, station)


class KioskReplayExecuteView(_ReplayView):
    permission_classes = [AllowAny]
    throttle_classes = [ReplayExecuteThrottle, ReplayExecuteIpThrottle]

    @extend_schema(tags=["Kiosk stations"], summary="Execute or recover one prepared handover command",
                   description="Same Station cookie, origin/CSRF and human lease as prepare. Current authority and domain rules are checked again; duplicate success returns stable references.",
                   request=ReplayEnvelopeSerializer, parameters=PARAMETERS,
                   responses={200: ReplayResultSerializer, **ERRORS})
    def post(self, request, public_token, client_command_id, *args, **kwargs):
        station = observed_station(public_token)
        if station is None:
            raise ReplayFailure("station_revoked")
        with boundary_tenant_write(station.makerspace_id):
            assert_write_allowed(station.makerspace_id)
            identity = authenticate(request, station, public_token)
            serializer = ReplayEnvelopeSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            envelope = serializer.validated_data
            if envelope["client_command_id"] != client_command_id:
                raise ReplayFailure("idempotency_conflict")
            try:
                result = execute(identity, envelope)
            except ReplayFailure as exc:
                # The command keeps the exact rule; the operator hears it only if they may manage members
                # or are the borrower.
                shown = shown_code(_operator(identity, envelope), station.makerspace_id, exc.code,
                                   _borrower(envelope, station))
                if shown != exc.code:
                    raise ReplayFailure(shown) from None
                raise
            return _shown_result(result, identity, envelope, station)
