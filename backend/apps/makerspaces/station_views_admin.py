"""Admin lifecycle for kiosk scanner/handover Stations (MANAGE_MAKERSPACE scoped)."""

from urllib.parse import quote

from django.conf import settings
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.tenant_refusal import has_standing
from apps.admin_api.list_options import StaffListPagination
from apps.admin_api.permissions import IsActiveStaff, gate_local_action, require_action
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces import kiosk_station_services as services
from apps.makerspaces.guards import require_feature
from apps.makerspaces.kiosk_station_throttles import KioskStationRevealThrottle
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.models import Makerspace
from apps.makerspaces.models_stations import Station, StationCredential
from apps.makerspaces.servability import servable_queryset
from apps.makerspaces.station_serializers import (
    KioskStationCreateSerializer,
    KioskStationPageSerializer,
    KioskStationRevealResponseSerializer,
    KioskStationRevealSerializer,
    KioskStationSecretSerializer,
    KioskStationSerializer,
)
from apps.constants import PRIVATE_NO_STORE


ERRORS = {
    400: OpenApiResponse(ErrorSerializer, description="Invalid request."),
    403: OpenApiResponse(ErrorSerializer, description="Makerspace access or step-up denied."),
    404: OpenApiResponse(ErrorSerializer, description="Station not found, or the feature is turned off."),
    409: OpenApiResponse(ErrorSerializer, description="Rotate the PIN instead of revealing."),
    429: OpenApiResponse(ErrorSerializer, description="Request rate limit exceeded."),
    503: OpenApiResponse(ErrorSerializer, description="Credential secrets are unavailable."),
}
TAGS = ["Admin kiosk stations"]


def station_url(makerspace, public_token):
    token = quote(str(public_token))
    if makerspace.frontend_domain and makerspace.frontend_domain_status == "verified":
        return f"https://{makerspace.frontend_domain}/kiosk/{token}"
    base = (settings.PUBLIC_APP_BASE_URL or "http://localhost:5000").rstrip("/")
    return f"{base}/m/{quote(makerspace.slug)}/kiosk/{token}"


def _payload(station, credential=None, pin=None):
    if credential is None:
        credential = StationCredential.objects.filter(station=station).first()
    data = {
        "id": station.pk, "name": station.name, "kind": station.kind,
        "enabled": bool(credential and credential.is_enabled),
        "public_token": credential.public_token if credential else None,
        "version": credential.version if credential else None,
        "station_url": (
            station_url(station.makerspace, credential.public_token) if credential else None
        ),
        "rotated_at": credential.rotated_at if credential else None,
        "created_at": station.created_at,
    }
    if pin is not None:
        data["pin"] = pin
    return data


def _no_store(response):
    response["Cache-Control"] = PRIVATE_NO_STORE
    response["Pragma"] = "no-cache"
    return response


def _managed_makerspace(user, makerspace_id):
    # The tenant-addressed route preserves the local refusal for members of this space.
    if not has_standing(user, makerspace_id):
        raise Http404
    makerspace = get_object_or_404(servable_queryset(), pk=makerspace_id)
    require_feature(makerspace, services.KIOSK_FEATURE)
    require_action(user, rbac.Action.MANAGE_MAKERSPACE, makerspace.pk)
    return makerspace


def _managed_station(user, pk, *, write=True):
    # 1169: a station of a space the caller has no staff standing in is the same 404 as a missing one (it used to be a
    # 403, an id-existence oracle); staff of the space without the action get the exact 403, after the feature gate.
    # A station and its PIN serve every unit: staff limited to one only read the list (decision 2252).
    station = gate_local_action(
        user, rbac.Action.MANAGE_MAKERSPACE,
        Station.objects.select_related("makerspace").filter(kind__in=services.KIOSK_KINDS), pk=pk,
        before=lambda space_id: require_feature(Makerspace.objects.get(pk=space_id), services.KIOSK_FEATURE),
    )
    require_feature(station.makerspace, services.KIOSK_FEATURE)
    if write:
        require_space_wide(user, station.makerspace_id, rbac.Action.MANAGE_MAKERSPACE)
    return station


class KioskStationListCreateView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(operation_id="api_v1_admin_makerspace_kiosk_stations_list",
                   tags=TAGS, summary="List kiosk Stations", request=None,
                   parameters=[OpenApiParameter("page", int, description="Page number, 24 stations each.")],
                   responses={200: KioskStationPageSerializer, **ERRORS})
    def get(self, request, makerspace_id, *args, **kwargs):
        makerspace = _managed_makerspace(request.user, makerspace_id)
        stations = Station.objects.filter(
            makerspace=makerspace, kind__in=services.KIOSK_KINDS
        ).select_related("makerspace").order_by("pk")
        paginator = StaffListPagination()
        rows = [_payload(station) for station in paginator.paginate_queryset(stations, request, view=self)]
        return _no_store(paginator.get_paginated_response(KioskStationSerializer(rows, many=True).data))

    @extend_schema(tags=TAGS, summary="Create a kiosk Station and its first PIN",
                   request=KioskStationCreateSerializer,
                   responses={201: KioskStationSecretSerializer, **ERRORS})
    def post(self, request, makerspace_id, *args, **kwargs):
        makerspace = _managed_makerspace(request.user, makerspace_id)
        require_space_wide(request.user, makerspace.pk, rbac.Action.MANAGE_MAKERSPACE)
        serializer = KioskStationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        station, credential, pin = services.create_station(
            makerspace, actor=request.user, **serializer.validated_data,
        )
        data = KioskStationSecretSerializer(_payload(station, credential, pin)).data
        return _no_store(Response(data, status=status.HTTP_201_CREATED))


class KioskStationDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Read one kiosk Station without its PIN",
                   request=None, responses={200: KioskStationSerializer, **ERRORS})
    def get(self, request, pk, *args, **kwargs):
        station = _managed_station(request.user, pk, write=False)
        return _no_store(Response(KioskStationSerializer(_payload(station)).data))

    @extend_schema(tags=TAGS, summary="Disable a kiosk Station and revoke its leases",
                   request=None, responses={200: KioskStationSerializer, **ERRORS})
    def delete(self, request, pk, *args, **kwargs):
        station = _managed_station(request.user, pk)
        credential = services.disable(station, actor=request.user)
        return _no_store(Response(KioskStationSerializer(_payload(station, credential)).data))


class KioskStationRotateView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Rotate a kiosk Station PIN (re-enables it)",
                   request=None, responses={200: KioskStationSecretSerializer, **ERRORS})
    def post(self, request, pk, *args, **kwargs):
        station = _managed_station(request.user, pk)
        credential, pin = services.rotate(station, actor=request.user)
        data = KioskStationSecretSerializer(_payload(station, credential, pin)).data
        return _no_store(Response(data))


class KioskStationRevealView(APIView):
    permission_classes = [IsActiveStaff]
    throttle_classes = [KioskStationRevealThrottle]

    @extend_schema(tags=TAGS, summary="Reveal a kiosk Station PIN after password step-up",
                   request=KioskStationRevealSerializer,
                   responses={200: KioskStationRevealResponseSerializer, **ERRORS})
    def post(self, request, pk, *args, **kwargs):
        station = _managed_station(request.user, pk)
        serializer = KioskStationRevealSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        credential, pin = services.reveal(
            station, actor=request.user,
            current_password=serializer.validated_data["current_password"],
        )
        data = KioskStationRevealResponseSerializer(
            {"pin": pin, "version": credential.version}
        ).data
        return _no_store(Response(data))
