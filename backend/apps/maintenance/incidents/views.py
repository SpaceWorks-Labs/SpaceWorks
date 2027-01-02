"""Incident register routes: staff list/triage and the member's own reports (decision 223 (k)).

Every route answers 404 while `safety.incidents` is off. Staff reach is the area-narrowed
`scope.visible_incidents`; a member reads only reports they filed.
"""

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions_member import MemberPersonOnly
from apps.accounts.models import User
from apps.admin_api.permissions import IsActiveStaff, deny_local
from apps.apiclients.throttling import MemberPrincipalRateThrottle
from apps.bookings.models import BookableSpace, Booking
from apps.events.models import Event
from apps.hardware_requests.models import HardwareRequest
from apps.machines.models import Machine
from apps.makerspaces.guest_pass_invites import known_to_staff
from apps.makerspaces.staff_limits import visible_user_ids
from apps.makerspaces.models import GuestPass, Makerspace, MakerspaceMembership
from apps.makerspaces.servability import servable_queryset
from apps.makerspaces.space_relation_rows import hide_unless_own
from apps.openapi_errors import errors

from . import scope, services
from .models import Incident, IncidentAction
from .serializers import (
    IncidentActionCreateSerializer, IncidentActionSerializer, IncidentActionUpdateSerializer, IncidentPageSerializer,
    IncidentSerializer, MemberIncidentPageSerializer, MemberIncidentReportSerializer, MemberIncidentSerializer,
    StaffIncidentCreateSerializer, StaffIncidentUpdateSerializer,
)
from django.utils.translation import gettext

STAFF_TAGS, MEMBER_TAGS = ["Admin maintenance incidents"], ["Member incident reports"]
LINK_MODELS = {"guest_pass": GuestPass, "machine": Machine, "room": BookableSpace, "event": Event, "loan": HardwareRequest,
               "booking": Booking}


# Records are resolved inside the incident's space, so another space's id is a plain 404
# (never a 400 that confirms it exists elsewhere). People go through `_person`.
LINK_SPACE_FIELDS = {"booking": "space__makerspace"}
# A member links their own loan or booking only; somebody else's number reads like one that does not exist.
OWN_FIELDS = {"loan": "requester", "booking": "member"}
PEOPLE = ("involved_user", "sponsor_user")


def _in_reach(chooser, space_id, user_id, area):
    """Limited staff choose the people of their unit: its members, its limited staff and themselves (963)."""
    reach = visible_user_ids(chooser, space_id, scope.opening_action(chooser, space_id, area))
    return reach is None or user_id in reach


def _person(space, name, user_id, chooser=None, area=None):
    """A person of this space, or the refusal `services._require_person` gives: an account id that does not
    exist and one that belongs to nobody here read the same."""
    row = MakerspaceMembership.all_tracks.filter(makerspace=space, user_id=user_id).select_related("user").first()
    refusal = ValidationError({name: gettext("Choose a person who belongs to this makerspace.")})
    if row is None:
        raise refusal
    if chooser is not None and not _in_reach(chooser, space.pk, row.user_id, area):
        raise refusal  # anybody outside the unit reads like a stranger
    return row.user


def _fields(data, space, chooser=None, current=None, member=None):
    """Validated payload -> model fields: `<link>_id` becomes the row (a missing row is a 404). `member`: the reporter
    of a member's own report."""
    out = {}
    for key, value in data.items():
        name = key[:-3] if key.endswith("_id") else key
        if name in PEOPLE:
            kept = value is not None and value == getattr(current, f"{name}_id", None)
            out[name] = None if value is None else _person(space, name, value, None if kept else chooser,
                                                              data.get("area") or getattr(current, "area", None))
        elif name in LINK_MODELS:
            field = LINK_SPACE_FIELDS.get(name, "makerspace")
            rows = LINK_MODELS[name].objects.filter(**{field: space})
            if member is not None and name in OWN_FIELDS:
                rows = rows.filter(**{OWN_FIELDS[name]: member})
            if name == "guest_pass":
                rows = known_to_staff(rows)  # decision 2335
            out[name] = None if value is None else get_object_or_404(rows, pk=value)
        elif name == "repair_issue":
            from apps.maintenance.models import IssueReport
            out[name] = None if value is None else get_object_or_404(IssueReport.objects.filter(makerspace=space), pk=value)
        else:
            out[key] = value
    return out


