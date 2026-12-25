"""Event money policy for the space's own staff (release 2 L6): the per-event refund policy,
venue fees for hosting, and series pass prices.

These decide what buyers and outside organisers owe or are owed, so they need
`manage_events` in the makerspace (the Event Manager or the Space Manager), not only an
organiser's event grant.
"""

from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.events import unit_scope
from apps.accounts import rbac
from apps.accounts.bare_lookup import get_or_bare_404
from apps.accounts.tenant_refusal import has_staff_standing
from apps.admin_api.permissions import IsActiveStaff
from apps.makerspaces.guards import require_module
from apps.makerspaces.servability import servable_queryset

from . import event_authority
from .event_permissions import VIEW
from .feature_gates import require_feature
from .models import Event, EventPassType, EventSeries, EventVenueFee
from .serializers_admin import EmptyActionSerializer
from .serializers_ticketing_staff import (
    EventRefundPolicyInputSerializer, EventRefundPolicySerializer, PassTypeListSerializer, PassTypeStaffSerializer,
    VenueFeeInputSerializer, VenueFeeSerializer,
)
from .views_invites import ERRORS, PAGE_PARAMETERS, paginated


def feature_event(actor, pk, feature, permission=None, *, series=False):
    """Resolve the switch for local staff and event viewers before requiring the route permission."""
    model = EventSeries if series else Event
    rows = servable_queryset(model.objects.select_related("makerspace"), relation="makerspace")
    target = get_or_bare_404(rows, pk=pk)
    if not has_staff_standing(actor, target.makerspace_id):
        if not event_authority.events_for(actor, VIEW, rows).filter(pk=pk).exists():
            raise Http404
    require_module(target.makerspace, "events")
    require_feature(target, feature)
    return event_authority.get_event(actor, pk, permission, series=series)


def money_event(actor, pk, *, series=False, feature=None):
    if feature is None:
        target = event_authority.get_event(actor, pk, None, series=series)
    else:
        target = feature_event(actor, pk, feature, series=series)
    if not rbac.can(actor, rbac.Action.MANAGE_EVENTS, target.makerspace_id):
        raise PermissionDenied()
    return target


def _policy(event):
    from .cancellation_policy import has_sales, policy_summary
    summary = policy_summary(event)
    return {**summary, "locked": has_sales(event)}


