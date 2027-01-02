"""PIN-station badge routes (parity E-B2): a station prints the saved badge and reports it.

Same station cookie and origin check as the roster and sync routes. The station never edits a design, never
rotates a credential, and only serves confirmed registrants of the event it is bound to.
"""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from apps.hardware_requests.exceptions import ErrorSerializer

from . import badge_desk, badge_prints
from .models import EventRegistration
from .serializers_badge_prints import BadgeReceiptBatchSerializer, BadgeReceiptResultSerializer, StationBadgeSerializer
from .views_checkin_station import GENERIC_ERROR, _StationCookieView
from apps.constants import PRIVATE_NO_STORE

TAGS = ["Event check-in stations"]


def _station_standing(view, request, public_token, event, credential, session):
    """The station cookie, credential version and event binding, re-proved on the freshly locked event."""
    def revalidate(fresh):
        current, live_credential, live_session = view.station_session(request, public_token)
        if (current.pk != fresh.pk or live_session != session
                or (live_credential.pk, live_credential.version) != (credential.pk, credential.version)):
            raise PermissionDenied()
    return revalidate


class EventStationBadgeView(_StationCookieView):
    @extend_schema(
        tags=TAGS, summary="The saved badge design and one registrant's badge row for the PIN station",
        description="A print start: counts against `event_badge_prints_monthly` and answers 409 once it is used up.",
        request=None, responses={200: StationBadgeSerializer, 403: GENERIC_ERROR, 404: GENERIC_ERROR, 409: GENERIC_ERROR})
    def get(self, request, public_token, registration_id, *args, **kwargs):
        event, credential, session = self.station_session(request, public_token)
        from .id_cards import require_live_output
        require_live_output(event)
        badge_prints.require_desk_print(event)
        registration = get_object_or_404(EventRegistration.objects.select_related("event__makerspace"),
                                         pk=registration_id, event=event,
                                         status__in=("registered", "attended"))
        if registration.event_id != event.pk:
            raise NotFound()
        badge_prints.check_print_start(event)
        from apps.encryption.events_admission import grant_scope
        from .services_capabilities import admit_capabilities
        # The badge row carries the registrant's private name and photo: read it under a live read admission
        # bound to this station's own standing (R26-3), never a staff grant.
        station_standing = _station_standing(self, request, public_token, event, credential, session)
        def revalidate(fresh):
            station_standing(fresh)
            require_live_output(fresh)
        with grant_scope():
            admit_capabilities(event, "services_capabilities.authority_read", actor=None, revalidate=revalidate)
            response = Response(badge_desk.desk_payload(event, registration=registration))
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response


class EventStationBadgeReceiptsView(_StationCookieView):
    @extend_schema(
        tags=TAGS, summary="Report badges printed at the PIN station (idempotent by operation_id)",
        request=BadgeReceiptBatchSerializer,
        responses={200: BadgeReceiptResultSerializer, 400: GENERIC_ERROR, 403: GENERIC_ERROR,
                   404: GENERIC_ERROR,
                   409: OpenApiResponse(ErrorSerializer, description="operation_conflict: receipt intent changed for this operation_id.")})
    def post(self, request, public_token, *args, **kwargs):
        event, _credential, _session = self.station_session(request, public_token)
        badge_prints.require_desk_print(event)
        data = BadgeReceiptBatchSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        source_revalidate = _station_standing(self, request, public_token, event, _credential, _session)
        recorded, duplicates = badge_prints.record_receipts(event, data.validated_data["receipts"], actor=None,
                                                            method="station", source_revalidate=source_revalidate)
        return Response({"recorded": recorded, "duplicates": duplicates})
