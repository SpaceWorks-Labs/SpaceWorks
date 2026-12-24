from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.admin_api.permissions import IsActiveStaff, active_user
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces import resource_grants_services as lifecycle
from apps.makerspaces.origin_scope import (
    AMBIGUOUS_STAFF_ORIGIN_SCOPE, NO_STAFF_ORIGIN_SCOPE, staff_origin_scope,
)

from . import event_authority, services_staff_grants as services
from .event_permissions import MANAGE_TEAM
from .models import Event, EventSeries, EventStaffGrant, EventStaffGrantInvite
from .serializers_admin import EmptyActionSerializer
from .serializers_staff_grants import (
    StaffGrantInviteCreatedSerializer, StaffGrantInviteInputSerializer,
    StaffGrantInviteListSerializer, StaffGrantInviteSerializer,
    StaffGrantListSerializer,
    StaffGrantRedeemSerializer, StaffGrantSerializer, StaffGrantUpdateSerializer, live_sources_prefetch,
)
from .views_invites import PAGE_PARAMETERS, paginated
from apps.constants import PRIVATE_NO_STORE

ERRORS = {code: ErrorSerializer for code in (400, 401, 403, 404, 409, 423, 429, 503)}
# Decision 15: an event co-organizer holding manage_team may delegate helper roles. It reaches
# these routes for its own event only; the grant adapter's subset validator still decides every
# write (held permissions, one helper role, the source's whole track/time scope). Series stay
# full-manager routes, since the validator refuses every non-manager series delegation anyway.
CO_ORGANIZER_NOTE = (
    "Full event managers see and manage every row. A co-organizer holding `manage_team` on this "
    "event (never on a series) may also call it: lists contain only the rows they issued, and "
    "writes are limited to helper permissions they hold live, event-wide (403 otherwise). "
    "A manager limited to one unit sees and changes the access of people in it only, and adds none "
    "(403 `unit_scope_forbids`)."
)


def _delegation_permission(target_is_series):
    return None if target_is_series else MANAGE_TEAM


class StaffGrantRedeemThrottle(SimpleRateThrottle):
    scope = "event_staff_grant_redeem"
    rate = "10/min"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}


class EventStaffGrantListView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveStaff]
    series = False

    def target(self, request, pk):
        return event_authority.get_event(
            request.user, pk, _delegation_permission(self.series), series=self.series)

    def rows(self, model, target, actor):
        rows = model.objects.filter(
            **{"series" if self.series else "event": target},
            makerspace_id=target.makerspace_id,
        )
        if not event_authority.can_manage_grants(actor, target):
            # A delegated co-organizer never reads broader grants: only what it issued.
            rows = rows.filter(**{"granted_by" if model is EventStaffGrant else "created_by": actor})
        # Decision 2301: a manager limited to one unit sees the access of that unit only.
        visible = lifecycle.visible_grants if model is EventStaffGrant else lifecycle.visible_invites
        return visible(services.ADAPTER, rows, actor, target.makerspace_id).order_by("id")

    @extend_schema(summary="List event staff grants", tags=["Admin events"], request=None, parameters=PAGE_PARAMETERS,
                   description=CO_ORGANIZER_NOTE, responses={200: StaffGrantListSerializer, **ERRORS})
    def get(self, request, pk):
        rows = self.rows(EventStaffGrant, self.target(request, pk), request.user).select_related("user")
        return paginated(request, rows.prefetch_related(live_sources_prefetch()), StaffGrantSerializer)


class EventStaffInviteListView(EventStaffGrantListView):
    @extend_schema(summary="List event staff invitations", tags=["Admin events"], request=None, parameters=PAGE_PARAMETERS,
                   description=CO_ORGANIZER_NOTE, responses={200: StaffGrantInviteListSerializer, **ERRORS})
    def get(self, request, pk):
        rows = self.rows(EventStaffGrantInvite, self.target(request, pk), request.user)
        return paginated(request, rows, StaffGrantInviteSerializer)

    @extend_schema(summary="Create an event staff invitation", tags=["Admin events"], request=StaffGrantInviteInputSerializer, description=CO_ORGANIZER_NOTE,
                   responses={201: StaffGrantInviteCreatedSerializer, **ERRORS})
    def post(self, request, pk):
        target = self.target(request, pk)
        serializer = StaffGrantInviteInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row, token = services.create_invite(target, actor=request.user, **serializer.validated_data)
        response = Response({**StaffGrantInviteSerializer(row).data, "token": token}, status=201)
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response


def _manageable_row(actor, model, pk):
    rows = model.objects.select_related("event__makerspace", "series__makerspace").filter(
        event_id__in=event_authority.visible_events(actor, Event.objects.all()).values("pk"),
    ) | model.objects.select_related("event__makerspace", "series__makerspace").filter(
        series_id__in=event_authority.visible_events(actor, EventSeries.objects.all()).values("pk"),
    )
    row = get_object_or_404(rows, pk=pk)
    target = row.event if row.event_id else row.series
    event_authority.require(actor, target, _delegation_permission(not row.event_id))
    lifecycle.require_visible(services.ADAPTER, row, actor)
    return row


class EventStaffGrantDetailView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Update an event staff grant", tags=["Admin events"], request=StaffGrantUpdateSerializer, description=CO_ORGANIZER_NOTE,
                   responses={200: StaffGrantSerializer, **ERRORS})
    def patch(self, request, pk):
        row = _manageable_row(request.user, EventStaffGrant, pk)
        serializer = StaffGrantUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(StaffGrantSerializer(services.update_permissions(
            row, actor=request.user, **serializer.validated_data,
        )).data)


class EventStaffGrantRevokeView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Revoke an event staff grant", tags=["Admin events"], request=EmptyActionSerializer,
                   description=CO_ORGANIZER_NOTE, responses={200: StaffGrantSerializer, **ERRORS})
    def post(self, request, pk):
        row = _manageable_row(request.user, EventStaffGrant, pk)
        EmptyActionSerializer(data=request.data).is_valid(raise_exception=True)
        return Response(StaffGrantSerializer(services.revoke_grant(row, actor=request.user)).data)


class EventStaffInviteRevokeView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Revoke an event staff invitation", tags=["Admin events"], request=EmptyActionSerializer,
                   description=CO_ORGANIZER_NOTE, responses={200: StaffGrantInviteSerializer, **ERRORS})
    def post(self, request, pk):
        row = _manageable_row(request.user, EventStaffGrantInvite, pk)
        EmptyActionSerializer(data=request.data).is_valid(raise_exception=True)
        return Response(StaffGrantInviteSerializer(services.revoke_invite(row, actor=request.user)).data)


class EventStaffInviteRedeemView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [StaffGrantRedeemThrottle]

    @extend_schema(summary="Redeem an event staff invitation", tags=["Events"], request=StaffGrantRedeemSerializer,
                   responses={200: StaffGrantSerializer, **ERRORS})
    def post(self, request):
        if not active_user(request.user):
            raise PermissionDenied()
        scope = staff_origin_scope(request)
        if scope is AMBIGUOUS_STAFF_ORIGIN_SCOPE:
            raise PermissionDenied()
        serializer = StaffGrantRedeemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        grant = services.redeem_invite(
            serializer.validated_data["token"], actor=request.user,
            makerspace_id=None if scope is NO_STAFF_ORIGIN_SCOPE else scope,
        )
        response = Response(StaffGrantSerializer(grant).data)
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response
