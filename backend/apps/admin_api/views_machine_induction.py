"""Retired induction routes. Every request returns 410 certifications_retired."""

from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView
from apps.machines.retired import CertificationsRetired, RetiredCertificationView

from apps.admin_api.permissions import IsActiveStaff
from apps.machines.serializers_workshop import (
    GuestGrantRevokeSerializer, InductionGrantResponseSerializer, InductionGrantSerializer,
    InductionLinkCreateSerializer, InductionLinkSerializer, InductionOverviewSerializer,
)
from apps.openapi_errors import errors

TAGS = ["Admin machine induction"]


class EventInductionView(RetiredCertificationView, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Induction links and checked-in attendees for an event", request=None,
                   responses={200: InductionOverviewSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id, event_id):
        raise CertificationsRetired()

    @extend_schema(tags=TAGS, summary="Mark an event as an induction for a certification",
                   request=InductionLinkCreateSerializer,
                   responses={201: InductionLinkSerializer, **errors(400, 401, 403, 404)})
    def post(self, request, makerspace_id, event_id):
        raise CertificationsRetired()


class EventInductionUnlinkView(RetiredCertificationView, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Remove an induction link (grants already made stay)", request=None,
                   responses={204: None, **errors(401, 403, 404)})
    def delete(self, request, pk):
        raise CertificationsRetired()


class EventInductionGrantView(RetiredCertificationView, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Grant the event's certifications to chosen attendees",
                   request=InductionGrantSerializer,
                   responses={200: InductionGrantResponseSerializer, **errors(400, 401, 403, 404)})
    def post(self, request, makerspace_id, event_id):
        raise CertificationsRetired()


class GuestCertificationRevokeView(RetiredCertificationView, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Revoke a guest certification", request=GuestGrantRevokeSerializer,
                   responses={204: None, **errors(400, 401, 403, 404)})
    def post(self, request, pk):
        raise CertificationsRetired()