class EventRefundPolicyView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Get the event refund policy", tags=["Admin events"], request=None, responses={200: EventRefundPolicySerializer, **ERRORS})
    def get(self, request, pk):
        event = money_event(request.user, pk)
        require_feature(event, "events.refund_override")
        return Response(_policy(event))

    @extend_schema(tags=["Admin events"], summary="Set this event's own refund policy",
                   description="After the first sale the policy may only become more generous; anything else "
                               "answers 409 `policy_less_generous`. A field that is left out keeps its stored value, but "
                               "switching the policy on needs all four terms (400 names the missing ones).",
                   request=EventRefundPolicyInputSerializer, responses={200: EventRefundPolicySerializer, **ERRORS})
    def post(self, request, pk):
        from .cancellation_policy import OVERRIDE_FIELDS, set_override
        event = money_event(request.user, pk)
        body = EventRefundPolicyInputSerializer(data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        values = body.validated_data
        set_override(event, actor=request.user, enabled=values.get("enabled"),
                     values={key: values[key] for key in OVERRIDE_FIELDS if key in values}, policy_text=values.get("policy_text"))
        return Response(_policy(event))


class EventVenueFeeView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Get the event venue fee", tags=["Admin events"], request=None, responses={200: VenueFeeSerializer, **ERRORS})
    def get(self, request, pk):
        event = money_event(request.user, pk, feature="events.venue_fees")
        fee = get_object_or_404(EventVenueFee.objects.select_related("payer", "event__makerspace"), event=event)
        unit_scope.require(request.user, event.makerspace_id, fee.payer_id)  # decision 2237
        return Response(VenueFeeSerializer(fee, context={"request": request}).data)

    @extend_schema(tags=["Admin events"], summary="Set who pays the venue fee and how much",
                   description="The payer must have standing in the event's makerspace. An organization must be "
                               "linked to that makerspace. Missing and out-of-scope IDs return 404. Once a fee is "
                               "stored, a field that is left out keeps its value.",
                   request=VenueFeeInputSerializer, responses={200: VenueFeeSerializer, **ERRORS})
    def put(self, request, pk):
        from apps.accounts.models import User
        from apps.bookings.models import BookableSpace
        from apps.organizations.models import Organization
        from .venue_fees import configure
        event = money_event(request.user, pk, feature="events.venue_fees")
        # A stored fee may be sent in part; the first save needs the payer and the mode.
        stored = list(EventVenueFee.objects.filter(event=event).values_list("payer_id", flat=True))
        body = VenueFeeInputSerializer(data=request.data, partial=bool(stored))
        body.is_valid(raise_exception=True)
        values = dict(body.validated_data)
        changes = {key: values[key] for key in ("mode", "basis", "amount") if key in values}
        if "payer_id" in values:
            changes["payer"] = get_or_bare_404(User.objects.filter(is_active=True), pk=values["payer_id"])
        if "room_id" in values:
            changes["room"] = (get_or_bare_404(BookableSpace, pk=values["room_id"], makerspace=event.makerspace)
                               if values["room_id"] else None)
        if "organization_id" in values:
            changes["organization"] = (get_or_bare_404(Organization, pk=values["organization_id"], makerspace_links__makerspace=event.makerspace)
                                       if values["organization_id"] else None)
        for person in (*([changes["payer"].pk] if "payer" in changes else []), *stored):
            unit_scope.require(request.user, event.makerspace_id, person)  # new and present payer (2237)
        fee = configure(event, actor=request.user, **changes)
        return Response(VenueFeeSerializer(fee, context={"request": request}).data)


class EventVenueFeeChargeView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin events"], summary="Charge the venue fee now (otherwise on publish)",
                   request=EmptyActionSerializer, responses={200: VenueFeeSerializer, **ERRORS})
    def post(self, request, pk):
        from .venue_fees import charge
        event = money_event(request.user, pk, feature="events.venue_fees")
        for person in EventVenueFee.objects.filter(event=event).values_list("payer_id", flat=True):
            unit_scope.require(request.user, event.makerspace_id, person)
        fee, _payment = charge(event, actor=request.user)
        return Response(VenueFeeSerializer(fee, context={"request": request}).data)


class EventPassTypeListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="List event pass types", tags=["Admin events"], request=None, parameters=PAGE_PARAMETERS,
                   responses={200: PassTypeListSerializer, **ERRORS})
    def get(self, request, pk):
        from .passes import _require_feature
        series = money_event(request.user, pk, series=True)
        _require_feature(series)
        return paginated(request, series.pass_types.order_by("pk"), PassTypeStaffSerializer)

    @extend_schema(summary="Create an event pass type", tags=["Admin events"], request=PassTypeStaffSerializer,
                   responses={201: PassTypeStaffSerializer, **ERRORS})
    def post(self, request, pk):
        from .passes import save_pass_type
        series = money_event(request.user, pk, series=True)
        body = PassTypeStaffSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        row = save_pass_type(series, actor=request.user, **body.validated_data)
        return Response(PassTypeStaffSerializer(row).data, status=201)


class EventPassTypeDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Update an event pass type", tags=["Admin events"], request=PassTypeStaffSerializer,
                   responses={200: PassTypeStaffSerializer, **ERRORS})
    def patch(self, request, pk):
        from .passes import save_pass_type
        # A missing id and a foreign pass type must answer byte-identically: both bare NotFound, so the
        # Django 404 text ("No EventPassType matches" vs "No EventSeries matches") cannot reveal existence.
        try:
            row = get_object_or_404(EventPassType.objects.select_related("series__makerspace"), pk=pk)
            series = money_event(request.user, row.series_id, series=True)
        except Http404:
            raise NotFound()
        body = PassTypeStaffSerializer(row, data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        row = save_pass_type(series, actor=request.user, pass_type=row, **body.validated_data)
        return Response(PassTypeStaffSerializer(row).data)