def _page(request, view, rows, serializer):
    paginator = PageNumberPagination()
    paginator.page_size = 24
    page = paginator.paginate_queryset(rows, request, view=view)
    return paginator.get_paginated_response(serializer(page, many=True, context={"request": request}).data)


def _staff_space(actor, makerspace_id):
    space = get_object_or_404(servable_queryset(Makerspace.objects.all()), pk=makerspace_id)
    scope.require_incidents(space)
    if not scope.is_staff_reader(actor, space):
        raise PermissionDenied()
    return space


def _staff_incident(actor, pk, *, read_only=False):
    rows = Incident.objects.select_related("makerspace", "reporter", "involved_user").filter(pk=pk)
    row = servable_queryset(rows, relation="makerspace").first()
    if row is None:
        raise NotFound()  # bare: a missing id reads exactly like a foreign one (existence oracle, GAP-MACH2)
    if not (scope.can_read(actor, row) if read_only else scope.can_triage(actor, row)):
        if not scope.is_staff_reader(actor, row.makerspace):
            # 593/1069: staff standing but no incident-area action is 403; the switch answers first.
            deny_local(actor, row.makerspace_id, before=lambda _id: scope.require_incidents(row.makerspace))
        raise NotFound()
    scope.require_incidents(row.makerspace)
    return row


FILTERS = [OpenApiParameter("status", str, enum=[v for v, _ in Incident.Status.choices], required=False),
           OpenApiParameter("severity", str, enum=[v for v, _ in Incident.Severity.choices], required=False),
           OpenApiParameter("area", str, enum=[v for v, _ in Incident.Area.choices], required=False),
           OpenApiParameter("kind", str, enum=[v for v, _ in Incident.Kind.choices], required=False),
           OpenApiParameter("page", int, required=False),
           # Decision 242: subject filters (ids inside this space; an unknown id simply matches nothing).
           *[OpenApiParameter(name, int, required=False) for name in
             ("machine", "event", "booking", "room", "loan", "product", "person")]]
SUBJECT_FILTERS = {"machine": "machine_id", "event": "event_id", "booking": "booking_id", "room": "room_id",
                   "loan": "loan_id", "product": "loan__items__product_id", "person": "involved_user_id"}


class IncidentListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=STAFF_TAGS, summary="The incident register (area-narrowed)", request=None, parameters=FILTERS,
                   responses={200: IncidentPageSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id):
        space = _staff_space(request.user, makerspace_id)
        rows = scope.readable_incidents(request.user, space).select_related("reporter", "involved_user")
        for name in ("status", "severity", "area", "kind"):
            if request.query_params.get(name):
                rows = rows.filter(**{name: request.query_params[name]})
        for name, lookup in SUBJECT_FILTERS.items():
            value = request.query_params.get(name, "")
            if value.isdecimal():
                digits = value.lstrip("0") or "0"
                rows = rows.none() if len(digits) > 19 else rows.filter(**{lookup: int(digits)})
        rows = rows.distinct()
        return _page(request, self, rows.prefetch_related("actions__assignee"), IncidentSerializer)

    @extend_schema(tags=STAFF_TAGS, summary="Record an incident as staff", request=StaffIncidentCreateSerializer,
                   responses={201: IncidentSerializer, **errors(400, 401, 403, 404)})
    def post(self, request, makerspace_id):
        space = _staff_space(request.user, makerspace_id)
        if not scope.can_record(request.user, space):  # decision 242(f): a Technician reads, never records
            raise PermissionDenied()
        serializer = StaffIncidentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        incident = services.report(request.user, space, **_fields(serializer.validated_data, space, request.user))
        return Response(IncidentSerializer(incident, context={"request": request}).data, status=status.HTTP_201_CREATED)


class IncidentDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=STAFF_TAGS, summary="One incident with its follow-up actions", request=None,
                   responses={200: IncidentSerializer, **errors(401, 403, 404)})
    def get(self, request, pk):
        return Response(IncidentSerializer(
            _staff_incident(request.user, pk, read_only=True), context={"request": request}).data)

    @extend_schema(tags=STAFF_TAGS, summary="Triage: status, severity, links, resolution",
                   request=StaffIncidentUpdateSerializer,
                   responses={200: IncidentSerializer, **errors(400, 401, 403, 404)})
    def patch(self, request, pk):
        row = _staff_incident(request.user, pk)
        serializer = StaffIncidentUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return Response(IncidentSerializer(
            services.update(request.user, row, **_fields(serializer.validated_data, row.makerspace,
                                                          request.user, row)),
            context={"request": request}).data)


class IncidentActionListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=STAFF_TAGS, summary="Add a follow-up action", request=IncidentActionCreateSerializer,
                   responses={201: IncidentActionSerializer, **errors(400, 401, 403, 404)})
    def post(self, request, pk):
        row = _staff_incident(request.user, pk)
        serializer = IncidentActionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        assignee = None
        if data.get("assignee_id"):
            # m27: the assignee must hold an active membership in this space; any other id answers the same
            # 400 as a missing one, so the id space cannot be probed for existence.
            # Staff live on the staff track (decision 63), so both tracks count.
            if not MakerspaceMembership.all_tracks.filter(makerspace_id=row.makerspace_id, status="active",
                                                          user_id=data["assignee_id"]).exists():
                raise ValidationError({"assignee_id": gettext("Choose a member of this space.")})
            # decision 963: limited staff assign their own people; the refusal reads like a stranger's
            if not _in_reach(request.user, row.makerspace_id, data["assignee_id"], row.area):
                raise ValidationError({"assignee_id": gettext("Choose a member of this space.")})
            assignee = User.objects.get(pk=data["assignee_id"])
        action = services.add_action(request.user, row, description=data["description"], assignee=assignee,
                                     due_date=data.get("due_date"))
        return Response(IncidentActionSerializer(action).data, status=status.HTTP_201_CREATED)


class IncidentActionDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=STAFF_TAGS, summary="Mark a follow-up action done or open", request=IncidentActionUpdateSerializer,
                   responses={200: IncidentActionSerializer, **errors(400, 401, 403, 404)})
    def patch(self, request, pk):
        action = IncidentAction.objects.select_related("incident__makerspace").filter(pk=pk).first()
        if action is None:
            raise NotFound()  # bare, same body as the concealed foreign case (GAP-MACH2)
        _staff_incident(request.user, action.incident_id)
        serializer = IncidentActionUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(IncidentActionSerializer(
            services.set_action_done(request.user, action, done=serializer.validated_data["done"])).data)


class MemberIncidentView(APIView):
    permission_classes = [IsAuthenticated, MemberPersonOnly]
    throttle_classes = [MemberPrincipalRateThrottle]

    def _space(self, user, makerspace_id):
        hide_unless_own(user, makerspace_id, Incident.objects.filter(makerspace_id=makerspace_id, reporter=user))
        space = get_object_or_404(servable_queryset(Makerspace.objects.all()), pk=makerspace_id)
        return scope.require_incidents(space)

    @extend_schema(tags=MEMBER_TAGS, summary="Incidents you reported", request=None,
                   parameters=[OpenApiParameter("page", int, required=False)],
                   responses={200: MemberIncidentPageSerializer, **errors(401, 404)})
    def get(self, request, makerspace_id):
        space = self._space(request.user, makerspace_id)
        return _page(request, self, Incident.objects.filter(makerspace=space, reporter=request.user),
                     MemberIncidentSerializer)

    @extend_schema(tags=MEMBER_TAGS, summary="Report an incident or near miss", request=MemberIncidentReportSerializer,
                   responses={201: MemberIncidentSerializer, **errors(400, 401, 403, 404)})
    def post(self, request, makerspace_id):
        space = self._space(request.user, makerspace_id)
        serializer = MemberIncidentReportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.require_reporting_member(request.user, space)  # before any number is looked up
        incident = services.report(request.user, space, as_member=True,
                                   **_fields(serializer.validated_data, space, member=request.user))
        return Response(MemberIncidentSerializer(incident).data, status=status.HTTP_201_CREATED)
